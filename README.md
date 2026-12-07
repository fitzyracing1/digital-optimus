# digital-optimus

A desktop **computer-use agent**: a small “digital Optimus” that uses a computer the way a person does. Each step runs a **see → think → act** loop: capture the screen, send the image and your goal to a vision model, get back the next action (click, type, key combo, scroll, wait, or done), then perform it.

The same idea is written up as prior art in [fitzyracing1/universal-adapter](https://github.com/fitzyracing1/universal-adapter) (*one loop; only the adapter changes*) and embodied on Android in [fitzyracing1/universal-ai](https://github.com/fitzyracing1/universal-ai). **digital-optimus** is the Windows and macOS desktop screen adapter for that loop.

## Safety model (read this first)

| Control | What it does |
| --- | --- |
| **Dry-run (default)** | Captures the screen and asks the model, but **never** sends mouse or keyboard input. Logs and saves annotated screenshots showing where it *would* click. |
| **`--live`** | Real input, only after you type `YES` at the confirmation prompt. |
| **[offswitch](https://github.com/fitzyracing1/offswitch)** | Before **every** step the loop calls `switch.check()`. Kill with `touch .offswitch/KILLED`, `offswitch kill`, or `OFFSWITCH_KILL=1`. |
| **Append-only log** | Every step is written to JSONL: time, goal, model reasoning, proposed action, dry-run vs live, screenshot paths. |

Use a **dedicated test user** or VM. Do not point this at a session with production passwords or mail unless you accept full desktop control risk.

## Quickstart

```bash
git clone https://github.com/fitzyracing1/digital-optimus.git
cd digital-optimus
python -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e ".[desktop,dev]"
```

Dry-run (no input, safe default):

```bash
export XAI_API_KEY=your_key_here   # never commit this; not logged by optimus
optimus run --goal "Open Notepad and type hello"
```

Review `optimus-runs/actions.jsonl` and the `step-*-annotated.png` files under the run directory.

Live mode (after you understand the risk):

```bash
optimus run --goal "..." --live --max-steps 20 --delay 1.5
```

Kill mid-run from another terminal:

```bash
offswitch kill
# or: touch .offswitch/KILLED
```

### Configuration

| Variable | Purpose |
| --- | --- |
| `XAI_API_KEY` | API key for xAI (OpenAI-compatible client). **Required** for real model calls. |
| `OPTIMUS_MODEL` | Model name (default: `grok-2-vision-1212`). |
| `OPTIMUS_API_BASE` | API base URL (default: `https://api.x.ai/v1`). |

CLI flags: `--log`, `--run-dir`, `--model`, `--max-steps`, `--delay`.

### Kill switch dependency

The PyPI package [`offswitch`](https://pypi.org/project/offswitch/) (>= 0.1.0) is a required dependency. It provides `OffSwitch`, `switch.check()`, `@switch.guard`, and `KilledError`. If you cannot install it, mirror the same behaviour: stop when `.offswitch/KILLED` exists or `OFFSWITCH_KILL` is set to a truthy value.

## Architecture

```
┌─────────────┐    screenshot     ┌──────────────┐    JSON action    ┌─────────────┐
│ Screen      │ ────────────────► │ Vision model │ ────────────────► │ Loop        │
│ adapter     │                   │ (Grok / fake)│                   │ dry / live  │
│ mss + input │ ◄──────────────── │              │                   │ + offswitch │
└─────────────┘    act (live only) └──────────────┘                   └──────┬──────┘
                                                                              │
                                                                              ▼
                                                                        actions.jsonl
```

- **`optimus.adapters`**: `DesktopScreenAdapter` (mss, pyautogui) and `FakeScreenAdapter` (tests).
- **`optimus.vision`**: `GrokVisionModel` (default) and `FakeVisionModel` (CI).
- **`optimus.loop`**: `OptimusLoop` — offswitch check, capture, decide, log, optional act.
- **Actions** (normalised coordinates 0–1): `tap`, `type_text`, `key`, `scroll`, `wait`, `done`.

## Development

```bash
pip install -e ".[dev]"
pytest -q
```

CI runs headless tests with fake adapter and fake model — no display and no network.

## Platform setup (Joshua / operators)

### macOS

- **Screen Recording**: System Settings → Privacy & Security → Screen Recording → allow Terminal or your IDE.
- **Accessibility**: Privacy & Security → Accessibility → allow the same app (required for synthetic clicks/typing via pyautogui).

### Windows

- Run the terminal **as a normal user** with permission to use the desktop (RDP/session 0 nuances apply for some capture APIs).
- Some environments need **UI Automation** or administrator policies for automation; test dry-run first.
- pyautogui **failsafe**: slamming the mouse to a screen corner aborts pyautogui (by design).

### Linux

Desktop capture/input is not the v1 target; the package installs and tests on Linux CI using fakes only.

## License

MIT, Copyright (c) 2026 Joshua Almeida. See [LICENSE](LICENSE).

## Related work

- [universal-adapter](https://github.com/fitzyracing1/universal-adapter) — defensive publication of the adapter pattern.
- [universal-ai](https://github.com/fitzyracing1/universal-ai) — Android runtime and game loop embodiment.
- [offswitch](https://github.com/fitzyracing1/offswitch) — human-controlled kill switch used before every step.