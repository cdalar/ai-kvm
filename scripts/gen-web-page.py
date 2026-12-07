#!/usr/bin/env python3
"""Embeds web/index.html in the firmware as usb_ai_hid/web_page.h.

Run it after editing web/index.html: `make web`. The tests fail when the header
is out of date.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "web" / "index.html"
OUT = ROOT / "usb_ai_hid" / "web_page.h"
DELIM = "PAGE"


def render(html: str) -> str:
    if f"){DELIM}\"" in html:
        sys.exit(f"{SRC}: contains the raw-string delimiter ){DELIM}\"")
    return (
        "// Generated from web/index.html by scripts/gen-web-page.py. Do not edit.\n"
        "#pragma once\n"
        "#include <pgmspace.h>\n\n"
        f'static const char WEB_PAGE[] PROGMEM = R"{DELIM}({html}){DELIM}";\n'
    )


def main() -> int:
    OUT.write_text(render(SRC.read_text(encoding="utf-8")), encoding="utf-8")
    print(f"wrote {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
