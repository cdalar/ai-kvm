# Makefile — build and flash the AI keyboard + mouse firmware for the
# Seeed XIAO ESP32-S3.
#
#   make setup                 install arduino-cli's ESP32 core and ArduinoJson (pinned)
#   make                       compile, write dist/<name>-full.bin (needs usb_ai_hid/secrets.h)
#   make flash PORT=/dev/cu.usbmodem1101
#   make test                  run the MCP server, agent and Pi tests (needs uv)
#   make clean
#
# FQBN and versions come from build.env, the same file CI reads.
# Requires: arduino-cli. `flash` also needs esptool (pip install esptool).

include build.env

OUTDIR  := build-out
VERSION := $(shell git describe --tags --always --dirty 2>/dev/null || echo dev)
IMAGE   := dist/ai-kvm-xiao-$(CHIP)-$(VERSION)-full.bin
PORT    ?=
BAUD    ?= 921600

.PHONY: all setup build image flash test web clean help
all: image

setup:
	arduino-cli config init --overwrite
	arduino-cli config add board_manager.additional_urls \
	  https://raw.githubusercontent.com/espressif/arduino-esp32/gh-pages/package_esp32_index.json
	arduino-cli core update-index
	arduino-cli core install "esp32:esp32@$(CORE_VERSION)"
	arduino-cli lib install "ArduinoJson@$(ARDUINOJSON_VERSION)"

build:
	@test -f $(SKETCH)/secrets.h || { echo "$(SKETCH)/secrets.h is missing: run scripts/make-secrets.sh"; exit 1; }
	arduino-cli compile --fqbn "$(FQBN)" --warnings default --output-dir $(OUTDIR) $(SKETCH)

image: build
	SKETCH=$(SKETCH) bash scripts/make-full-image.sh $(OUTDIR) $(IMAGE)

# Writes the trimmed image at 0x0. Never flash build-out/*.merged.bin: it is
# padded to the whole chip. The firmware has no serial port, so put the board in
# download mode first: hold BOOT while plugging in the USB cable.
flash: image
	@test -n "$(PORT)" || { echo "PORT is required, e.g. make flash PORT=/dev/cu.usbmodem1101"; exit 1; }
	esptool --chip $(CHIP) --port "$(PORT)" --baud $(BAUD) write-flash 0x0 $(IMAGE)

# Embeds web/index.html in the firmware (usb_ai_hid/web_page.h).
web:
	python3 scripts/gen-web-page.py

MCP_DEPS := --with "mcp>=2.3,<3" --with "httpx>=0.27" --with "numpy>=1.26" \
            --with "opencv-python-headless>=4.9" --with pytest
test:
	uv run --no-project $(MCP_DEPS) pytest -q mcp/tests agent/tests pi/tests web/tests

clean:
	rm -rf build-out dist

help:
	@sed -n '4,8p' $(firstword $(MAKEFILE_LIST))
