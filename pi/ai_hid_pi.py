#!/usr/bin/env python3
"""USB keyboard + absolute mouse for a Raspberry Pi 4, driven over HTTP.

The Pi's USB-C port acts as a USB device (a Linux HID gadget, set up by
ai-hid-gadget.sh) and plugs into the target. This server speaks the same HTTP
API as the XIAO ESP32-S3 firmware (usb_ai_hid/usb_ai_hid.ino), so the MCP
server and the local agent work with either.

Standard library only. Runs as root (it writes /dev/hidg*).

Configuration (environment):
  AI_HID_TOKEN_FILE  file holding the API token, default /etc/ai-hid/token
  AI_HID_BIND        address:port for HTTP, default 0.0.0.0:80
  AI_HID_TLS_BIND    address:port for HTTPS, default 0.0.0.0:443
  AI_HID_TLS_DIR     cert.pem and key.pem for HTTPS, default /etc/ai-hid/tls.
                     With them, HTTP serves the API only to this machine (the
                     MCP server) and redirects everyone else to HTTPS. Without
                     them, HTTP serves everyone, as before.
  AI_HID_KBD_DEV     keyboard gadget node, default /dev/hidg0
  AI_HID_MOUSE_DEV   mouse gadget node, default /dev/hidg1
  AI_HID_REL_DEV     relative mouse node (jiggle), default /dev/hidg2
  AI_HID_STATE       jiggle settings file, default /var/lib/ai-hid/jiggle.json
"""

from __future__ import annotations

import errno
import glob
import hmac
import json
import os
import socket
import ssl
import struct
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable

VERSION = "0.1.0-pi"

MAX_BODY = 16384
MAX_TEXT = 2000
MAX_STEPS = 50
MAX_COMBO = 6
MAX_SLEEP_MS = 10000
DEFAULT_TYPE_DELAY_MS = 10
COMBO_HOLD_MS = 40
WRITE_TIMEOUT_S = 1.0


class ApiError(Exception):
    def __init__(self, status: int, msg: str):
        super().__init__(msg)
        self.status = status


# ---- US keyboard layout -----------------------------------------------------

MOD = {"lctrl": 0x01, "lshift": 0x02, "lalt": 0x04, "lgui": 0x08,
       "rctrl": 0x10, "rshift": 0x20, "ralt": 0x40, "rgui": 0x80}
SHIFT = MOD["lshift"]

# name -> ("mod", bit) or ("key", usage)
KEY_NAMES: dict[str, tuple[str, int]] = {}
for names, bit in (
    (("ctrl", "control", "lctrl"), MOD["lctrl"]), (("rctrl",), MOD["rctrl"]),
    (("shift", "lshift"), MOD["lshift"]), (("rshift",), MOD["rshift"]),
    (("alt", "option", "opt", "lalt"), MOD["lalt"]), (("ralt", "altgr"), MOD["ralt"]),
    (("gui", "cmd", "command", "win", "super", "meta", "lgui"), MOD["lgui"]),
    (("rgui", "rcmd", "rwin"), MOD["rgui"]),
):
    for n in names:
        KEY_NAMES[n] = ("mod", bit)
for names, usage in (
    (("enter", "return"), 0x28), (("esc", "escape"), 0x29), (("backspace",), 0x2A),
    (("tab",), 0x2B), (("space",), 0x2C), (("capslock",), 0x39),
    (("printscreen",), 0x46), (("insert",), 0x49), (("home",), 0x4A),
    (("pageup",), 0x4B), (("delete", "del"), 0x4C), (("end",), 0x4D),
    (("pagedown",), 0x4E), (("right",), 0x4F), (("left",), 0x50),
    (("down",), 0x51), (("up",), 0x52), (("menu",), 0x65),
):
    for n in names:
        KEY_NAMES[n] = ("key", usage)
for i in range(1, 13):
    KEY_NAMES[f"f{i}"] = ("key", 0x3A + i - 1)
for i in range(13, 25):
    KEY_NAMES[f"f{i}"] = ("key", 0x68 + i - 13)

# printable ASCII (and \n, \t) -> (modifier, usage)
ASCII: dict[str, tuple[int, int]] = {"\n": (0, 0x28), "\t": (0, 0x2B), " ": (0, 0x2C)}
for i, c in enumerate("abcdefghijklmnopqrstuvwxyz"):
    ASCII[c] = (0, 0x04 + i)
    ASCII[c.upper()] = (SHIFT, 0x04 + i)
for i, (c, s) in enumerate(zip("1234567890", "!@#$%^&*()")):
    ASCII[c] = (0, 0x1E + i)
    ASCII[s] = (SHIFT, 0x1E + i)
for usage, c, s in ((0x2D, "-", "_"), (0x2E, "=", "+"), (0x2F, "[", "{"), (0x30, "]", "}"),
                    (0x31, "\\", "|"), (0x33, ";", ":"), (0x34, "'", '"'), (0x35, "`", "~"),
                    (0x36, ",", "<"), (0x37, ".", ">"), (0x38, "/", "?")):
    ASCII[c] = (0, usage)
    ASCII[s] = (SHIFT, usage)


def parse_key(name: Any) -> tuple[int, int | None]:
    """A key name or one printable character -> (modifier bits, usage or None)."""
    if not isinstance(name, str) or not name:
        raise ApiError(400, f'unknown key "{name}"')
    if len(name) == 1 and name in ASCII and name not in "\n\t":
        return ASCII[name]
    k = KEY_NAMES.get(name.lower())
    if k is None:
        raise ApiError(400, f'unknown key "{name}"')
    return (k[1], None) if k[0] == "mod" else (0, k[1])


def parse_combo(keys: Any) -> list[tuple[int, int | None]]:
    if not isinstance(keys, list) or not keys:
        raise ApiError(400, '"keys" must be a non-empty array')
    if len(keys) > MAX_COMBO + 8:
        raise ApiError(400, "too many keys")
    combo = [parse_key(k) for k in keys]
    if sum(1 for _, u in combo if u is not None) > MAX_COMBO:
        raise ApiError(400, "at most 6 non-modifier keys per combo")
    return combo


# ---- HID output ---------------------------------------------------------------

class HidWriter:
    """Writes reports to a /dev/hidgN node, without hanging if the target
    isn't reading (unplugged, or asleep)."""

    def __init__(self, path: str):
        self.path = path
        self.fd: int | None = None

    def write(self, report: bytes) -> None:
        deadline = time.monotonic() + WRITE_TIMEOUT_S
        while True:
            try:
                if self.fd is None:
                    self.fd = os.open(self.path, os.O_RDWR | os.O_NONBLOCK)
                os.write(self.fd, report)
                return
            except BlockingIOError:
                pass  # the previous report hasn't been picked up yet
            except OSError as e:
                if self.fd is not None:
                    os.close(self.fd)
                    self.fd = None
                if e.errno not in (errno.ESHUTDOWN, errno.EAGAIN, errno.ENODEV, errno.EPIPE):
                    raise ApiError(503, f"cannot write {self.path}: {e}") from e
            if time.monotonic() >= deadline:
                raise ApiError(503, "the target is not reading the USB keyboard/mouse "
                                    "(unplugged, asleep, or the gadget is not set up)")
            time.sleep(0.005)


class Hid:
    """Keyboard and mouse state, and the reports that express it.

    Keyboard report (8 bytes): modifiers, reserved, 6 key usages.
    Mouse report (7 bytes): buttons, X and Y (0..32767, little endian),
    wheel, pan. Matches the descriptors in ai-hid-gadget.sh.
    """

    def __init__(self, kbd: Any, mouse: Any, sleep: Callable[[float], None] = time.sleep):
        self.kbd, self.mouse, self.sleep = kbd, mouse, sleep
        self.mods = 0
        self.keys: list[int] = []
        self.x = self.y = 0
        self.buttons = 0

    def delay(self, ms: float) -> None:
        if ms > 0:
            self.sleep(ms / 1000)

    # keyboard
    def _kbd_report(self, extra_mods: int = 0, extra: list[int] | None = None) -> None:
        keys = (self.keys + (extra or []))[:6]
        self.kbd.write(bytes([self.mods | extra_mods, 0] + keys + [0] * (6 - len(keys))))

    def press(self, mod: int, usage: int | None) -> None:
        self.mods |= mod
        if usage is not None and usage not in self.keys and len(self.keys) < 6:
            self.keys.append(usage)
        self._kbd_report()

    def release_keys(self) -> None:
        self.mods, self.keys = 0, []
        self._kbd_report()

    def tap_char(self, c: str) -> None:
        mod, usage = ASCII[c]
        self._kbd_report(mod, [usage])
        self._kbd_report()

    # mouse
    def _mouse_report(self, wheel: int = 0, pan: int = 0) -> None:
        self.mouse.write(struct.pack("<BHHbb", self.buttons, self.x, self.y, wheel, pan))

    def move(self, x: int, y: int, wheel: int = 0, pan: int = 0) -> None:
        self.x, self.y = x, y
        self._mouse_report(wheel, pan)

    def set_buttons(self, buttons: int) -> None:
        self.buttons = buttons
        self._mouse_report()

    def release_all(self) -> None:
        self.release_keys()
        self.set_buttons(0)


BUTTONS = {"left": 1, "right": 2, "middle": 4}


def to_abs(v: float) -> int:
    if not v >= 0:  # also catches NaN
        v = 0.0
    return round(min(v, 1.0) * 32767)


def is_number(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def parse_button(v: Any) -> int:
    name = "left" if v is None else v
    if not isinstance(name, str) or name.lower() not in BUTTONS:
        raise ApiError(400, '"button" must be left, right or middle')
    return BUTTONS[name.lower()]


def parse_point(v: Any) -> tuple[int, int]:
    if not (isinstance(v, list) and len(v) == 2 and all(is_number(p) for p in v)):
        raise ApiError(400, '"from" and "to" must be [x, y] with numbers 0..1')
    return to_abs(v[0]), to_abs(v[1])


def int_field(a: dict, key: str, default: int) -> int:
    v = a.get(key, default)
    if v is None:
        return default
    if not is_number(v):
        raise ApiError(400, f'"{key}" must be a number')
    return int(v)


# ---- actions ------------------------------------------------------------------
# Like the firmware, each action validates first and returns a function that
# performs it, so a bad request (or a bad step anywhere in a sequence) sends
# nothing to the target.

Plan = Callable[[Hid], None]


def act_type(a: dict) -> Plan:
    text = a.get("text")
    if not isinstance(text, str):
        raise ApiError(400, '"text" must be a string')
    if len(text) > MAX_TEXT:
        raise ApiError(413, f"text longer than {MAX_TEXT} chars; split it")
    for i, c in enumerate(text):
        if c not in ASCII and c != "\r":
            raise ApiError(422, f"char at index {i} is not US-ASCII; only US layout text can be typed")
    d = max(0, min(int_field(a, "delay_ms", DEFAULT_TYPE_DELAY_MS), 200))

    def run(h: Hid) -> None:
        for c in text:
            if c == "\r":
                continue  # "\r\n" types a single Enter
            h.tap_char(c)
            h.delay(d)
    return run


def act_keys(a: dict) -> Plan:
    combo = parse_combo(a.get("keys"))

    def run(h: Hid) -> None:
        for mod, usage in combo:
            h.press(mod, usage)
        h.delay(COMBO_HOLD_MS)
        h.release_keys()
    return run


def act_move(a: dict) -> Plan:
    if not (is_number(a.get("x")) and is_number(a.get("y"))):
        raise ApiError(400, '"x" and "y" must be numbers 0..1')
    x, y = to_abs(a["x"]), to_abs(a["y"])
    return lambda h: h.move(x, y)


def act_click(a: dict) -> Plan:
    has_x, has_y = a.get("x") is not None, a.get("y") is not None
    if has_x != has_y:
        raise ApiError(400, 'give both "x" and "y", or neither')
    if has_x and not (is_number(a["x"]) and is_number(a["y"])):
        raise ApiError(400, '"x" and "y" must be numbers 0..1')
    button = parse_button(a.get("button"))
    count = int_field(a, "count", 1)
    if not 1 <= count <= 3:
        raise ApiError(400, '"count" must be 1..3')

    def run(h: Hid) -> None:
        if has_x:
            h.move(to_abs(a["x"]), to_abs(a["y"]))
            h.delay(30)
        for i in range(count):
            h.set_buttons(h.buttons | button)
            h.delay(20)
            h.set_buttons(h.buttons & ~button)
            if i + 1 < count:
                h.delay(60)
    return run


def act_drag(a: dict) -> Plan:
    x0, y0 = parse_point(a.get("from"))
    x1, y1 = parse_point(a.get("to"))
    button = parse_button(a.get("button"))
    duration = max(50, min(int_field(a, "duration_ms", 300), 5000))

    def run(h: Hid) -> None:
        h.move(x0, y0)
        h.delay(40)
        h.set_buttons(h.buttons | button)
        h.delay(40)
        steps = max(5, duration // 15)
        for i in range(1, steps + 1):
            h.move(x0 + (x1 - x0) * i // steps, y0 + (y1 - y0) * i // steps)
            h.delay(duration / steps)
        h.delay(40)
        h.set_buttons(h.buttons & ~button)
    return run


def act_scroll(a: dict) -> Plan:
    dy, dx = int_field(a, "dy", 0), int_field(a, "dx", 0)
    if dy == 0 and dx == 0:
        raise ApiError(400, 'give "dy" and/or "dx" in notches')
    if abs(dy) > 50 or abs(dx) > 50:
        raise ApiError(400, "at most 50 notches per scroll")

    def run(h: Hid) -> None:
        # One notch per report. HID wheel > 0 scrolls up, so dy (down-positive) is negated.
        for i in range(max(abs(dy), abs(dx))):
            wheel = (-1 if dy > 0 else 1) if i < abs(dy) else 0
            pan = (1 if dx > 0 else -1) if i < abs(dx) else 0
            h.move(h.x, h.y, wheel, pan)
            h.delay(25)
    return run


STEP_KINDS = ("keys", "text", "move", "click", "drag", "scroll", "sleep_ms")


def act_step(s: Any) -> Plan:
    if not isinstance(s, dict):
        raise ApiError(400, "must be an object")
    hold = parse_combo(s["hold"]) if s.get("hold") is not None else []
    kinds = [k for k in STEP_KINDS if s.get(k) is not None]
    if len(kinds) != 1:
        raise ApiError(400, "each step needs exactly one of keys, text, move, click, drag, scroll, sleep_ms")
    kind = kinds[0]
    if kind == "keys":
        inner = act_keys(s)
    elif kind == "text":
        inner = act_type(s)
    elif kind == "sleep_ms":
        ms = int_field(s, "sleep_ms", 0)
        if not 0 <= ms <= MAX_SLEEP_MS:
            raise ApiError(400, f"sleep_ms at most {MAX_SLEEP_MS}")
        inner = lambda h: h.delay(ms)  # noqa: E731
    else:
        body = s[kind]
        if not isinstance(body, dict):
            raise ApiError(400, f'"{kind}" must be an object')
        inner = {"move": act_move, "click": act_click, "drag": act_drag, "scroll": act_scroll}[kind](body)

    def run(h: Hid) -> None:
        for mod, usage in hold:
            h.press(mod, usage)
        inner(h)
        if hold:
            h.release_keys()
    return run


def act_sequence(a: dict) -> Plan:
    steps = a.get("steps")
    if not isinstance(steps, list) or not steps:
        raise ApiError(400, '"steps" must be a non-empty array')
    if len(steps) > MAX_STEPS:
        raise ApiError(400, f"at most {MAX_STEPS} steps")
    plans = []
    for i, s in enumerate(steps):
        try:
            plans.append(act_step(s))
        except ApiError as e:
            raise ApiError(e.status, f"step {i}: {e}") from e

    def run(h: Hid) -> None:
        for p in plans:
            p(h)
    return run


ACTIONS: dict[str, Callable[[dict], Plan]] = {
    "/type": act_type, "/keys": act_keys, "/mouse/move": act_move,
    "/mouse/click": act_click, "/mouse/drag": act_drag,
    "/mouse/scroll": act_scroll, "/sequence": act_sequence,
}


# ---- mouse jiggle --------------------------------------------------------------

JIGGLE_DEFAULT_S = 60
JIGGLE_MIN_S, JIGGLE_MAX_S = 10, 3600


class Jiggler:
    """Keeps the target awake: when nothing was sent for interval_s seconds, the
    relative mouse moves the pointer one step and straight back. On by default;
    the setting is saved to a file so it survives restarts."""

    def __init__(self, rel: Any, state_path: str | None = None,
                 mounted: Callable[[], bool] = lambda: True,
                 clock: Callable[[], float] = time.monotonic):
        self.rel, self.state_path, self.mounted, self.clock = rel, state_path, mounted, clock
        self.enabled, self.interval_s = True, JIGGLE_DEFAULT_S
        self.last = clock()
        self._load()

    def _load(self) -> None:
        if not self.state_path:
            return
        try:
            with open(self.state_path) as fh:
                st = json.load(fh)
            if isinstance(st.get("enabled"), bool):
                self.enabled = st["enabled"]
            iv = st.get("interval_s")
            if isinstance(iv, int) and not isinstance(iv, bool) and JIGGLE_MIN_S <= iv <= JIGGLE_MAX_S:
                self.interval_s = iv
        except (OSError, ValueError, AttributeError):
            pass

    def _save(self) -> None:
        if not self.state_path:
            return
        try:
            os.makedirs(os.path.dirname(self.state_path) or ".", exist_ok=True)
            tmp = self.state_path + ".tmp"
            with open(tmp, "w") as fh:
                json.dump(self.state(), fh)
            os.replace(tmp, self.state_path)
        except OSError as e:
            print(f"cannot save jiggle settings: {e}", file=sys.stderr)

    def state(self) -> dict:
        return {"enabled": self.enabled, "interval_s": self.interval_s}

    def update(self, a: dict) -> None:
        en, iv = a.get("enabled"), a.get("interval_s")
        if en is not None and not isinstance(en, bool):
            raise ApiError(400, '"enabled" must be true or false')
        if iv is not None and (isinstance(iv, bool) or not isinstance(iv, int)
                               or not JIGGLE_MIN_S <= iv <= JIGGLE_MAX_S):
            raise ApiError(400, f'"interval_s" must be {JIGGLE_MIN_S}..{JIGGLE_MAX_S}')
        if en is not None:
            self.enabled = en
        if iv is not None:
            self.interval_s = iv
        self._save()
        self.touch()  # count from now

    def touch(self) -> None:
        self.last = self.clock()

    def tick(self) -> bool:
        """Jiggles if it is due. Returns True when it moved the pointer."""
        if not self.enabled or self.clock() - self.last < self.interval_s or not self.mounted():
            return False
        self.touch()
        try:
            self.rel.write(struct.pack("<Bbbb", 0, 1, 1, 0))
            time.sleep(0.02)
            self.rel.write(struct.pack("<Bbbb", 0, -1, -1, 0))
        except ApiError:
            return False  # target asleep or the gadget has no relative mouse
        return True


# ---- status -------------------------------------------------------------------

def usb_mounted() -> bool:
    """True once the target has configured the gadget (it is plugged in and awake)."""
    for state in glob.glob("/sys/class/udc/*/state"):
        try:
            with open(state) as fh:
                if fh.read().strip() == "configured":
                    return True
        except OSError:
            pass
    return False


def local_ip() -> str:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.0.2.1", 9))  # no packet is sent; picks the outgoing interface
            return s.getsockname()[0]
    except OSError:
        return ""


def wifi_rssi() -> int | None:
    try:
        with open("/proc/net/wireless") as fh:
            for line in fh.readlines()[2:]:
                return int(float(line.split()[3]))
    except (OSError, ValueError, IndexError):
        pass
    return None


# ---- HTTP -----------------------------------------------------------------------

class Api:
    def __init__(self, hid: Hid, token: str, jiggler: Jiggler | None = None):
        self.hid = hid
        self.jiggler = jiggler or Jiggler(None, mounted=lambda: False)
        self.expected = f"Bearer {token}".encode()
        self.lock = threading.Lock()  # one action at a time, like the firmware
        self.started = time.monotonic()

    def jiggle_forever(self) -> None:
        while True:
            time.sleep(1)
            with self.lock:  # never in the middle of an action
                self.jiggler.tick()

    def authorized(self, header: str | None) -> bool:
        return hmac.compare_digest((header or "").encode(), self.expected)

    def handle(self, method: str, path: str, auth: str | None, body: bytes) -> tuple[int, dict]:
        if path not in ACTIONS and path not in ("/status", "/release", "/jiggle"):
            return 404, {"ok": False, "error": "no such endpoint"}
        if not self.authorized(auth):
            return 401, {"ok": False, "error": "missing or wrong bearer token"}
        want = "GET" if path == "/status" else "POST"
        if method != want and not (path == "/jiggle" and method == "GET"):
            return 405, {"ok": False, "error": f"use {want}"}
        try:
            if path == "/jiggle":
                if method == "POST":
                    try:
                        a = json.loads(body or b"{}")
                    except ValueError as e:
                        raise ApiError(400, f"bad JSON: {e}") from e
                    if not isinstance(a, dict):
                        raise ApiError(400, "body must be a JSON object")
                    with self.lock:
                        self.jiggler.update(a)
                return 200, {"ok": True, **self.jiggler.state()}
            if path == "/status":
                return 200, {"ok": True, "version": VERSION, "usb_mounted": usb_mounted(),
                             "ip": local_ip(), "rssi": wifi_rssi(),
                             "uptime_ms": int((time.monotonic() - self.started) * 1000),
                             "jiggle": self.jiggler.state()}
            if path == "/release":
                with self.lock:
                    self.hid.release_all()
                    self.jiggler.touch()
                return 200, {"ok": True}
            if len(body) > MAX_BODY:
                raise ApiError(413, "request body too large")
            try:
                a = json.loads(body or b"{}")
            except ValueError as e:
                raise ApiError(400, f"bad JSON: {e}") from e
            if not isinstance(a, dict):
                raise ApiError(400, "body must be a JSON object")
            plan = ACTIONS[path](a)
            with self.lock:
                t0 = time.monotonic()
                try:
                    self.jiggler.touch()
                    plan(self.hid)
                    self.jiggler.touch()
                except ApiError:
                    try:
                        self.hid.release_all()  # don't leave a key or button stuck
                    except ApiError:
                        pass
                    raise
                return 200, {"ok": True, "ms": int((time.monotonic() - t0) * 1000)}
        except ApiError as e:
            return e.status, {"ok": False, "error": str(e)}


def find_page() -> Path | None:
    """The keyboard web page: installed next to this file, or in the repo's web/."""
    env = os.environ.get("AI_HID_PAGE")
    here = Path(__file__).resolve().parent
    for p in ([Path(env)] if env else [here / "index.html", here.parent / "web" / "index.html"]):
        if p.is_file():
            return p
    return None


def is_loopback(host: str) -> bool:
    return host in ("127.0.0.1", "::1") or host.startswith("127.") or host == "::ffff:127.0.0.1"


def make_handler(api: Api, page: Path | None = None,
                 https_port: int | None = None) -> type[BaseHTTPRequestHandler]:
    """https_port set: this is the plain-HTTP side of an HTTPS setup, so only
    loopback clients get the API; the rest are redirected to HTTPS."""

    class Handler(BaseHTTPRequestHandler):
        server_version = "httpd"
        sys_version = ""

        def _redirected(self) -> bool:
            if https_port is None or is_loopback(self.client_address[0]):
                return False
            host = (self.headers.get("Host") or local_ip()).strip()
            if host.startswith("["):
                host = host[:host.index("]") + 1]
            else:
                host = host.rsplit(":", 1)[0] if host.count(":") == 1 else host
            port = "" if https_port == 443 else f":{https_port}"
            self.send_response(308)
            self.send_header("Location", f"https://{host}{port}{self.path}")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return True

        def _page(self) -> None:
            # The page holds no secrets: it asks for the token and sends it with each call.
            try:
                out = page.read_bytes() if page else b""
            except OSError:
                out = b""
            if not out:
                self.send_error(404, "no web page installed")
                return
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Content-Length", str(len(out)))
            self.end_headers()
            self.wfile.write(out)

        def _serve(self, method: str) -> None:
            n = int(self.headers.get("Content-Length") or 0)
            if n > MAX_BODY:
                status, res = 413, {"ok": False, "error": "request body too large"}
            else:
                body = self.rfile.read(n) if n else b""
                status, res = api.handle(method, self.path.split("?")[0], self.headers.get("Authorization"), body)
            out = json.dumps(res).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(out)))
            self.end_headers()
            self.wfile.write(out)

        def do_GET(self) -> None:  # noqa: N802
            if self._redirected():
                return
            if self.path.split("?")[0] in ("/", "/index.html"):
                self._page()
            else:
                self._serve("GET")

        def do_POST(self) -> None:  # noqa: N802
            if not self._redirected():
                self._serve("POST")

        def log_message(self, fmt: str, *args: Any) -> None:
            sys.stderr.write(f"{self.address_string()} {fmt % args}\n")

    return Handler


class TLSServer(ThreadingHTTPServer):
    """HTTPS: the TLS handshake runs in each request's own thread, so a slow
    or broken client can't hold up the others."""

    def __init__(self, addr: tuple[str, int], handler: type[BaseHTTPRequestHandler],
                 ctx: ssl.SSLContext):
        self.ctx = ctx
        super().__init__(addr, handler)

    def finish_request(self, request: Any, client_address: Any) -> None:
        request.settimeout(30)
        try:
            tls = self.ctx.wrap_socket(request, server_side=True)
        except (OSError, ssl.SSLError):
            return  # not TLS, or the client gave up
        try:
            self.RequestHandlerClass(tls, client_address, self)
        finally:
            tls.close()


def tls_context(cert_dir: str) -> ssl.SSLContext | None:
    cert, key = os.path.join(cert_dir, "cert.pem"), os.path.join(cert_dir, "key.pem")
    if not (os.path.isfile(cert) and os.path.isfile(key)):
        return None
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx.load_cert_chain(cert, key)
    return ctx


def split_bind(value: str) -> tuple[str, int]:
    host, _, port = value.rpartition(":")
    return host or "0.0.0.0", int(port)


def main() -> int:
    token_file = os.environ.get("AI_HID_TOKEN_FILE", "/etc/ai-hid/token")
    try:
        with open(token_file) as fh:
            token = fh.read().strip()
    except OSError as e:
        sys.exit(f"cannot read the API token: {e}")
    if len(token) < 16:
        sys.exit(f"{token_file}: the token is too short (run install.sh again)")
    hid = Hid(HidWriter(os.environ.get("AI_HID_KBD_DEV", "/dev/hidg0")),
              HidWriter(os.environ.get("AI_HID_MOUSE_DEV", "/dev/hidg1")))
    jiggler = Jiggler(HidWriter(os.environ.get("AI_HID_REL_DEV", "/dev/hidg2")),
                      os.environ.get("AI_HID_STATE", "/var/lib/ai-hid/jiggle.json"), usb_mounted)
    api = Api(hid, token, jiggler)
    threading.Thread(target=api.jiggle_forever, daemon=True).start()
    page = find_page()
    http_addr = split_bind(os.environ.get("AI_HID_BIND", "0.0.0.0:80"))
    ctx = tls_context(os.environ.get("AI_HID_TLS_DIR", "/etc/ai-hid/tls"))
    https_port = None
    if ctx:
        tls_addr = split_bind(os.environ.get("AI_HID_TLS_BIND", "0.0.0.0:443"))
        https_port = tls_addr[1]
        tls_server = TLSServer(tls_addr, make_handler(api, page), ctx)
        threading.Thread(target=tls_server.serve_forever, daemon=True).start()
        print(f"ai-hid-pi {VERSION}: HTTPS on {tls_addr[0]}:{tls_addr[1]}", file=sys.stderr)
    else:
        print("no TLS certificate: serving the API over plain HTTP to everyone", file=sys.stderr)
    server = ThreadingHTTPServer(http_addr, make_handler(api, page, https_port))
    print(f"ai-hid-pi {VERSION}: HTTP on {http_addr[0]}:{http_addr[1]}"
          + (" (API for this machine only; others are redirected)" if ctx else ""), file=sys.stderr)
    server.serve_forever()
    return 0


if __name__ == "__main__":
    sys.exit(main())
