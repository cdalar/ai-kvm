import importlib.util
import os
import re

ROOT = os.path.join(os.path.dirname(__file__), "..", "..")


def load_gen():
    spec = importlib.util.spec_from_file_location("gen", os.path.join(ROOT, "scripts", "gen-web-page.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_firmware_header_matches_the_page():
    gen = load_gen()
    want = gen.render(gen.SRC.read_text(encoding="utf-8"))
    assert gen.OUT.read_text(encoding="utf-8") == want, "usb_ai_hid/web_page.h is stale: run `make web`"


def test_page_is_self_contained():
    html = open(os.path.join(ROOT, "web", "index.html"), encoding="utf-8").read()
    # The device may have no internet: no external scripts, styles or fonts.
    assert not re.search(r'(src|href)="(https?:)?//', html)


def test_page_only_uses_keys_the_device_knows():
    html = open(os.path.join(ROOT, "web", "index.html"), encoding="utf-8").read()
    ino = open(os.path.join(ROOT, "usb_ai_hid", "usb_ai_hid.ino"), encoding="utf-8").read()
    known = set(re.findall(r'\{"([a-z0-9]+)", KEY_', ino))
    combos = re.findall(r'data-k="([^"]+)"', html)
    assert combos
    for combo in combos:
        for k in combo.split("+"):
            assert len(k) == 1 or k in known, f"{combo}: unknown key {k}"
    for name in re.findall(r':\s*"([a-z0-9]+)"', html.split("const SPECIAL")[1].split("};")[0]):
        assert name in known, f"SPECIAL maps to unknown key {name}"


def test_dead_key_option_covers_the_us_international_dead_keys():
    html = open(os.path.join(ROOT, "web", "index.html"), encoding="utf-8").read()
    assert 'id="deadKeys"' in html
    cls = re.search(r"text\.replace\(/\[([^\]]+)\]/g, \(c\) => c \+ \" \"\)", html)
    assert cls, "forLayout should follow each dead key with a space"
    assert set(cls.group(1)) == set("\"'`~^")
    # Both typing paths go through it.
    assert "text = forLayout(forEditor(text));" in html
    assert "const text = forLayout(pendingText);" in html


def test_indent_option_strips_leading_whitespace_of_typed_lines():
    html = open(os.path.join(ROOT, "web", "index.html"), encoding="utf-8").read()
    assert 'id="noIndent"' in html
    assert r'text.replace(/\n[ \t]+/g, "\n")' in html
    # Only the Type path: live keys are what the person presses.
    assert "text = forLayout(forEditor(text));" in html
    assert "const text = forLayout(pendingText);" in html
