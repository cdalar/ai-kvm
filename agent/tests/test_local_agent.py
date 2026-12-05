import json
import os
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parent.parent / "mcp" / "tests"))
import local_agent as la  # noqa: E402
from test_ai_hid_mcp import FakeCard, FakeDevice, desktop, device  # noqa: E402

import ai_hid_mcp as m  # noqa: E402


def call(name, **args):
    return {"role": "assistant", "content": "",
            "tool_calls": [{"type": "function", "function": {"name": name, "arguments": json.dumps(args)}}]}


class FakeLLM:
    def __init__(self, replies):
        self.replies, self.seen = list(replies), []

    def chat(self, messages, tools):
        self.seen.append(messages)
        return self.replies.pop(0)


@pytest.fixture
def screen():
    cap = m.Capture(lambda: FakeCard([desktop(bar=96)]))
    yield m.Screen(cap, 1280)
    cap.close()


def make(screen, tmp_path, replies, confirm=lambda *a: "y", fake=None, max_steps=25):
    dev, fake = device(fake)
    llm = FakeLLM(replies)
    agent = la.Agent(screen, dev, llm, confirm, tmp_path / "run", max_steps=max_steps,
                     settle_ms=0, say=lambda s: None)
    return agent, llm, fake


def device_calls(fake):
    return [(p, b) for p, b, _ in fake.calls if p != "release"]


def test_runs_actions_until_done(screen, tmp_path):
    agent, _, fake = make(screen, tmp_path, [
        call("press_keys", keys=["cmd", "space"]),
        call("type_text", text="TextEdit\n"),
        call("click", x=500, y=250, element="New Document"),
        call("done", summary="opened"),
    ])
    r = agent.run("open TextEdit")
    assert r.status == "done" and r.summary == "opened" and r.steps == 4
    calls = device_calls(fake)
    assert calls[0] == ("keys", {"keys": ["cmd", "space"]})
    assert calls[1][0] == "type" and calls[1][1]["text"] == "TextEdit\n"
    assert calls[2] == ("mouse/click", {"x": 0.5, "y": 0.25, "button": "left", "count": 1})
    assert ("release", {}) in [(p, b) for p, b, _ in fake.calls]
    assert (tmp_path / "run" / "run.json").exists()
    assert (tmp_path / "run" / "step-03-action.jpg").exists()


def test_coordinates_are_clamped_to_screen():
    assert la.frac(-5) == 0.0 and la.frac(1200) == 1.0 and la.frac(250) == 0.25


def test_only_latest_screenshot_is_sent(screen, tmp_path):
    agent, llm, _ = make(screen, tmp_path, [call("wait", seconds=0.5), call("done", summary="ok")])
    agent.run("t")
    for msgs in llm.seen:
        images = [c for msg in msgs if isinstance(msg["content"], list)
                  for c in msg["content"] if c["type"] == "image_url"]
        assert len(images) == 1
    assert "wait 0.5s -> ok" in llm.seen[1][1]["content"][1]["text"]


def test_one_retry_without_tool_call(screen, tmp_path):
    agent, llm, _ = make(screen, tmp_path, [{"content": "I will click"}, call("done", summary="ok")])
    assert agent.run("t").status == "done"
    assert "no valid tool call" in llm.seen[1][1]["content"][1]["text"]


def test_stops_after_second_reply_without_tool_call(screen, tmp_path):
    agent, _, _ = make(screen, tmp_path, [{"content": "hm"}, {"content": "hm"}])
    assert agent.run("t").status == "failed"


def test_unknown_tool_or_missing_args_is_not_a_tool_call():
    assert la.parse_tool_call(call("format_disk")) is None
    assert la.parse_tool_call(call("click", x=1, y=2)) is None  # no element
    assert la.parse_tool_call(call("click", x=1, y=2, element="OK")).name == "click"


def test_step_limit(screen, tmp_path):
    agent, _, _ = make(screen, tmp_path, [call("wait", seconds=0.5)] * 3, max_steps=3)
    r = agent.run("t")
    assert r.status == "max_steps" and r.steps == 3


def test_give_up(screen, tmp_path):
    agent, _, _ = make(screen, tmp_path, [call("give_up", reason="no such app")])
    r = agent.run("t")
    assert r.status == "gave_up" and r.summary == "no such app"


def test_three_failures_in_a_row_stop(screen, tmp_path):
    fake = FakeDevice(fail={"keys": (400, "unknown key")})
    agent, _, _ = make(screen, tmp_path, [call("press_keys", keys=["hyper"])] * 5, fake=fake)
    r = agent.run("t")
    assert r.status == "failed" and r.steps == 3 and "unknown key" in r.summary


def test_confirm_skip_and_quit(screen, tmp_path):
    answers = iter(["n", "q"])
    agent, llm, fake = make(screen, tmp_path,
                            [call("press_keys", keys=["enter"]), call("press_keys", keys=["enter"])],
                            confirm=lambda *a: next(answers))
    r = agent.run("t")
    assert r.status == "stopped"
    assert device_calls(fake) == []  # nothing ran
    assert "skipped" in llm.seen[1][1]["content"][1]["text"]


def test_ctrl_c_releases_everything(screen, tmp_path):
    def interrupt(*a):
        raise KeyboardInterrupt
    agent, _, fake = make(screen, tmp_path, [call("press_keys", keys=["enter"])], confirm=interrupt)
    assert agent.run("t").status == "interrupted"
    assert fake.calls[-1][0] == "release"


def test_blank_screen_stops(tmp_path, monkeypatch):
    import numpy as np
    monkeypatch.setattr(m, "WARMUP_S", 0)
    cap = m.Capture(lambda: FakeCard([np.zeros((1080, 1920, 3), np.uint8)]))
    try:
        agent, _, _ = make(m.Screen(cap, 1280), tmp_path, [])
        assert agent.run("t").status == "failed"
    finally:
        cap.close()


@pytest.mark.parametrize("url,ok", [
    ("http://127.0.0.1:8082/v1", True),
    ("http://localhost:8082/v1", True),
    ("http://192.168.1.20:8080/v1", True),
    ("http://8.8.8.8/v1", False),
    ("not a url", False),
])
def test_local_only_guard(url, ok):
    assert la.is_local_url(url) is ok


def test_cli_refuses_remote_llm(monkeypatch, capsys):
    monkeypatch.setenv("AI_KVM_LLM_URL", "http://8.8.8.8/v1")
    monkeypatch.setattr(la.Path, "home", lambda: Path("/nonexistent"))
    assert la.main(["do something"]) == 2
    assert "refusing" in capsys.readouterr().err
