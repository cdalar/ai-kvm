import asyncio
import json
import os
import sys
import time

import httpx
import numpy as np
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import ai_hid_mcp as m  # noqa: E402


# ---- fakes ----------------------------------------------------------------


def desktop(w=1920, h=1080, bar=96):
    """A busy 'screen' with black pillarbox bars of `bar` px on each side."""
    rng = np.random.default_rng(0)
    f = np.zeros((h, w, 3), np.uint8)
    f[:, bar:w - bar] = rng.integers(60, 255, (h, w - 2 * bar, 3), dtype=np.uint8)
    return f


class FakeCard:
    def __init__(self, frames):
        self.frames = list(frames)

    def read(self):
        time.sleep(0.005)
        if not self.frames:
            return False, None
        f = self.frames[0] if len(self.frames) == 1 else self.frames.pop(0)
        return True, f

    def release(self):
        pass


def capture_of(frame):
    return m.Capture(lambda: FakeCard([frame]))


class FakeDevice:
    """httpx transport that records requests and answers like the firmware."""

    def __init__(self, token="tok", fail=None):
        self.token, self.fail, self.calls = token, fail or {}, []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path.lstrip("/")
        body = json.loads(request.content or b"{}") if request.method == "POST" else None
        self.calls.append((path, body, request.headers.get("authorization")))
        if request.headers.get("authorization") != f"Bearer {self.token}":
            return httpx.Response(401, json={"ok": False, "error": "unauthorized"})
        if path in self.fail:
            status, err = self.fail[path]
            return httpx.Response(status, json={"ok": False, "error": err})
        if path == "status":
            return httpx.Response(200, json={"ok": True, "version": "0.1.0", "usb_mounted": True,
                                             "ip": "10.0.0.2", "rssi": -60})
        return httpx.Response(200, json={"ok": True, "ms": 1})


def device(fake=None, token="tok"):
    fake = fake or FakeDevice()
    return m.Device("http://dev", token, transport=httpx.MockTransport(fake)), fake


# ---- geometry -------------------------------------------------------------


def test_pillarbox_bars_are_stripped():
    assert m.find_content_box(desktop(bar=96)) == m.Box(96, 0, 1728, 1080)


def test_no_bars_keeps_full_frame():
    assert m.find_content_box(desktop(bar=0)) == m.Box(0, 0, 1920, 1080)


def test_one_sided_dark_edge_is_not_cut():
    f = desktop(bar=0)
    f[:, :200] = 0  # target's own screen is dark on the left only
    assert m.find_content_box(f) == m.Box(0, 0, 1920, 1080)


def test_parse_crop():
    assert m.parse_crop("auto") is None
    assert m.parse_crop("none") == m.Box(0, 0, 0, 0)
    assert m.parse_crop("96,0,1728,1080") == m.Box(96, 0, 1728, 1080)
    with pytest.raises(ValueError):
        m.parse_crop("1,2,3")


@pytest.mark.parametrize("shot_width", [1280, 1024, 1728, 4000])
def test_pixels_map_to_target_fraction(shot_width):
    cap = capture_of(desktop(bar=96))
    try:
        screen = m.Screen(cap, shot_width)
        shot = screen.shoot()
        assert shot.width == min(shot_width, 1728)
        assert abs(shot.width / shot.height - 1728 / 1080) < 0.01
        fx, fy = screen.to_fraction(shot.width / 2, shot.height / 2)
        assert abs(fx - 0.5) < 0.01 and abs(fy - 0.5) < 0.01
        fx, fy = screen.to_fraction(0, 0)
        assert fx < 0.01 and fy < 0.01
        with pytest.raises(ValueError):
            screen.to_fraction(shot.width, 0)
    finally:
        cap.close()


def test_1000_mode_maps_without_a_screenshot():
    cap = capture_of(desktop(bar=96))
    try:
        screen = m.Screen(cap, 1280, coords="1000")
        assert screen.to_fraction(500, 250) == (0.5, 0.25)
        assert screen.to_fraction(1000, 1000) == (1.0, 1.0)
        with pytest.raises(ValueError):
            screen.to_fraction(1001, 0)
        step = m.convert_step(screen, {"click": {"x": 100, "y": 900}})
        assert step["click"]["x"] == 0.1 and step["click"]["y"] == 0.9
    finally:
        cap.close()


def test_bad_coords_mode():
    with pytest.raises(ValueError):
        m.Screen(None, 1280, coords="percent")


def test_blank_frame_is_flagged_and_keeps_geometry(monkeypatch):
    monkeypatch.setattr(m, "WARMUP_S", 0)
    card = FakeCard([desktop(bar=96)])
    cap = m.Capture(lambda: card)
    try:
        screen = m.Screen(cap, 1280)
        assert not screen.shoot().blank
        card.frames = [np.zeros((1080, 1920, 3), np.uint8)]  # target goes dark
        time.sleep(0.1)
        s = screen.shoot()
        assert s.blank and s.box == m.Box(96, 0, 1728, 1080)
    finally:
        cap.close()


def test_waits_for_picture_during_warmup():
    card = FakeCard([np.zeros((1080, 1920, 3), np.uint8)])
    cap = m.Capture(lambda: card)
    try:
        import threading
        threading.Timer(0.5, lambda: setattr(card, "frames", [desktop(bar=96)])).start()
        s = m.Screen(cap, 1280).shoot()
        assert not s.blank and s.box == m.Box(96, 0, 1728, 1080)
    finally:
        cap.close()


# ---- capture reconnect -----------------------------------------------------


def test_capture_reconnects_after_card_goes_away():
    attempts = []

    def opener():
        attempts.append(1)
        if len(attempts) == 1:
            raise m.CaptureError("no device")
        return FakeCard([desktop()])

    cap = m.Capture(opener)
    try:
        assert cap.latest(wait=6).shape == (1080, 1920, 3)
        assert len(attempts) >= 2
    finally:
        cap.close()


def test_capture_error_reported_when_no_frames():
    cap = m.Capture(lambda: (_ for _ in ()).throw(m.CaptureError("no device")))
    try:
        with pytest.raises(m.CaptureError, match="no device"):
            cap.latest(wait=0.3)
    finally:
        cap.close()


# ---- device ---------------------------------------------------------------


def test_auth_header_and_status():
    dev, fake = device()
    assert dev.call("status")["version"] == "0.1.0"
    assert fake.calls[0] == ("status", None, "Bearer tok")


def test_wrong_token_is_explained():
    dev, _ = device(FakeDevice(token="other"))
    with pytest.raises(m.DeviceError, match="rejected the token"):
        dev.call("status")


def test_missing_token():
    dev, _ = device(token="")
    with pytest.raises(m.DeviceError, match="AI_HID_TOKEN"):
        dev.call("release")


@pytest.mark.parametrize("status,err", [(400, "unknown key \"hyper\""), (409, "busy"),
                                        (413, "text too long"), (422, "non-ASCII")])
def test_device_errors_are_relayed(status, err):
    dev, _ = device(FakeDevice(fail={"keys": (status, err)}))
    with pytest.raises(m.DeviceError) as e:
        dev.call("keys", {"keys": ["hyper"]})
    assert str(status) in str(e.value) and err in str(e.value)


def test_unreachable_device():
    def boom(request):
        raise httpx.ConnectError("refused")
    dev = m.Device("http://dev", "tok", transport=httpx.MockTransport(boom))
    with pytest.raises(m.DeviceError, match="cannot reach"):
        dev.call("status")


def test_long_text_is_chunked():
    dev, fake = device()
    text = "a" * (m.TYPE_CHUNK * 2 + 5)
    dev.type_text(text)
    sent = [b["text"] for p, b, _ in fake.calls if p == "type"]
    assert [len(s) for s in sent] == [m.TYPE_CHUNK, m.TYPE_CHUNK, 5]
    assert "".join(sent) == text


def test_non_ascii_rejected_before_sending():
    dev, fake = device()
    with pytest.raises(m.DeviceError, match="US-ASCII"):
        dev.type_text("héllo")
    assert fake.calls == []


# ---- tools ----------------------------------------------------------------


def run(mcp, name, args):
    return asyncio.run(mcp.call_tool(name, args))


def contents(result):
    assert not result.is_error, result.content
    return result.content


def test_tools_end_to_end():
    cap = capture_of(desktop(bar=96))
    try:
        screen = m.Screen(cap, 1280)
        dev, fake = device()
        mcp = m.build_server(screen, dev)

        blocks = contents(run(mcp, "screenshot", {}))
        assert blocks[0].type == "image" and blocks[0].mime_type == "image/jpeg"
        assert "1280x800" in blocks[1].text

        run(mcp, "click", {"x": 640, "y": 400})
        path, body, _ = fake.calls[-1]
        assert path == "mouse/click" and abs(body["x"] - 0.5) < 0.01 and abs(body["y"] - 0.5) < 0.01

        run(mcp, "run_sequence", {"steps": [{"keys": ["cmd", "space"]},
                                            {"click": {"x": 0, "y": 0}},
                                            {"drag": {"from": [0, 0], "to": [1279, 799]}}]})
        steps = fake.calls[-1][1]["steps"]
        assert steps[0] == {"keys": ["cmd", "space"]}
        assert steps[1]["click"]["x"] < 0.01
        assert steps[2]["drag"]["to"][0] > 0.99

        blocks = contents(run(mcp, "press_keys", {"keys": ["enter"], "screenshot_after_ms": 10}))
        assert blocks[0].type == "image" and "Pressed enter" in blocks[1].text

        text = contents(run(mcp, "status", {}))[0].text
        assert "firmware 0.1.0" in text and "picture area" in text
    finally:
        cap.close()


def test_exits_when_parent_dies(tmp_path):
    """A server whose launcher is killed must exit, not keep the card busy."""
    import subprocess
    if not sys.platform.startswith("linux"):
        pytest.skip("parent chain is read from /proc")
    code = (f"import sys, time; sys.path.insert(0, {os.path.dirname(m.__file__)!r}); "
            "import ai_hid_mcp as m; m.exit_when_orphaned(0.1); print('ready', flush=True); time.sleep(30)")
    # sh starts python and waits; killing sh orphans python
    sh = subprocess.Popen(["sh", "-c", f'{sys.executable} -c "{code}" & echo $!; wait'],
                          stdout=subprocess.PIPE, text=True)
    child = int(sh.stdout.readline())
    assert sh.stdout.readline().strip() == "ready"
    sh.kill()
    sh.wait()
    for _ in range(50):
        try:
            os.kill(child, 0)
        except ProcessLookupError:
            return
        time.sleep(0.1)
    os.kill(child, 9)
    pytest.fail("server kept running after its parent died")


def test_tls_verify_uses_the_local_ca_when_there_is_one(tmp_path, monkeypatch):
    import ssl
    import subprocess
    import shutil
    if not shutil.which("openssl"):
        pytest.skip("openssl not found")
    ca = tmp_path / "ca.pem"
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
                    "-keyout", str(tmp_path / "ca.key"), "-out", str(ca), "-subj", "/CN=test CA"],
                   check=True, capture_output=True)
    monkeypatch.delenv("AI_HID_CA", raising=False)
    monkeypatch.setattr(m, "DEFAULT_CA", str(tmp_path / "missing.pem"))
    assert m.tls_verify() is True
    monkeypatch.setattr(m, "DEFAULT_CA", str(ca))
    assert isinstance(m.tls_verify(), ssl.SSLContext)
    monkeypatch.setattr(m, "DEFAULT_CA", str(tmp_path / "missing.pem"))
    monkeypatch.setenv("AI_HID_CA", str(ca))
    assert isinstance(m.tls_verify(), ssl.SSLContext)
