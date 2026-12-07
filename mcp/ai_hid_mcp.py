#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = [
#   "mcp>=2.3,<3",
#   "httpx>=0.27",
#   "numpy>=1.26",
#   "opencv-python-headless>=4.9",
# ]
# ///
"""MCP server that lets an AI model see and operate another computer.

Eyes: an HDMI capture card on this machine (read continuously in a background
thread). Hands: the usb_ai_hid firmware on a XIAO ESP32-S3 plugged into the
target, reached over HTTP. See docs/plans/ai-keyboard.md.

Configuration (environment):
  AI_HID_URL          device URL, default https://ai-hid.local
  AI_HID_CA           CA certificate the device's HTTPS certificate is checked
                      against, default ~/.config/ai-kvm/ca/ca.pem if it exists
                      (scripts/make-cert.sh), else the system's CAs
  AI_HID_TOKEN        API token (required for keyboard/mouse tools)
  AI_HID_CAPTURE      "auto" (default), a device index, or a path like /dev/video0
  AI_HID_SHOT_WIDTH   width screenshots are scaled to, default 1280
  AI_HID_CROP         "auto" (default: strip black side/top bars), "none",
                      or "x,y,w,h" in capture pixels
  AI_HID_COORDS       "pixels" (default): mouse tools take screenshot pixels;
                      "1000": they take 0-1000 of the screenshot, the convention
                      of many vision models (Qwen-VL, Holo)

Run `ai_hid_mcp.py --list-devices` to see capture devices, or
`ai_hid_mcp.py --snapshot out.jpg` to save one screenshot and exit.
"""

from __future__ import annotations

import glob
import logging
import os
import re
import ssl
import sys
import threading
import time
from dataclasses import dataclass
from typing import Any, Callable

import cv2
import httpx
import numpy as np

CAPTURE_W, CAPTURE_H = 1920, 1080
TYPE_CHUNK = 1000          # firmware accepts up to 2000 chars per /type
DEFAULT_TYPE_DELAY_MS = 10
BAR_LEVEL = 32             # a bar column/row never exceeds this brightness
BAR_MIN = 8                # thinner "bars" are ignored
BAR_TOLERANCE = 6          # left/right (top/bottom) bars must match this closely
BLANK_STD = 3.0            # a frame flatter than this is "no picture"
WARMUP_S = 20.0            # after the card opens, the target takes a while to light up


class DeviceError(RuntimeError):
    pass


class CaptureError(RuntimeError):
    pass


# ---- geometry -------------------------------------------------------------


@dataclass(frozen=True)
class Box:
    x: int
    y: int
    w: int
    h: int


def _bars(mask: np.ndarray) -> tuple[int, int]:
    """Length of the leading and trailing False runs of a 1-D mask."""
    if not mask.any():
        return 0, 0
    return int(np.argmax(mask)), int(np.argmax(mask[::-1]))


def find_content_box(frame: np.ndarray) -> Box:
    """The target's picture inside any black bars the capture scaler added.

    A 16:10 Mac mirrored into a 16:9 capture gets black bars left and right.
    Bars are only stripped in matching pairs, the way a scaler adds them, so a
    dark edge on the target's own screen is not cut off.
    """
    h, w = frame.shape[:2]
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY) if frame.ndim == 3 else frame
    x0, x1 = _bars(gray.max(axis=0) > BAR_LEVEL)
    y0, y1 = _bars(gray.max(axis=1) > BAR_LEVEL)
    if not (min(x0, x1) >= BAR_MIN and abs(x0 - x1) <= BAR_TOLERANCE):
        x0 = x1 = 0
    if not (min(y0, y1) >= BAR_MIN and abs(y0 - y1) <= BAR_TOLERANCE):
        y0 = y1 = 0
    return Box(x0, y0, w - x0 - x1, h - y0 - y1)


def parse_crop(spec: str) -> Box | None:
    """None means auto-detect; "none" means the full frame (as a 0x0 sentinel)."""
    spec = spec.strip().lower()
    if spec in ("", "auto"):
        return None
    if spec == "none":
        return Box(0, 0, 0, 0)
    parts = [int(p) for p in spec.split(",")]
    if len(parts) != 4 or parts[2] <= 0 or parts[3] <= 0:
        raise ValueError(f"AI_HID_CROP must be auto, none or x,y,w,h, not {spec!r}")
    return Box(*parts)


# ---- capture --------------------------------------------------------------


def list_devices() -> list[tuple[str, str, int]]:
    """(path, name, v4l2 index) of each Linux video node, sorted by number."""
    out = []
    for d in sorted(glob.glob("/sys/class/video4linux/video*"),
                    key=lambda p: int(re.sub(r"\D", "", os.path.basename(p)))):
        def read(f: str) -> str:
            try:
                with open(os.path.join(d, f)) as fh:
                    return fh.read().strip()
            except OSError:
                return ""
        idx = read("index")
        out.append((f"/dev/{os.path.basename(d)}", read("name"), int(idx) if idx.isdigit() else 0))
    return out


def resolve_source(spec: str) -> int | str:
    spec = spec.strip()
    if spec.isdigit():
        return int(spec)
    if spec and spec.lower() != "auto":
        return spec
    # A UVC card exposes a capture node (index 0) and a metadata node (index 1).
    for path, name, idx in list_devices():
        if idx == 0 and re.search(r"video|capture|hdmi|usb", name, re.I):
            return path
    return 0


class Capture:
    """Keeps the capture card open and holds the latest frame.

    Keeping it open is required: the MS2130 card only raises HDMI hot-plug
    while it is being read, so the target drops the display otherwise.
    """

    def __init__(self, opener: Callable[[], Any]):
        self._opener = opener
        self._lock = threading.Lock()
        self._frame: np.ndarray | None = None
        self._stamp = 0.0
        self._error = "capture not started yet"
        self.started = time.monotonic()
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="capture", daemon=True)
        self._thread.start()

    @staticmethod
    def open_card(spec: str) -> Callable[[], Any]:
        def opener():
            src = resolve_source(spec)
            backend = cv2.CAP_V4L2 if sys.platform.startswith("linux") else cv2.CAP_ANY
            cap = cv2.VideoCapture(src, backend)
            cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
            cap.set(cv2.CAP_PROP_FRAME_WIDTH, CAPTURE_W)
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, CAPTURE_H)
            cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
            if not cap.isOpened():
                cap.release()
                raise CaptureError(f"cannot open capture device {src!r}")
            return cap
        return opener

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                cap = self._opener()
            except Exception as e:  # noqa: BLE001 - reported to the model
                self._error = f"capture card unavailable: {e}"
                self._stop.wait(2)
                continue
            try:
                while not self._stop.is_set():
                    ok, frame = cap.read()
                    if not ok or frame is None:
                        break
                    with self._lock:
                        self._frame, self._stamp = frame, time.monotonic()
            finally:
                cap.release()
            self._error = "capture card stopped delivering frames; reconnecting"
            self._stop.wait(1)

    def latest(self, max_age: float = 2.0, wait: float = 6.0) -> np.ndarray:
        deadline = time.monotonic() + wait
        while True:
            with self._lock:
                frame, stamp = self._frame, self._stamp
            if frame is not None and time.monotonic() - stamp <= max_age:
                return frame
            if time.monotonic() >= deadline:
                raise CaptureError(self._error)
            time.sleep(0.05)

    def close(self) -> None:
        self._stop.set()
        self._thread.join(timeout=3)


# ---- screen: screenshots and coordinate mapping ----------------------------


@dataclass
class Shot:
    jpeg: bytes
    width: int
    height: int
    blank: bool
    box: Box


class Screen:
    def __init__(self, capture: Capture, shot_width: int = 1280, crop: Box | None = None,
                 coords: str = "pixels"):
        if coords not in ("pixels", "1000"):
            raise ValueError(f'AI_HID_COORDS must be "pixels" or "1000", not {coords!r}')
        self.coords = coords
        self.capture = capture
        self.shot_width = shot_width
        self.crop = crop
        self._box: Box | None = None          # last detected content box
        self.size: tuple[int, int] | None = None  # last screenshot size, as the model saw it

    def _content_box(self, frame: np.ndarray, blank: bool) -> Box:
        h, w = frame.shape[:2]
        if self.crop is not None:
            return Box(0, 0, w, h) if self.crop.w == 0 else self.crop
        if blank and self._box is not None:
            return self._box  # don't lose the geometry while the screen is dark
        self._box = find_content_box(frame)
        return self._box

    def shoot(self) -> Shot:
        frame = self.capture.latest()
        blank = float(frame.std()) < BLANK_STD
        # Right after the card opens, the target is still bringing the display
        # up: wait for a picture instead of reporting a blank screen.
        while blank and time.monotonic() - self.capture.started < WARMUP_S:
            time.sleep(0.25)
            frame = self.capture.latest()
            blank = float(frame.std()) < BLANK_STD
        box = self._content_box(frame, blank)
        img = frame[box.y:box.y + box.h, box.x:box.x + box.w]
        out_w = min(self.shot_width, box.w)
        out_h = max(1, round(box.h * out_w / box.w))
        if (out_w, out_h) != (box.w, box.h):
            img = cv2.resize(img, (out_w, out_h), interpolation=cv2.INTER_AREA)
        ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 85])
        if not ok:
            raise CaptureError("could not encode the screenshot")
        self.size = (out_w, out_h)
        return Shot(buf.tobytes(), out_w, out_h, blank, box)

    def to_fraction(self, x: float, y: float) -> tuple[float, float]:
        """A point in the screenshot (as the model saw it) -> 0..1 of the target screen.

        In "1000" mode the point is 0-1000 of the screenshot on both axes."""
        if self.coords == "1000":
            if not (0 <= x <= 1000 and 0 <= y <= 1000):
                raise ValueError(f"({x}, {y}) is outside 0-1000; coordinates are 0-1000 of the screenshot")
            return min(x / 1000, 1.0), min(y / 1000, 1.0)
        if self.size is None:
            self.shoot()
        w, h = self.size  # type: ignore[misc]
        if not (0 <= x < w and 0 <= y < h):
            raise ValueError(f"({x}, {y}) is outside the {w}x{h} screenshot")
        return (x + 0.5) / w, (y + 0.5) / h


# ---- device ---------------------------------------------------------------

DEFAULT_URL = "https://ai-hid.local"
DEFAULT_CA = os.path.expanduser("~/.config/ai-kvm/ca/ca.pem")


def tls_verify() -> ssl.SSLContext | bool:
    """What HTTPS certificates to accept: the local CA from make-cert.sh when
    there is one (or AI_HID_CA), otherwise the system's CAs."""
    ca = os.environ.get("AI_HID_CA") or (DEFAULT_CA if os.path.isfile(DEFAULT_CA) else "")
    return ssl.create_default_context(cafile=ca) if ca else True


class Device:
    def __init__(self, url: str, token: str, transport: httpx.BaseTransport | None = None,
                 verify: ssl.SSLContext | bool = True):
        self.url = url.rstrip("/")
        self.token = token
        self.client = httpx.Client(
            base_url=self.url,
            headers={"Authorization": f"Bearer {token}"},
            timeout=10.0,
            transport=transport,
            verify=verify,
        )

    def call(self, endpoint: str, body: dict | None = None, timeout: float = 10.0) -> dict:
        if not self.token:
            raise DeviceError("AI_HID_TOKEN is not set")
        try:
            if endpoint == "status":
                r = self.client.get("/status", timeout=timeout)
            else:
                r = self.client.post(f"/{endpoint}", json=body or {}, timeout=timeout)
        except httpx.HTTPError as e:
            raise DeviceError(f"cannot reach the keyboard/mouse device at {self.url}: {e}") from e
        try:
            data = r.json()
        except ValueError:
            data = {}
        if r.status_code == 401:
            raise DeviceError("the device rejected the token (check AI_HID_TOKEN)")
        if r.status_code != 200 or not data.get("ok"):
            reason = data.get("error") or r.text[:200] or r.reason_phrase
            raise DeviceError(f"{endpoint} failed (HTTP {r.status_code}): {reason}")
        return data

    def type_text(self, text: str, delay_ms: int = DEFAULT_TYPE_DELAY_MS) -> None:
        bad = sorted({c for c in text if not (c in "\n\t" or 32 <= ord(c) < 127)})
        if bad:
            raise DeviceError(f"only US-ASCII text can be typed; not: {''.join(bad)!r}")
        for i in range(0, len(text), TYPE_CHUNK):
            chunk = text[i:i + TYPE_CHUNK]
            # roughly delay + a few ms of press/release per character
            self.call("type", {"text": chunk, "delay_ms": delay_ms},
                      timeout=10 + len(chunk) * (delay_ms + 6) / 1000)


# ---- MCP tools -------------------------------------------------------------

COORDS_NOTE = {
    "pixels": "Coordinates for mouse tools are pixels in the most recent screenshot.",
    "1000": "Coordinates for mouse tools are 0-1000 of the most recent screenshot on\n"
            "  both axes: (0,0) is top-left, (1000,1000) bottom-right, whatever its size.",
}

INSTRUCTIONS = """\
These tools operate a separate physical computer (the target) through a USB
keyboard and mouse, and show its screen through an HDMI capture card.

- Call screenshot() before acting, and again after anything that changes the
  screen. {coords}
- Wait for windows and apps to finish opening before typing into them, or the
  keystrokes are lost. Pass screenshot_after_ms to see the result of an action.
- Text is typed with a US keyboard layout; only US-ASCII characters work.
- If something goes wrong, call release_all() to let go of every key and button.
"""


def build_server(screen: Screen, device: Device):
    from mcp.server.mcpserver import Image, MCPServer

    mcp = MCPServer("ai-kvm", instructions=INSTRUCTIONS.format(coords=COORDS_NOTE[screen.coords]))

    def shot_content(note: str = "") -> list:
        s = screen.shoot()
        text = f"Screenshot {s.width}x{s.height}."
        if screen.coords == "1000":
            text += " Mouse coordinates are 0-1000 of this image."
        if s.blank:
            text += " WARNING: the frame is blank (target asleep, no signal, or HDCP)."
        if note:
            text = f"{note} {text}"
        return [Image(data=s.jpeg, format="jpeg"), text]

    def done(what: str, screenshot_after_ms: int) -> Any:
        if screenshot_after_ms > 0:
            time.sleep(min(screenshot_after_ms, 10_000) / 1000)
            return shot_content(what)
        return what

    @mcp.tool()
    def screenshot() -> list:
        """Capture the target's screen. Mouse coordinates refer to this image."""
        return shot_content()

    @mcp.tool()
    def type_text(text: str, delay_ms: int = DEFAULT_TYPE_DELAY_MS, screenshot_after_ms: int = 0) -> Any:
        """Type text on the target (US-ASCII; "\\n" presses Enter, "\\t" Tab)."""
        device.type_text(text, delay_ms)
        return done(f"Typed {len(text)} characters.", screenshot_after_ms)

    @mcp.tool()
    def press_keys(keys: list[str], screenshot_after_ms: int = 0) -> Any:
        """Press a key or combination together, then release, e.g. ["cmd","space"],
        ["ctrl","alt","t"], ["enter"], ["f5"]. Names: ctrl, shift, alt/option,
        cmd/win/gui (r-prefix for right-hand), enter, tab, esc, backspace, delete,
        space, up/down/left/right, home, end, pageup, pagedown, f1-f24, or one character."""
        device.call("keys", {"keys": keys})
        return done(f"Pressed {'+'.join(keys)}.", screenshot_after_ms)

    @mcp.tool()
    def move_mouse(x: float, y: float, screenshot_after_ms: int = 0) -> Any:
        """Move the pointer to point (x, y) of the latest screenshot."""
        fx, fy = screen.to_fraction(x, y)
        device.call("mouse/move", {"x": fx, "y": fy})
        return done(f"Moved to ({x}, {y}).", screenshot_after_ms)

    @mcp.tool()
    def click(x: float, y: float, button: str = "left", count: int = 1, screenshot_after_ms: int = 0) -> Any:
        """Click at point (x, y) of the latest screenshot. button: left, right or
        middle. count 2 double-clicks."""
        fx, fy = screen.to_fraction(x, y)
        device.call("mouse/click", {"x": fx, "y": fy, "button": button, "count": count})
        return done(f"Clicked {button} x{count} at ({x}, {y}).", screenshot_after_ms)

    @mcp.tool()
    def drag(from_x: float, from_y: float, to_x: float, to_y: float, button: str = "left",
             duration_ms: int = 300, screenshot_after_ms: int = 0) -> Any:
        """Press at one screenshot point, move to another, release (select, move windows)."""
        a, b = screen.to_fraction(from_x, from_y), screen.to_fraction(to_x, to_y)
        device.call("mouse/drag", {"from": list(a), "to": list(b), "button": button,
                                   "duration_ms": duration_ms})
        return done(f"Dragged ({from_x}, {from_y}) -> ({to_x}, {to_y}).", screenshot_after_ms)

    @mcp.tool()
    def scroll(dy: int, dx: int = 0, screenshot_after_ms: int = 0) -> Any:
        """Scroll at the pointer by wheel notches. dy > 0 scrolls down, dx > 0 right."""
        device.call("mouse/scroll", {"dy": dy, "dx": dx})
        return done(f"Scrolled dy={dy} dx={dx}.", screenshot_after_ms)

    @mcp.tool()
    def run_sequence(steps: list[dict], screenshot_after_ms: int = 0) -> Any:
        """Run several steps on the device back to back (max 50). Each step has one of:
        {"keys": [...]}, {"text": "..."}, {"sleep_ms": n}, {"move": {"x","y"}},
        {"click": {"x","y","button","count"}}, {"drag": {"from":[x,y],"to":[x,y]}},
        {"scroll": {"dy","dx"}}; optional "hold": [keys] keeps keys down around it.
        x/y are screenshot points, as in the other tools."""
        device.call("sequence", {"steps": [convert_step(screen, s) for s in steps]},
                    timeout=10 + sequence_seconds(steps))
        return done(f"Ran {len(steps)} steps.", screenshot_after_ms)

    @mcp.tool()
    def release_all() -> str:
        """Release every key and mouse button on the target."""
        device.call("release")
        return "Released all keys and buttons."

    @mcp.tool()
    def status() -> str:
        """Report the keyboard/mouse device and the capture card."""
        lines = []
        try:
            d = device.call("status")
            lines.append(f"device: ok, firmware {d.get('version')}, USB mounted={d.get('usb_mounted')}, "
                         f"ip {d.get('ip')}, wifi {d.get('rssi')} dBm")
        except DeviceError as e:
            lines.append(f"device: {e}")
        try:
            s = screen.shoot()
            lines.append(f"capture: ok, screenshot {s.width}x{s.height}, picture area {s.box}"
                         + (", BLANK frame" if s.blank else ""))
        except CaptureError as e:
            lines.append(f"capture: {e}")
        return "\n".join(lines)

    return mcp


def convert_step(screen: Screen, step: dict) -> dict:
    """Map screenshot points in a sequence step to the device's 0..1 range."""
    step = dict(step)
    for kind in ("move", "click"):
        if isinstance(step.get(kind), dict) and "x" in step[kind] and "y" in step[kind]:
            body = dict(step[kind])
            body["x"], body["y"] = screen.to_fraction(body["x"], body["y"])
            step[kind] = body
    if isinstance(step.get("drag"), dict):
        body = dict(step["drag"])
        for end in ("from", "to"):
            if isinstance(body.get(end), (list, tuple)) and len(body[end]) == 2:
                body[end] = list(screen.to_fraction(*body[end]))
        step["drag"] = body
    return step


def sequence_seconds(steps: list[dict]) -> float:
    total = 0.0
    for s in steps:
        total += (s.get("sleep_ms") or 0) / 1000
        if isinstance(s.get("text"), str):
            total += len(s["text"]) * (DEFAULT_TYPE_DELAY_MS + 6) / 1000
        if isinstance(s.get("drag"), dict):
            total += (s["drag"].get("duration_ms") or 300) / 1000
    return total


def ancestors(limit: int = 8) -> list[int]:
    """PIDs of this process's parents, nearest first (Linux: the whole chain)."""
    pids, pid = [], os.getppid()
    while pid > 1 and len(pids) < limit:
        pids.append(pid)
        try:
            with open(f"/proc/{pid}/stat") as fh:
                pid = int(fh.read().rsplit(")", 1)[1].split()[1])
        except (OSError, ValueError, IndexError):
            break
    return pids


def exit_when_orphaned(interval: float = 2.0) -> None:
    """Exit once any process that launched us is gone.

    Started over SSH, a dropped connection does not always reach the server as
    end-of-input, and an orphaned server would keep the capture card busy.
    """
    watched = ancestors()

    def watch() -> None:
        while True:
            time.sleep(interval)
            for pid in watched:
                try:
                    os.kill(pid, 0)
                except ProcessLookupError:
                    os._exit(0)
                except PermissionError:
                    pass  # alive, owned by another user (e.g. root sshd)

    threading.Thread(target=watch, name="orphan-watch", daemon=True).start()


def main(argv: list[str]) -> int:
    if "--list-devices" in argv:
        for path, name, idx in list_devices():
            print(f"{path}\t{name}\t(index {idx})")
        print(f"auto selects: {resolve_source('auto')}")
        return 0

    capture = Capture(Capture.open_card(os.environ.get("AI_HID_CAPTURE", "auto")))
    screen = Screen(capture, int(os.environ.get("AI_HID_SHOT_WIDTH", "1280")),
                    parse_crop(os.environ.get("AI_HID_CROP", "auto")),
                    os.environ.get("AI_HID_COORDS", "pixels").strip().lower())

    if "--snapshot" in argv:
        out = argv[argv.index("--snapshot") + 1]
        s = screen.shoot()  # waits out the warm-up
        with open(out, "wb") as fh:
            fh.write(s.jpeg)
        print(f"{out}: {s.width}x{s.height}, picture area {s.box}{', BLANK' if s.blank else ''}")
        capture.close()
        return 0

    logging.getLogger("httpx").setLevel(logging.WARNING)
    device = Device(os.environ.get("AI_HID_URL", DEFAULT_URL),
                    os.environ.get("AI_HID_TOKEN", ""), verify=tls_verify())
    exit_when_orphaned()
    build_server(screen, device).run()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
