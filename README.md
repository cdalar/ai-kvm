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
| 1. Firmware: USB keyboard + mouse, HTTP API, token auth | code done, **not yet tested on hardware** |
| 2. MCP server: keyboard and mouse tools | not started |
| 3. Screen capture (`screenshot()`) | not started; waiting for the capture card |
| 4. On-device Wi-Fi setup, BOOT kill switch | not started |
| 5. Release images | not started |

The target must use the **US keyboard layout**, and the board only joins
**2.4 GHz** Wi-Fi.

## Firmware (`usb_ai_hid`)
### Build and flash

```sh
make setup                               # once: ESP32 core + ArduinoJson
scripts/make-secrets.sh                  # Wi-Fi SSID/password + a random API token
make                                     # dist/ai-kvm-xiao-esp32s3-<version>-full.bin
make flash PORT=/dev/cu.usbmodem1101     # hold BOOT while plugging in
```

`scripts/make-secrets.sh` writes `usb_ai_hid/secrets.h` (gitignored) and prints
the token. Run it in your own terminal, because it prompts for the Wi-Fi
password. The credentials are compiled into that build, so keep the image
private. (A later milestone replaces this with on-device setup.)

Plug the board into the target. The orange LED stays on until it joins Wi-Fi.
It is then reachable as `http://ai-hid.local`.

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

## CI

`ci.yml` compiles the firmware on every PR and push to `main`, against the
placeholder `secrets.example.h`. Dependabot keeps the GitHub Actions current;
the toolchain pins in `build.env` are bumped by hand.

## License

MIT, see [LICENSE](LICENSE).
