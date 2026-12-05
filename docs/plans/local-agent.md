# Plan: a local-only agent that controls the target

Status: **proposal.** Review this before any code is written.

## Goal

Operate the target computer with **only the local LLM on aimax**. No Claude,
no cloud API: screenshots never leave aimax, and nothing is sent outside the
LAN.

You give a task in plain words ("open TextEdit and write a shopping list");
the agent looks at the screen, decides one action, does it with the XIAO,
looks again, and repeats until the task is done or it gives up.

## What aimax already has (checked 2026-12-05)

| Server | Model | Vision | Use here |
|---|---|---|---|
| `127.0.0.1:8082` | **Holo3.1-35B-A3B** (Q4, H Company, Apache 2.0) | yes | **the agent's brain** |
| `0.0.0.0:8080` | Gemma 4 26B-A4B | no | not used |
| `0.0.0.0:8081` | Qwen2.5 3B | no | not used |

- Holo3.1 is a vision model trained for computer use. It is served by
  `llama-server` (Vulkan) on the Radeon 8060S.
- **Native function calling works:** given a `click` tool, it answered with
  `click({"x":500,"y":500})`.
- **Locating an element takes ~2.5 s** on a 1280×800 screenshot
  (`~/models/holo-ground.py`). Coordinates come back as 0–1000 of the image.
- **It guesses when the element isn't there:** asked for "the Spotify icon in
  the Dock" when Spotify wasn't in the Dock, it pointed at another icon. The
  agent must look at the screen after each action rather than trust one guess.

## Design

```
  task ──▶ local_agent.py (aimax) ──screenshot──▶ Holo3.1 (127.0.0.1:8082)
                │   ▲                               │ one tool call
                │   └────────── capture card ◀──── HDMI ◀── target
                └── HTTP ──▶ XIAO ESP32-S3 ── USB keyboard/mouse ──▶ target
```

### `agent/local_agent.py`

A single `uv run` script on aimax, beside the MCP server. It reuses the MCP
server's `Capture`, `Screen` and `Device` classes (capture card kept open,
black bars cut off, chunked typing, error messages), so both paths behave the
same.

- **Usage:** `agent/local_agent.py "open TextEdit and type hello"`.
- **Config:** the same `~/.config/ai-kvm/env` as the MCP server, plus
  `AI_KVM_LLM_URL` (default `http://127.0.0.1:8082/v1`) and `AI_KVM_LLM_MODEL`
  (default `holo3.1-35b-a3b`). The script refuses an LLM URL that is not on
  this machine or the LAN, so the "local only" promise holds.
- **Loop**, at most `--max-steps` (default 25):
  1. Take a screenshot (1280×800 for a Mac target).
  2. Send the system prompt, the task, a short text history of earlier
     actions and their results, and **only the latest screenshot**. Older
     screenshots are dropped to stay inside the 64k context.
  3. Holo answers with **one tool call**. Anything else gets one retry with a
     reminder, then the run stops.
  4. Validate the arguments, run the action on the XIAO, and wait for the
     screen to settle (default 800 ms).
- **Tools given to the model** (coordinates 0–1000 of the screenshot, Holo's
  native range):
  - `click(x, y, element, button="left", count=1)`: `element` is the model's
    own description of what it clicks, so the log shows its intent.
  - `type_text(text)`, `press_keys(keys)`, `scroll(dy)`, `drag(x1, y1, x2, y2)`.
  - `wait(seconds)`: for apps that are still opening.
  - `done(summary)` and `give_up(reason)` end the run.
- **Thinking off** by default (`enable_thinking: false`) for speed. `--think`
  turns it on for harder tasks.

### Safety

The agent has the same power as a person at the keyboard. The design limits
the damage:

- **Confirm mode is the default.** Each proposed action is printed with a
  marked-up screenshot path (`click "Install Now" at 712,241`), and nothing
  happens until you press Enter. `n` skips it, `q` stops. `--auto` runs
  without asking; use it only once a task has worked under confirmation.
- **Stop at any time:** Ctrl+C stops the loop and calls `release_all`. The
  BOOT kill switch from milestone 4 of the main plan also works.
- **Step limit**, and the run stops after 3 failed actions in a row.
- **Audit log:** every run writes `~/.local/state/ai-kvm/runs/<time>/`, with
  each screenshot, the model's tool call and the result.
- The capture card can be open in only one program. If the MCP server is
  running (Claude is connected), the agent says so and exits instead of
  fighting over the card.

## Testing

- **Unit tests** (`make test`, in CI): a fake LLM that returns scripted tool
  calls, plus the existing fake device and fake capture card. They cover:
  - the 0–1000 to screenshot-pixel conversion
  - one-retry handling of answers without a tool call
  - the step limit, `done` / `give_up`, and three-failures stop
  - confirm mode (`y` / `n` / `q`) and Ctrl+C calling `release_all`
  - that the history keeps only the latest screenshot
  - rejecting a non-local LLM URL
- **On the hardware** (M1 MacBook Pro target), in confirm mode first:
  1. "Open TextEdit, create a new document and type: hello from a local model"
  2. "Open Safari and go to example.com"
  3. "Open System Settings and tell me the macOS version" (a read-only task
     that ends with `done(summary)`)

  For each: success or not, number of steps, and time per step.

## Milestones (one PR each)

1. `agent/local_agent.py` with confirm mode, the audit log and unit tests.
2. The hardware tests above, with results recorded here, then prompt fixes
   based on what failed.

## Non-goals

- Claude or any cloud model in the loop. The MCP server stays for when you
  want Claude.
- Other local models. Gemma and Qwen on aimax cannot see images. Swapping
  Holo for another vision model only needs a different `AI_KVM_LLM_MODEL`.
- A web UI. It's a terminal tool for now.

## Open questions

- Should `--auto` be allowed at all in the first version, or only after the
  hardware tests pass?
- Holo's own agent prompt format (H Company's quickstart) may work better than
  plain function calling. If milestone 2 shows many wrong clicks, try it.
