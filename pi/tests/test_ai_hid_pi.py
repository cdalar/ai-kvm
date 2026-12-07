import json
import os
import re
import shutil
import struct
import subprocess
import sys
import threading
import urllib.request

import pytest

HERE = os.path.dirname(__file__)
sys.path.insert(0, os.path.join(HERE, ".."))
import ai_hid_pi as p  # noqa: E402

TOKEN = "t" * 32
AUTH = f"Bearer {TOKEN}"


class FakeDev:
    def __init__(self):
        self.reports = []

    def write(self, report):
        self.reports.append(bytes(report))


@pytest.fixture
def api():
    kbd, mouse = FakeDev(), FakeDev()
    a = p.Api(p.Hid(kbd, mouse, sleep=lambda s: None), TOKEN)
    a.kbd, a.mouse = kbd, mouse
    return a


def post(api, path, body):
    return api.handle("POST", path, AUTH, json.dumps(body).encode())


def kbd(mods, *keys):
    return bytes([mods, 0, *keys, *[0] * (6 - len(keys))])


def mouse(buttons, x, y, wheel=0, pan=0):
    return struct.pack("<BHHbb", buttons, x, y, wheel, pan)


# ---- auth and routing ------------------------------------------------------


def test_rejects_missing_or_wrong_token(api):
    assert api.handle("GET", "/status", None, b"")[0] == 401
    assert api.handle("POST", "/keys", "Bearer nope", b'{"keys":["a"]}')[0] == 401
    assert api.kbd.reports == []


def test_unknown_endpoint_and_wrong_method(api):
    assert api.handle("GET", "/nope", AUTH, b"")[0] == 404
    assert api.handle("GET", "/keys", AUTH, b"")[0] == 405


def test_status(api):
    status, res = api.handle("GET", "/status", AUTH, b"")
    assert status == 200 and res["ok"] and res["version"].endswith("-pi")
    assert set(res) >= {"usb_mounted", "ip", "rssi", "uptime_ms"}


# ---- keyboard --------------------------------------------------------------


def test_type_uses_us_layout_and_releases_each_key(api):
    assert post(api, "/type", {"text": "aA!\n"})[0] == 200
    assert api.kbd.reports == [
        kbd(0, 0x04), kbd(0),
        kbd(0x02, 0x04), kbd(0),
        kbd(0x02, 0x1E), kbd(0),
        kbd(0, 0x28), kbd(0),
    ]


def test_crlf_types_one_enter(api):
    post(api, "/type", {"text": "\r\n"})
    assert api.kbd.reports == [kbd(0, 0x28), kbd(0)]


def test_non_ascii_text_is_rejected_and_nothing_typed(api):
    status, res = post(api, "/type", {"text": "abç"})
    assert status == 422 and "index 2" in res["error"]
    assert api.kbd.reports == []


def test_text_too_long(api):
    assert post(api, "/type", {"text": "a" * 2001})[0] == 413


def test_combo_presses_in_order_then_releases(api):
    assert post(api, "/keys", {"keys": ["ctrl", "alt", "t"]})[0] == 200
    assert api.kbd.reports == [kbd(0x01), kbd(0x05), kbd(0x05, 0x17), kbd(0)]


def test_combo_names(api):
    post(api, "/keys", {"keys": ["cmd", "F13"]})
    assert api.kbd.reports[1] == kbd(0x08, 0x68)
    post(api, "/keys", {"keys": ["T"]})  # one character: shift added like the firmware
    assert api.kbd.reports[-2] == kbd(0x02, 0x17)


def test_unknown_key(api):
    status, res = post(api, "/keys", {"keys": ["ctrl", "hyper"]})
    assert status == 400 and "hyper" in res["error"]
    assert api.kbd.reports == []


def test_at_most_six_normal_keys(api):
    assert post(api, "/keys", {"keys": list("abcdefg")})[0] == 400
    assert post(api, "/keys", {"keys": ["ctrl", "shift", *"abcdef"]})[0] == 200


# ---- mouse -----------------------------------------------------------------


def test_move_maps_fraction_to_absolute(api):
    post(api, "/mouse/move", {"x": 0.5, "y": 1.5})
    assert api.mouse.reports == [mouse(0, 16384, 32767)]


def test_click_moves_then_double_clicks(api):
    post(api, "/mouse/click", {"x": 0, "y": 0, "button": "right", "count": 2})
    assert api.mouse.reports == [
        mouse(0, 0, 0), mouse(2, 0, 0), mouse(0, 0, 0), mouse(2, 0, 0), mouse(0, 0, 0)]


def test_click_needs_both_coordinates(api):
    assert post(api, "/mouse/click", {"x": 0.5})[0] == 400


def test_drag_holds_button_along_the_path(api):
    post(api, "/mouse/drag", {"from": [0, 0], "to": [1, 1], "duration_ms": 50})
    r = api.mouse.reports
    assert r[0] == mouse(0, 0, 0) and r[1] == mouse(1, 0, 0)
    assert r[-2] == mouse(1, 32767, 32767) and r[-1] == mouse(0, 32767, 32767)


def test_scroll_down_is_negative_wheel(api):
    post(api, "/mouse/move", {"x": 0.25, "y": 0.25})
    post(api, "/mouse/scroll", {"dy": 2, "dx": -1})
    assert api.mouse.reports[1:] == [mouse(0, 8192, 8192, -1, -1), mouse(0, 8192, 8192, -1, 0)]


# ---- sequence --------------------------------------------------------------


def test_sequence_with_hold(api):
    body = {"steps": [{"hold": ["cmd"], "click": {"x": 0, "y": 0}}, {"sleep_ms": 10}, {"text": "x"}]}
    assert post(api, "/sequence", body)[0] == 200
    assert api.kbd.reports == [kbd(0x08), kbd(0), kbd(0, 0x1B), kbd(0)]
    assert api.mouse.reports[1] == mouse(1, 0, 0)


def test_bad_step_anywhere_sends_nothing(api):
    body = {"steps": [{"keys": ["a"]}, {"text": "ok"}, {"keys": ["a"], "text": "both"}]}
    status, res = post(api, "/sequence", body)
    assert status == 400 and res["error"].startswith("step 2:")
    assert api.kbd.reports == [] and api.mouse.reports == []


def test_release_all(api):
    assert api.handle("POST", "/release", AUTH, b"")[0] == 200
    assert api.kbd.reports == [kbd(0)] and api.mouse.reports == [mouse(0, 0, 0)]


def test_target_not_reading_reports_503_and_releases(api):
    class Dead:
        def write(self, report):
            raise p.ApiError(503, "the target is not reading")
    api.hid.kbd = Dead()
    status, res = post(api, "/keys", {"keys": ["a"]})
    assert status == 503 and "not reading" in res["error"]


def test_bad_json(api):
    assert api.handle("POST", "/keys", AUTH, b"{nope")[0] == 400
    assert api.handle("POST", "/keys", AUTH, b"[1]")[0] == 400


# ---- HidWriter -------------------------------------------------------------


def test_hid_writer_times_out_when_nobody_reads(tmp_path, monkeypatch):
    monkeypatch.setattr(p, "WRITE_TIMEOUT_S", 0.05)
    w = p.HidWriter(str(tmp_path / "missing"))
    with pytest.raises(p.ApiError) as e:
        w.write(b"\0" * 8)
    assert e.value.status == 503


# ---- mouse jiggle ----------------------------------------------------------


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def jig(tmp_path=None, mounted=True):
    clock, rel = Clock(), FakeDev()
    path = str(tmp_path / "jiggle.json") if tmp_path else None
    return p.Jiggler(rel, path, mounted=lambda: mounted, clock=clock), clock, rel


def test_jiggle_is_on_by_default_and_waits_for_the_interval():
    j, clock, rel = jig()
    assert j.state() == {"enabled": True, "interval_s": 60}
    clock.t += 59
    assert not j.tick() and rel.reports == []
    clock.t += 1
    assert j.tick()
    assert rel.reports == [struct.pack("<Bbbb", 0, 1, 1, 0), struct.pack("<Bbbb", 0, -1, -1, 0)]
    assert not j.tick()  # the next one is a full interval away


def test_activity_postpones_the_jiggle():
    j, clock, rel = jig()
    clock.t += 50
    j.touch()
    clock.t += 50
    assert not j.tick()


def test_no_jiggle_when_disabled_or_unplugged():
    j, clock, rel = jig()
    j.update({"enabled": False})
    clock.t += 3600
    assert not j.tick()
    j2, clock2, rel2 = jig(mounted=False)
    clock2.t += 3600
    assert not j2.tick() and rel2.reports == []


def test_jiggle_settings_are_saved(tmp_path):
    j, _, _ = jig(tmp_path)
    j.update({"enabled": False, "interval_s": 30})
    j2, _, _ = jig(tmp_path)
    assert j2.state() == {"enabled": False, "interval_s": 30}


@pytest.mark.parametrize("body", [{"enabled": "no"}, {"interval_s": 5}, {"interval_s": 4000},
                                  {"interval_s": 30.5}, {"interval_s": True}])
def test_jiggle_rejects_bad_settings(body):
    j, _, _ = jig()
    with pytest.raises(p.ApiError):
        j.update(body)
    assert j.state() == {"enabled": True, "interval_s": 60}


def test_jiggle_endpoint(api):
    status, res = api.handle("GET", "/jiggle", AUTH, b"")
    assert status == 200 and res["enabled"] is True
    status, res = post(api, "/jiggle", {"enabled": False})
    assert status == 200 and res["enabled"] is False
    status, res = api.handle("GET", "/status", AUTH, b"")
    assert res["jiggle"] == {"enabled": False, "interval_s": 60}
    assert post(api, "/jiggle", {"interval_s": 1})[0] == 400
    assert api.handle("GET", "/jiggle", None, b"")[0] == 401


def test_actions_count_as_activity(api):
    clock = Clock()
    api.jiggler = p.Jiggler(FakeDev(), mounted=lambda: True, clock=clock)
    clock.t += 59
    post(api, "/keys", {"keys": ["enter"]})
    clock.t += 30
    assert not api.jiggler.tick()


def test_relative_mouse_descriptor_matches_4_byte_reports():
    assert input_report_bits(descriptor("REL_DESC")) == 32


# ---- over real HTTP, as the MCP server calls it ----------------------------


def test_http_round_trip(api):
    server = p.ThreadingHTTPServer(("127.0.0.1", 0), p.make_handler(api))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        url = f"http://127.0.0.1:{server.server_address[1]}/keys"
        req = urllib.request.Request(url, data=b'{"keys":["enter"]}', method="POST",
                                     headers={"Authorization": AUTH, "Content-Type": "application/json"})
        with urllib.request.urlopen(req) as r:
            assert json.load(r)["ok"] is True
        assert api.kbd.reports[0] == kbd(0, 0x28)
    finally:
        server.shutdown()


def test_web_page_is_served_without_a_token(api):
    page = os.path.join(HERE, "..", "..", "web", "index.html")
    server = p.ThreadingHTTPServer(("127.0.0.1", 0), p.make_handler(api, p.Path(page)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{server.server_address[1]}/") as r:
            assert r.headers["Content-Type"].startswith("text/html")
            assert b"<title>Keyboard</title>" in r.read()
        assert api.kbd.reports == []
    finally:
        server.shutdown()


def test_find_page_uses_the_repo_copy():
    assert p.find_page() is not None and p.find_page().name == "index.html"


def make_cert(tmp_path):
    if not shutil.which("openssl"):
        pytest.skip("openssl not found")
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
                    "-keyout", str(tmp_path / "key.pem"), "-out", str(tmp_path / "cert.pem"),
                    "-subj", "/CN=localhost", "-addext", "subjectAltName=IP:127.0.0.1"],
                   check=True, capture_output=True)
    return str(tmp_path)


def test_https_round_trip(api, tmp_path):
    import ssl
    d = make_cert(tmp_path)
    server = p.TLSServer(("127.0.0.1", 0), p.make_handler(api), p.tls_context(d))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        ctx = ssl.create_default_context(cafile=os.path.join(d, "cert.pem"))
        url = f"https://127.0.0.1:{server.server_address[1]}/keys"
        req = urllib.request.Request(url, data=b'{"keys":["enter"]}', method="POST",
                                     headers={"Authorization": AUTH, "Content-Type": "application/json"})
        with urllib.request.urlopen(req, context=ctx) as r:
            assert json.load(r)["ok"] is True
        assert api.kbd.reports[0] == kbd(0, 0x28)
    finally:
        server.shutdown()


def test_tls_context_needs_both_files(tmp_path):
    assert p.tls_context(str(tmp_path)) is None


def test_plain_http_redirects_remote_clients(api, monkeypatch):
    import http.client
    monkeypatch.setattr(p, "is_loopback", lambda host: False)
    server = p.ThreadingHTTPServer(("127.0.0.1", 0), p.make_handler(api, None, https_port=443))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        c = http.client.HTTPConnection("127.0.0.1", server.server_address[1])
        c.request("POST", "/keys", body=b'{"keys":["enter"]}',
                  headers={"Authorization": AUTH, "Host": "pi-test.local:80"})
        r = c.getresponse()
        assert r.status == 308 and r.getheader("Location") == "https://pi-test.local/keys"
        assert api.kbd.reports == []  # nothing typed over plain HTTP
    finally:
        server.shutdown()


def test_plain_http_still_serves_this_machine(api):
    server = p.ThreadingHTTPServer(("127.0.0.1", 0), p.make_handler(api, None, https_port=443))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        req = urllib.request.Request(f"http://127.0.0.1:{server.server_address[1]}/status",
                                     headers={"Authorization": AUTH})
        with urllib.request.urlopen(req) as r:
            assert json.load(r)["ok"] is True
    finally:
        server.shutdown()


# ---- gadget descriptors ----------------------------------------------------


def descriptor(name):
    """The bytes ai-hid-gadget.sh writes, produced by bash's printf %b."""
    if not shutil.which("bash"):
        pytest.skip("bash not found")
    script = os.path.join(HERE, "..", "ai-hid-gadget.sh")
    src = open(script).read()
    line = re.search(rf"^{name}='[^']*'$", src, re.M).group(0)
    return subprocess.run(["bash", "-c", f'{line}; printf %b "${name}"'],
                          capture_output=True, check=True).stdout


def input_report_bits(desc):
    """Sum of Report Size x Report Count over Input items (no report IDs)."""
    i, size, count, bits = 0, 0, 0, 0
    while i < len(desc):
        b = desc[i]
        n = (0, 1, 2, 4)[b & 3]
        val = int.from_bytes(desc[i + 1:i + 1 + n], "little")
        tag = b & 0xFC
        if tag == 0x74:
            size = val
        elif tag == 0x94:
            count = val
        elif tag == 0x84:
            pytest.fail("descriptor uses report IDs; ai_hid_pi.py does not send them")
        elif tag == 0x80:
            bits += size * count
        i += 1 + n
    return bits


def test_keyboard_descriptor_matches_8_byte_reports():
    d = descriptor("KBD_DESC")
    assert d[:4] == bytes([0x05, 0x01, 0x09, 0x06]) and d[-1] == 0xC0
    assert input_report_bits(d) == 8 * 8


def test_descriptors_are_written_in_one_write():
    """configfs keeps only the last write() to report_desc, so a descriptor
    holding a 0x0a byte must not be written with a bare printf."""
    src = open(os.path.join(HERE, "..", "ai-hid-gadget.sh")).read()
    assert 0x0A in descriptor("MOUSE_DESC")
    assert not re.search(r"printf[^|\n]*>\s*\S*report_desc", src)
    assert re.search(r"write_desc\(\)\s*\{[^}]*dd [^}]*iflag=fullblock", src)


def test_mouse_descriptor_matches_7_byte_reports():
    d = descriptor("MOUSE_DESC")
    assert input_report_bits(d) == 7 * 8 == len(mouse(0, 0, 0)) * 8
