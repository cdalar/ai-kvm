# Raspberry Pi 4 setup

A Raspberry Pi 4 can replace both the XIAO ESP32-S3 and the controller's
capture card:

- **Hands:** the Pi's USB-C port acts as a USB keyboard plus absolute mouse
  for the target, with a small relative mouse used only for the mouse jiggle. `ai_hid_pi.py` serves the same HTTP API as the XIAO
  firmware, so nothing else needs to change.
- **Eyes:** the HDMI capture card plugs into the Pi.
- **Brain:** the MCP server runs on the Pi too. Claude Code on any machine
  starts it over SSH, through Wi-Fi or Ethernet.

```
target ──USB──────► splitter ──► Pi 4 USB-C (keyboard + mouse)
       ──HDMI─────► capture card ──► Pi 4 blue USB 3 port
power supply ──────► splitter (powers the Pi)
Pi 4 ──Wi-Fi / Ethernet──► Claude Code (ssh)
```

## What you need

- Raspberry Pi 4 Model B, a microSD card (16 GB or more), and the official
  5 V 3 A USB-C power supply.
- An HDMI-to-USB capture card that shows up as a USB camera (UVC), such as
  the MS2130 card the MCP server is tested with, or Waveshare's HDMI to USB
  card. Plug it into a blue USB 3 port. On the Pi, `ls /dev/video*` and
  `ai_hid_mcp.py --list-devices` show whether it was found.
- **A USB-C power/data splitter** (a "USB-C Y splitter", often sold
  for PiKVM builds). The Pi's USB-C port is both its power input
  and its only USB device port. A target's USB port can't power a Pi 4, so
  the splitter takes the data lines from the target and the power from the
  power supply. Pick one that does not pass the target's 5 V through to the
  Pi, or the Pi and the target feed power into each other.

### Without a splitter: power from the target

To try it before buying a splitter, connect the target to the Pi's USB-C port
with a plain USB-C to USB-C cable and no power supply. The Pi then runs on
the target's power. This works only from a port that supplies 1.5 A or more,
such as the USB-C/Thunderbolt ports on a Mac. A USB-A port (0.5 or 0.9 A)
is not enough.

- The Pi turns off whenever the target sleeps, reboots or shuts down, and
  takes about 30 seconds to come back.
- Check that the power is enough: `vcgencmd get_throttled` should print
  `throttled=0x0`. Anything else means undervoltage. Use a splitter then.
- Never connect the Pi's own power supply at the same time.

### One cable at the target

If the target has a USB-C port with video output (most Macs and recent
laptops), put a small USB-C hub with HDMI on the target. Then the hub's HDMI
goes to the capture card, the hub's USB-A port goes to the splitter's data
leg, and only the hub's cable plugs into the target. On a laptop, set the
displays to mirror, or the capture card sees an empty second desktop.

## Install

1. With Raspberry Pi Imager, write **Raspberry Pi OS Lite (64-bit)**. In
   its settings, set a hostname (for example `ai-kvm-pi`; not `ai-kvm`,
   which the S3 uses), your user, Wi-Fi and SSH.
2. Boot the Pi on its normal power supply, without the splitter yet, and log
   in over SSH:

   ```sh
   sudo apt update && sudo apt install -y git
   git clone https://github.com/cdalar/ai-kvm ~/ai-kvm
   sudo ~/ai-kvm/pi/install.sh
   curl -LsSf https://astral.sh/uv/install.sh | sh   # runs the MCP server
   sudo poweroff
   ```

   `install.sh` puts the USB-C port in device mode, installs two services
   (`ai-hid-gadget` makes the port a keyboard + mouse, `ai-hid` serves the
   API and the web page), creates an API token in `/etc/ai-hid/token`, and
   writes `~/.config/ai-kvm/env` for the MCP server.

   `ai-hid` serves HTTPS on port 443. Port 80 serves the API only to the Pi
   itself (the MCP server uses `http://127.0.0.1`) and redirects everyone else
   to HTTPS. `install.sh` makes a self-signed certificate, which browsers warn
   about. For one they trust, make it with your own CA on your computer and
   copy it over:

   ```sh
   scripts/make-cert.sh --out /tmp/pi-cert ai-kvm-pi.local 192.168.1.152
   scp /tmp/pi-cert/*.pem ai-kvm-pi.local:/tmp/
   ssh -t ai-kvm-pi.local 'sudo install -m 0600 /tmp/cert.pem /tmp/key.pem /etc/ai-hid/tls/ && rm /tmp/*.pem && sudo systemctl restart ai-hid'
   ```

   (Trusting the CA once on your computer is described in the top-level
   README, under the firmware.)
3. Wire it up as in the diagram, with the splitter, and power the Pi on.

## Check it

On the Pi:

```sh
. ~/.config/ai-kvm/env
curl -s -H "Authorization: Bearer $AI_HID_TOKEN" http://127.0.0.1/status
# {"ok": true, "version": "0.1.0-pi", "usb_mounted": true, ...}
cd ~/ai-kvm && ~/.local/bin/uv run --script mcp/ai_hid_mcp.py --snapshot shot.jpg
```

`usb_mounted` is `true` once the target sees the keyboard and mouse. If it
stays `false`, check the splitter's data leg, then `systemctl status
ai-hid-gadget ai-hid` and `journalctl -u ai-hid`.

## Connect Claude Code

Where Claude Code runs:

```sh
claude mcp add ai-kvm -- ssh ai-kvm-pi.local \
  'set -a; . ~/.config/ai-kvm/env; cd ~/ai-kvm && exec ~/.local/bin/uv run --quiet --script mcp/ai_hid_mcp.py'
```

The first start downloads the MCP server's Python packages on the Pi, which
takes a minute.

## Differences from the XIAO

- The API is the same, except that `/status` reports `rssi` as `null` on
  Ethernet, and a request returns HTTP 503 if the target isn't reading the
  keyboard and mouse (unplugged or asleep), instead of hanging.
- The API listens on port 80 of every interface, and anyone on your network
  with the token can type on the target. The MCP server reaches it on
  `127.0.0.1`. To keep it local to the Pi, set `AI_HID_BIND=127.0.0.1:80` in
  the service (`sudo systemctl edit ai-hid`).
- Updating: `git pull`, then run `sudo pi/install.sh` again. It keeps the
  token and the env file.
