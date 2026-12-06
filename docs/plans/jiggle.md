# Plan: keep-awake jiggle in the AI firmware

Status: **proposed 2026-12-06.**

## Goal

The `usb_ai_hid` firmware should also do what `usb-mouse-jiggler` does: keep
the target from going idle (screen lock, "away" status, sleep), so one XIAO is
enough. Today it only moves the pointer when the API tells it to.

## Behaviour

- **On by default.** Every 30–40 s (random, like the jiggler) the board nudges
  the pointer 2 px right and straight back.
- **Only when idle.** A nudge happens only if no API action ran in the last
  30 s. It never fires during an action, so it can't spoil a click or a drag.
- **The pointer stays where it is.** The nudge is a *relative* move, so it
  works even after someone moved the cursor with the real trackpad.
- **Works without Wi-Fi.** Jiggling doesn't need the network, so the board
  is a plain jiggler too when Wi-Fi is down.

## Why a third HID interface

The firmware's mouse is *absolute* (it jumps to x,y). An absolute nudge would
first jump the cursor to the last position the AI used, which is wrong when a
person has moved it since. So the board gets a small **relative mouse** next
to the keyboard and the absolute mouse:

- The core's `USBHIDMouse` can't be used for this: it shares the report ID
  of `USBHIDAbsoluteMouse`. Instead, a ~30-line `USBHIDDevice` subclass with
  its own report ID sends only relative x/y moves.
- The target sees one more pointing device on the same USB cable; no driver
  needed on macOS, Windows or Linux.

## API

- `GET /status` gains `"jiggle": {"enabled": true, "last_ms": 12345}`.
- `POST /jiggle {"enabled": false}` turns it off until the next reboot (saving
  the setting in NVS comes with milestone 4 of `ai-keyboard.md`).
- `scripts/ai-hid.sh jiggle on|off`.
- The MCP server's `status` tool shows the state. No tool to change it:
  the AI has no reason to switch it off.

## Testing

- CI: the firmware still builds.
- On the MacBook: with the screen saver set to 1 minute, it doesn't start
  for 10 minutes; with `jiggle off`, it does. The pointer doesn't move
  visibly while sitting on a spot, and an MCP `click` right after a nudge
  still lands in the right place.

## Milestone (one PR)

Firmware, `/jiggle`, status field, the `ai-hid.sh` command and the README.
