# ai-kvm

Let an AI model (Claude, through MCP) operate a separate computer the way a
person at its desk would: it **sees** the screen and **types and clicks**.

- **Hands:** a Seeed XIAO ESP32-S3 plugs into the target as a plain USB
  keyboard plus absolute mouse, and takes commands over Wi-Fi.
- **Eyes:** an HDMI to USB capture card on the controller (a MacBook or a Linux
  host) records the target's screen.
- **Brain:** Claude on the controller, through a local MCP server.

The target needs no software or driver. The design, parts list and milestones
are in [`docs/plans/ai-keyboard.md`](docs/plans/ai-keyboard.md).

## Status

| Milestone | State |
|---|---|
| 1. Firmware: USB keyboard + mouse, HTTP API, token auth | done, tested on an M1 MacBook Pro |
| 2. MCP server: keyboard and mouse tools | done, tested |
| 3. Screen capture (`screenshot()`) | done, tested (MS2130 card on Ubuntu) |
| Local-only agent (Holo3.1 on aimax), [plan](docs/plans/local-agent.md) | code done, hardware test next |
| 4. On-device Wi-Fi setup, BOOT kill switch | not started |
| 5. Release images | not started |

The target must use the **US keyboard layout**, and the board only joins
**2.4 GHz** Wi-Fi.

## Firmware (`usb_ai_hid`)
### Build and flash

```sh
make setup                               # once: ESP32 core + ArduinoJson
scripts/make-secrets.sh                  # Wi-Fi SSID/password + a random API token
scripts/make-cert.sh [IP]                # HTTPS certificate (add the board's IP if you use it)
make                                     # dist/ai-kvm-xiao-esp32s3-<version>-full.bin
make flash PORT=/dev/cu.usbmodem1101     # hold BOOT while plugging in
```

`scripts/make-secrets.sh` writes `usb_ai_hid/secrets.h` (gitignored) and prints
the token. Run it in your own terminal, because it prompts for the Wi-Fi
password. The credentials are compiled into that build, so keep the image
private. (A later milestone replaces this with on-device setup.)

`scripts/make-cert.sh` writes `usb_ai_hid/tls_cert.h` (gitignored): an HTTPS
certificate for `ai-kvm.local`, signed by a CA of your own that it creates on
first use in `~/.config/ai-kvm/ca/`. Trust that CA once on each computer that
opens the web page, and browsers accept the page without a warning:

```sh
sudo security add-trusted-cert -d -r trustRoot \
  -k /Library/Keychains/System.keychain ~/.config/ai-kvm/ca/ca.pem   # macOS
```

Firefox keeps its own list (Settings > Privacy & Security > Certificates >
Import). The board serves everything over HTTPS on port 443; port 80 only
redirects to it. If `tls_cert.h` is the placeholder (as in CI), it serves plain
HTTP on port 80 instead.

Plug the board into the target. The orange LED stays on until it joins Wi-Fi.
It is then reachable as `https://ai-kvm.local`.

To the target the board is a plain keyboard: VID:PID `1c4f:0002`,
manufacturer "USB", product "USB Keyboard", no serial number, and no other
strings. The Pi gadget uses the same identity.

### Finding the board on a network

It announces itself over mDNS as `ai-kvm.local`, so on the same network
`https://ai-kvm.local/` just works. To see its IP address:

```sh
dns-sd -G v4 ai-kvm.local          # macOS: prints the address (Ctrl-C to stop)
dns-sd -B _https._tcp              # macOS: lists it as "ai-kvm"
avahi-resolve -n ai-kvm.local      # Linux
ping ai-kvm.local                  # anywhere with mDNS
```

Your router's list of connected devices shows it as `ai-kvm` (or
`esp32s3-...`), and the web page's status line and `/status` include its `ip`.
The Wi-Fi network is compiled in (`scripts/make-secrets.sh`), so on a new
network run that again, rebuild and flash. The certificate names
`ai-kvm.local`; if you also want `https://<ip>/` without a warning, pass the IP
to `scripts/make-cert.sh`.

### Web page

Open `https://ai-kvm.local/` (or the Pi's address) in a browser for a page that
types on the target:

- **Type text:** paste text and send it, with a per-key delay and a Stop
  button. Smart quotes, dashes and other look-alikes can be turned into ASCII
  first, since only US-layout characters can be typed.
- **Live keys:** click the capture box and every key you press goes to the
  target, with Ctrl, Option, Shift and Cmd.
- **Mouse jiggle:** keeps the target awake. On by default: when nothing was
  sent for 60 s, the pointer moves one step and straight back. Turn it off or
  change the interval here; the setting survives reboots.
- **Target keyboard layout:** tick "US International (dead keys)" when the
  target uses that layout and can't be switched to plain US. There `" ' ` ~ ^`
  wait for the next key to form an accent, so a quote before Enter vanishes and
  the shell shows `>`. With the box ticked, the page types a space after each of
  them, which makes the layout print the character itself. The choice is kept
  in that browser; the API, CLI and MCP tools don't apply it.
- **Shortcuts:** buttons for macOS and Windows shortcuts the browser would
  otherwise keep (Cmd+Tab, Cmd+Q, Ctrl+Alt+Del), and a box for any combination.

The page asks for the API token once and keeps it in that browser. It lives in
`web/index.html`; after editing it, run `make web` to regenerate the copy the
firmware embeds (`usb_ai_hid/web_page.h`). The Pi serves the file installed by
`pi/install.sh`.

### API

Every request needs `Authorization: Bearer <token>`. `scripts/ai-hid.sh` adds
it from `secrets.h`:

```sh
scripts/ai-hid.sh status
scripts/ai-hid.sh keys  '{"keys":["ctrl","alt","t"]}'
scripts/ai-hid.sh type  '{"text":"echo hello from the ESP32\n"}'
scripts/ai-hid.sh mouse/click '{"x":0.5,"y":0.5}'
scripts/ai-hid.sh release
```

| Endpoint | Body | Effect |
|---|---|---|
| `GET /status` | none | version, USB mounted, IP, Wi-Fi signal |
| `POST /type` | `{"text":"...","delay_ms":10}` | types US-ASCII text (`\n` = Enter), up to 2000 chars |
| `POST /keys` | `{"keys":["cmd","space"]}` | presses a combo, then releases it |
| `POST /mouse/move` | `{"x":0.5,"y":0.5}` | absolute pointer position, 0–1 of the screen |
| `POST /mouse/click` | `{"x":0.5,"y":0.5,"button":"left","count":1}` | optional move, then click (`count` 2 = double) |
| `POST /mouse/drag` | `{"from":[x,y],"to":[x,y],"duration_ms":300}` | press, move, release |
| `POST /mouse/scroll` | `{"dy":3,"dx":0}` | notches; `dy` > 0 scrolls down |
| `POST /sequence` | `{"steps":[{"keys":[...]},{"sleep_ms":800},{"text":"..."}]}` | runs steps in order; `"hold":["cmd"]` on a step keeps keys down around it |
| `POST /release` | none | releases every key and button |
| `GET /jiggle` | none | `{"enabled":true,"interval_s":60}` |
| `POST /jiggle` | `{"enabled":false}` and/or `{"interval_s":30}` | mouse jiggle on/off and interval (10-3600 s); kept across reboots |

Key names: `ctrl`, `shift`, `alt`/`option`, `cmd`/`win`/`gui` (with `r` prefix
for the right-hand ones), `enter`, `tab`, `esc`, `backspace`, `delete`,
`space`, arrows, `home`, `end`, `pageup`, `pagedown`, `f1`–`f24`, or a single
character. A request with an unknown key or non-ASCII text is rejected, and
nothing is typed.

Opening a terminal on the target:

| Target | Sequence |
|---|---|
| macOS | `{"steps":[{"keys":["cmd","space"]},{"sleep_ms":600},{"text":"Terminal\n"},{"sleep_ms":1500}]}` |
| Ubuntu (GNOME) | `{"steps":[{"keys":["ctrl","alt","t"]},{"sleep_ms":1500}]}` |
| Windows | `{"steps":[{"keys":["win","r"]},{"sleep_ms":600},{"text":"cmd\n"},{"sleep_ms":1500}]}` |

**Security:** anyone on your network with the token can type and click on the
target. Plug it only into machines you own or may control, and keep it on a
trusted network (the API is plain HTTP).

## MCP server (`mcp/ai_hid_mcp.py`)

Runs on the machine the capture card is plugged into (the **controller**). It
keeps the card open, which the MS2130 card needs: the target only sees a
display while something reads the card.

Tools: `screenshot`, `type_text`, `press_keys`, `move_mouse`, `click`, `drag`,
`scroll`, `run_sequence`, `release_all`, `status`. Mouse tools take pixel
coordinates in the latest screenshot. Black bars from the capture scaler (a
16:10 Mac mirrored into 16:9) are cut off first, so screenshot pixels map
straight onto the target's screen. Action tools take `screenshot_after_ms` to
return a fresh screenshot after the action.

Configuration comes from the environment:

| Variable | Default | |
|---|---|---|
| `AI_HID_URL` | `https://ai-kvm.local` | use the IP if the controller has no mDNS (and put it in the certificate) |
| `AI_HID_CA` | `~/.config/ai-kvm/ca/ca.pem` if it exists | CA the device's HTTPS certificate is checked against |
| `AI_HID_TOKEN` | none | the token from `secrets.h` |
| `AI_HID_CAPTURE` | `auto` | index or `/dev/videoN`; `--list-devices` shows them |
| `AI_HID_SHOT_WIDTH` | `1280` | screenshots are scaled to this width |
| `AI_HID_CROP` | `auto` | `none`, or `x,y,w,h` in capture pixels |
| `AI_HID_COORDS` | `pixels` | `1000`: mouse tools take 0–1000 of the screenshot, as Qwen-VL and Holo models answer |

Check the setup without an AI: `uv run --script mcp/ai_hid_mcp.py --snapshot shot.jpg`.

**Claude Code on another machine** can start the server over SSH. Keep the
settings in a file on the controller, readable only by you:

```sh
# on the controller (here: aimax)
git clone https://github.com/cdalar/ai-kvm ~/ai-kvm
umask 077; mkdir -p ~/.config/ai-kvm
printf 'AI_HID_URL=https://192.168.1.114\nAI_HID_TOKEN=<token>\n' > ~/.config/ai-kvm/env
# and copy ~/.config/ai-kvm/ca/ca.pem from where you ran make-cert.sh

# where Claude Code runs
claude mcp add ai-kvm -- ssh aimax \
  'set -a; . ~/.config/ai-kvm/env; cd ~/ai-kvm && exec ~/.local/bin/uv run --quiet --script mcp/ai_hid_mcp.py'
```

**Security:** these tools give the AI full control of the target, and every
screenshot is sent to the model provider. Use it only on machines you own, and
watch what it does.

## Local-only agent (`agent/local_agent.py`)

Operates the target with a **local vision model only**: no Claude, no cloud,
and screenshots never leave the controller. It uses Holo3.1-35B-A3B, a
computer-use model served by `llama-server` on aimax at
`http://127.0.0.1:8082/v1`.

```sh
# on aimax
cd ~/ai-kvm
agent/local_agent.py "open TextEdit and type: hello from a local model"
```

Each step takes a screenshot, asks the model for one action, and shows it with
a marked-up preview image. Nothing happens until you press **Enter**; `n`
skips the action and `q` stops. **Ctrl+C** stops and releases every key and
button. There is no unattended mode yet.

- It reads the same `~/.config/ai-kvm/env` as the MCP server. `AI_KVM_LLM_URL`
  and `AI_KVM_LLM_MODEL` pick the model; a URL outside this machine or the LAN
  is refused.
- Options: `--os macos|windows|linux` (shortcut hints), `--max-steps 25`,
  `--think` (slower, reasons first).
- Every run is logged to `~/.local/state/ai-kvm/runs/<time>/`: each
  screenshot, the model's reply and the result.
- The capture card can only be open in one program: close Claude sessions
  using the `ai-kvm` MCP server first. The agent checks and tells you.

## Raspberry Pi 4 instead (`pi/`)

A Raspberry Pi 4 can do both jobs: its USB-C port becomes the keyboard and
mouse, the capture card plugs into it, and the MCP server runs on it. Claude
Code reaches it over SSH. `pi/ai_hid_pi.py` serves the same HTTP API as the
firmware, so the MCP server and the agent need no changes. Setup and wiring
(the Pi needs a USB-C power/data splitter) are in [`pi/`](pi/README.md).

## Case (`case/`)

A 3D-printable snap-fit case for the XIAO, with press-through BOOT (B) and
RESET (R) buttons. STLs and print notes are in [`case/`](case/README.md).

## CI

`ci.yml` compiles the firmware on every PR and push to `main`, against the
placeholder `secrets.example.h`, and runs the MCP server, agent and Pi tests (`make test`). Dependabot keeps the GitHub Actions current;
the toolchain pins in `build.env` are bumped by hand.

## License

MIT, see [LICENSE](LICENSE).
