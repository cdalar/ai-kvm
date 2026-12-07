#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = [
#   "httpx>=0.27",
#   "numpy>=1.26",
#   "opencv-python-headless>=4.9",
# ]
# ///
"""Operate the target with a local vision model only (no cloud).

Each step: screenshot from the capture card -> Holo3.1 on this machine picks
one tool call -> you confirm -> the XIAO types or clicks. See
docs/plans/local-agent.md.

Usage:
  agent/local_agent.py "open TextEdit and type hello"
  agent/local_agent.py --max-steps 15 --think "..."

Configuration: ~/.config/ai-kvm/env (AI_HID_URL, AI_HID_TOKEN), plus
  AI_KVM_LLM_URL    default http://127.0.0.1:8082/v1 (must be local/LAN)
  AI_KVM_LLM_MODEL  default holo3.1-35b-a3b
"""

from __future__ import annotations

import argparse
import base64
import datetime as dt
import ipaddress
import json
import os
import socket
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable
from urllib.parse import urlparse

import cv2
import httpx
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "mcp"))
from ai_hid_mcp import (  # noqa: E402
    DEFAULT_URL, Capture, CaptureError, Device, DeviceError, Screen, parse_crop, tls_verify,
)

DEFAULT_LLM_URL = "http://127.0.0.1:8082/v1"
DEFAULT_MODEL = "holo3.1-35b-a3b"
MAX_FAILURES = 3

SYSTEM_PROMPT = """\
You operate a {os} computer for the user through its real keyboard and mouse.
Each turn you get the task, what you did so far, and a screenshot of the
current screen. Reply with exactly ONE tool call: the single next action.

Rules:
- Coordinates are 0-1000 of the screenshot: (0,0) top-left, (1000,1000)
  bottom-right. Click the center of the element.
- Only click things you can actually see in this screenshot. If the element is
  not visible, open it another way (search, menus, keyboard), scroll, or call
  give_up. Never guess.
- After opening an app or window, call wait until it is ready before typing.
- The keyboard layout is US. Use {mod} for shortcuts ({examples}).
- Check the screenshot to see whether your previous action worked before going
  on. If it did not, try something different instead of repeating it.
- When the task is complete, call done with a short summary of the result.
"""

OS_HINTS = {
    "macos": ("macOS", "cmd", 'e.g. ["cmd","space"] opens Spotlight'),
    "windows": ("Windows", "ctrl / win", 'e.g. ["win"] opens the Start menu'),
    "linux": ("Linux", "ctrl / super", 'e.g. ["ctrl","alt","t"] opens a terminal on Ubuntu'),
}


def _fn(name: str, description: str, props: dict, required: list[str]) -> dict:
    return {"type": "function", "function": {
        "name": name, "description": description,
        "parameters": {"type": "object", "properties": props, "required": required}}}


_XY = {"x": {"type": "integer", "minimum": 0, "maximum": 1000},
       "y": {"type": "integer", "minimum": 0, "maximum": 1000}}

TOOLS = [
    _fn("click", "Click on a visible element.",
        {**_XY, "element": {"type": "string", "description": "what you are clicking"},
         "button": {"type": "string", "enum": ["left", "right", "middle"]},
         "count": {"type": "integer", "minimum": 1, "maximum": 3,
                   "description": "2 = double-click"}},
        ["x", "y", "element"]),
    _fn("type_text", "Type text into the focused field. \\n presses Enter.",
        {"text": {"type": "string"}}, ["text"]),
    _fn("press_keys", "Press a key or a combination, e.g. [\"cmd\",\"space\"] or [\"enter\"].",
        {"keys": {"type": "array", "items": {"type": "string"}}}, ["keys"]),
    _fn("scroll", "Scroll by wheel notches at a point. dy > 0 scrolls down.",
        {**_XY, "dy": {"type": "integer"}}, ["x", "y", "dy"]),
    _fn("drag", "Press at one point, move to another, release.",
        {"x1": _XY["x"], "y1": _XY["y"], "x2": _XY["x"], "y2": _XY["y"]},
        ["x1", "y1", "x2", "y2"]),
    _fn("wait", "Wait for the screen to change, e.g. while an app opens.",
        {"seconds": {"type": "number", "minimum": 0.5, "maximum": 10}}, ["seconds"]),
    _fn("done", "The task is complete.", {"summary": {"type": "string"}}, ["summary"]),
    _fn("give_up", "The task cannot be completed.", {"reason": {"type": "string"}}, ["reason"]),
]
TOOL_NAMES = {t["function"]["name"] for t in TOOLS}


# ---- local-only guard -------------------------------------------------------


def is_local_url(url: str) -> bool:
    """True if every address the URL's host resolves to is loopback or private."""
    host = urlparse(url).hostname
    if not host:
        return False
    try:
        addrs = {ai[4][0] for ai in socket.getaddrinfo(host, None)}
    except socket.gaierror:
        return False
    for a in addrs:
        ip = ipaddress.ip_address(a.split("%")[0])
        if not (ip.is_loopback or ip.is_private or ip.is_link_local):
            return False
    return bool(addrs)


# ---- LLM ----------------------------------------------------------------------


class LLMError(RuntimeError):
    pass


class LLM:
    """OpenAI-compatible chat endpoint (llama-server)."""

    def __init__(self, url: str, model: str, think: bool = False,
                 transport: httpx.BaseTransport | None = None):
        self.url, self.model, self.think = url.rstrip("/"), model, think
        self.client = httpx.Client(timeout=300, transport=transport)

    def chat(self, messages: list[dict], tools: list[dict]) -> dict:
        body = {
            "model": self.model,
            "messages": messages,
            "tools": tools,
            "temperature": 0.0,
            "chat_template_kwargs": {"enable_thinking": self.think},
        }
        try:
            r = self.client.post(f"{self.url}/chat/completions", json=body)
            r.raise_for_status()
            return r.json()["choices"][0]["message"]
        except (httpx.HTTPError, KeyError, IndexError, ValueError) as e:
            raise LLMError(f"local model at {self.url} failed: {e}") from e


# ---- agent ----------------------------------------------------------------------


@dataclass
class Action:
    name: str
    args: dict

    def describe(self) -> str:
        a = self.args
        if self.name == "click":
            n = a.get("count", 1)
            kind = {1: "click", 2: "double-click"}.get(n, f"{n}x click")
            btn = "" if a.get("button", "left") == "left" else f" ({a['button']})"
            return f"{kind}{btn} \"{a.get('element', '?')}\" at {a['x']},{a['y']}"
        if self.name == "type_text":
            return f"type {a['text']!r}"
        if self.name == "press_keys":
            return "press " + "+".join(a["keys"])
        if self.name == "scroll":
            return f"scroll {a['dy']:+d} at {a['x']},{a['y']}"
        if self.name == "drag":
            return f"drag {a['x1']},{a['y1']} -> {a['x2']},{a['y2']}"
        if self.name == "wait":
            return f"wait {a['seconds']}s"
        return f"{self.name}: {next(iter(a.values()), '')}"


@dataclass
class Result:
    status: str          # done | gave_up | stopped | max_steps | failed | interrupted
    summary: str
    steps: int
    history: list[str] = field(default_factory=list)


def frac(v: float) -> float:
    return min(max(float(v), 0.0), 1000.0) / 1000.0


def parse_tool_call(message: dict) -> Action | None:
    calls = message.get("tool_calls") or []
    if not calls:
        return None
    fn = calls[0].get("function", {})
    name = fn.get("name")
    if name not in TOOL_NAMES:
        return None
    raw = fn.get("arguments") or "{}"
    try:
        args = json.loads(raw) if isinstance(raw, str) else dict(raw)
    except ValueError:
        return None
    required = next(t for t in TOOLS if t["function"]["name"] == name)["function"]["parameters"]["required"]
    if any(k not in args for k in required):
        return None
    return Action(name, args)


def mark(jpeg: bytes, action: Action) -> bytes:
    """Draw where a pointer action will land, for the confirmation prompt."""
    img = cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_COLOR)
    h, w = img.shape[:2]
    pts = []
    if action.name in ("click", "scroll"):
        pts = [(action.args["x"], action.args["y"])]
    elif action.name == "drag":
        pts = [(action.args["x1"], action.args["y1"]), (action.args["x2"], action.args["y2"])]
    for x, y in pts:
        c = (int(frac(x) * w), int(frac(y) * h))
        for r in (6, 14, 22):
            cv2.circle(img, c, r, (0, 0, 255), 3)
    return cv2.imencode(".jpg", img)[1].tobytes()


class Agent:
    def __init__(self, screen: Screen, device: Device, llm: LLM,
                 confirm: Callable[[int, Action, Path], str], log_dir: Path,
                 os_name: str = "macos", max_steps: int = 25, settle_ms: int = 800,
                 say: Callable[[str], None] = print):
        self.screen, self.device, self.llm = screen, device, llm
        self.confirm, self.log_dir, self.say = confirm, log_dir, say
        self.max_steps, self.settle = max_steps, settle_ms / 1000
        name, mod, examples = OS_HINTS[os_name]
        self.system = SYSTEM_PROMPT.format(os=name, mod=mod, examples=examples)

    def messages(self, task: str, history: list[str], jpeg: bytes, reminder: str = "") -> list[dict]:
        done = "\n".join(f"{i}. {h}" for i, h in enumerate(history, 1)) or "(nothing yet)"
        text = f"Task: {task}\n\nActions so far:\n{done}\n\nThe screenshot shows the screen now. " \
               "Call exactly one tool for the next action."
        if reminder:
            text += f"\n\n{reminder}"
        url = "data:image/jpeg;base64," + base64.b64encode(jpeg).decode()
        return [{"role": "system", "content": self.system},
                {"role": "user", "content": [{"type": "image_url", "image_url": {"url": url}},
                                             {"type": "text", "text": text}]}]

    def execute(self, action: Action) -> str:
        a, dev = action.args, self.device
        if action.name == "click":
            dev.call("mouse/click", {"x": frac(a["x"]), "y": frac(a["y"]),
                                     "button": a.get("button", "left"), "count": int(a.get("count", 1))})
        elif action.name == "type_text":
            dev.type_text(a["text"])
        elif action.name == "press_keys":
            dev.call("keys", {"keys": list(a["keys"])})
        elif action.name == "scroll":
            dev.call("mouse/move", {"x": frac(a["x"]), "y": frac(a["y"])})
            dev.call("mouse/scroll", {"dy": int(a["dy"]), "dx": 0})
        elif action.name == "drag":
            dev.call("mouse/drag", {"from": [frac(a["x1"]), frac(a["y1"])],
                                    "to": [frac(a["x2"]), frac(a["y2"])], "duration_ms": 400})
        elif action.name == "wait":
            time.sleep(min(max(float(a["seconds"]), 0.5), 10))
        return "ok"

    def log(self, step: int, name: str, data: dict | bytes) -> Path:
        p = self.log_dir / f"step-{step:02d}-{name}"
        if isinstance(data, bytes):
            p.write_bytes(data)
        else:
            p.write_text(json.dumps(data, indent=2))
        return p

    def run(self, task: str) -> Result:
        self.log_dir.mkdir(parents=True, exist_ok=True)
        history: list[str] = []
        failures = 0
        step = 0
        try:
            while step < self.max_steps:
                step += 1
                shot = self.screen.shoot()
                if shot.blank:
                    return self._finish(Result("failed", "the screen is blank (target asleep?)", step, history))
                self.log(step, "screen.jpg", shot.jpeg)

                t0 = time.monotonic()
                message = self.llm.chat(self.messages(task, history, shot.jpeg), TOOLS)
                action = parse_tool_call(message)
                if action is None:
                    message = self.llm.chat(self.messages(
                        task, history, shot.jpeg,
                        "Your last reply had no valid tool call. Reply with exactly one tool call."), TOOLS)
                    action = parse_tool_call(message)
                think_s = time.monotonic() - t0
                self.log(step, "model.json", {"message": message, "seconds": round(think_s, 2)})
                if action is None:
                    return self._finish(Result("failed", "the model did not return a valid tool call",
                                               step, history))

                self.say(f"step {step}: {action.describe()}   ({think_s:.1f}s)")
                if action.name == "done":
                    return self._finish(Result("done", action.args["summary"], step, history))
                if action.name == "give_up":
                    return self._finish(Result("gave_up", action.args["reason"], step, history))

                marked = self.log(step, "action.jpg", mark(shot.jpeg, action))
                answer = self.confirm(step, action, marked)
                if answer == "q":
                    return self._finish(Result("stopped", "stopped by the user", step, history))
                if answer == "n":
                    history.append(f"{action.describe()} -> skipped: the user rejected this action")
                    continue

                try:
                    outcome = self.execute(action)
                    failures = 0
                except DeviceError as e:
                    outcome = f"failed: {e}"
                    failures += 1
                history.append(f"{action.describe()} -> {outcome}")
                self.log(step, "result.json", {"action": action.__dict__, "outcome": outcome})
                if failures >= MAX_FAILURES:
                    return self._finish(Result("failed", f"{MAX_FAILURES} actions failed in a row: {outcome}",
                                               step, history))
                time.sleep(self.settle)
            return self._finish(Result("max_steps", f"stopped after {self.max_steps} steps", step, history))
        except KeyboardInterrupt:
            return self._finish(Result("interrupted", "interrupted (Ctrl+C)", step, history))

    def _finish(self, result: Result) -> Result:
        try:
            self.device.call("release")
        except DeviceError:
            pass
        (self.log_dir / "run.json").write_text(json.dumps(result.__dict__, indent=2))
        return result


# ---- CLI ----------------------------------------------------------------------


def ask(step: int, action: Action, marked: Path) -> str:
    print(f"         preview: {marked}")
    while True:
        try:
            a = input("         run it? [Enter]=yes  n=skip  q=quit: ").strip().lower()
        except EOFError:
            return "q"
        if a in ("", "y", "yes"):
            return "y"
        if a in ("n", "q"):
            return a


def mcp_server_running() -> bool:
    for cmdline in Path("/proc").glob("[0-9]*/cmdline"):
        try:
            if b"ai_hid_mcp.py" in cmdline.read_bytes():
                return True
        except OSError:
            pass
    return False


def load_env_file(path: Path) -> None:
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip())


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("task")
    ap.add_argument("--max-steps", type=int, default=25)
    ap.add_argument("--os", choices=sorted(OS_HINTS), default="macos", help="the target's OS")
    ap.add_argument("--think", action="store_true", help="let the model reason first (slower)")
    ap.add_argument("--settle-ms", type=int, default=800)
    args = ap.parse_args(argv)

    load_env_file(Path.home() / ".config/ai-kvm/env")
    llm_url = os.environ.get("AI_KVM_LLM_URL", DEFAULT_LLM_URL)
    if not is_local_url(llm_url):
        print(f"refusing {llm_url}: the model must run on this machine or the LAN", file=sys.stderr)
        return 2
    if mcp_server_running():
        print("the MCP server (Claude) is using the capture card; close that session first",
              file=sys.stderr)
        return 2

    capture = Capture(Capture.open_card(os.environ.get("AI_HID_CAPTURE", "auto")))
    screen = Screen(capture, int(os.environ.get("AI_HID_SHOT_WIDTH", "1280")),
                    parse_crop(os.environ.get("AI_HID_CROP", "auto")))
    device = Device(os.environ.get("AI_HID_URL", DEFAULT_URL), os.environ.get("AI_HID_TOKEN", ""),
                    verify=tls_verify())
    llm = LLM(llm_url, os.environ.get("AI_KVM_LLM_MODEL", DEFAULT_MODEL), think=args.think)
    log_dir = Path.home() / ".local/state/ai-kvm/runs" / dt.datetime.now().strftime("%Y%m%d-%H%M%S")

    print(f"task: {args.task}\nmodel: {llm.model} at {llm_url}\nlog: {log_dir}\n")
    agent = Agent(screen, device, llm, ask, log_dir, args.os, args.max_steps, args.settle_ms)
    try:
        result = agent.run(args.task)
    except (CaptureError, LLMError, DeviceError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    finally:
        capture.close()
    print(f"\n{result.status}: {result.summary}  ({result.steps} steps)")
    return 0 if result.status == "done" else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
