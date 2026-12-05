# LEXI — offline voice-to-action controller for Clash Royale

**Clash of Commits · PS-AI-01 (Voice-to-Action Game Controller)**

Say *"valk middle then fireball right bridge"* and LEXI plays both cards, in order, on your
Android phone. Speech recognition, parsing, game-state vision and input all run **locally on
the laptop** — no cloud API, no account, no custom APK. The player chooses every move; LEXI only
turns spoken intent into validated taps.

```text
mic ─► Vosk (grammar-locked, offline) ─► strict parser ─► ordered queue ─► validator ─► ADB taps ─► phone
                                                                              ▲
phone ─► scrcpy / USB capture ─► OpenCV hand + elixir + screen detection ─────┘
```

## How it meets the problem statement

| PS-AI-01 requirement | What LEXI does | Where |
| --- | --- | --- |
| Voice → in-game action | Card + zone phrases become deploys; 35+ menu phrases ("start battle", "deck two", "open chest") become UI taps | `voice/parser.py`, `controller/` |
| Works offline | Vosk small-en model, loaded once from `models/`; runtime never downloads anything | `voice/recognizer.py` |
| Low latency | Partial results commit as soon as a command cannot extend; word-end timestamps; measured 161–173 ms speech-end → dispatch on replayed audio | `voice/voice_service.py`, `docs/verification.md` |
| Only real commands execute | Recognizer vocabulary is restricted to a game grammar (unknown sound → `[unk]`); parser accepts only `CARD LOCATION`, `UI`, `UI NUMBER` clauses; noise produces nothing | `data/command_grammar.json` |
| Chained commands | `then / and / next / also / after` split clauses; order is preserved through one FIFO | `voice/parser.py` |
| Safe input | Every play is checked against the observed hand, elixir, screen and command age before a tap; *pause / cancel / stop* has priority and clears the queue; no purchase actions exist | `controller/validator.py` |
| Feedback | Live transcript, queued → confirmed / rejected status with the reason, latency and pause state over WebSocket | `frontend/public/` |

## Quick start (no phone needed)

Python 3.10–3.12.

```bash
python -m venv .venv
# Windows: .venv\Scripts\Activate.ps1   Linux/macOS: source .venv/bin/activate
python -m pip install -r requirements-dev.txt
python main.py                 # end-to-end mock demo in the terminal
python main.py --dashboard     # http://127.0.0.1:8000/play/  practice arena
```

In the practice arena press **Battle**, then type or say `valk middle then fireball right bridge`.

Voice (one-time model download, ~40 MB, kept out of git):

```bash
python scripts/download_models.py
python -m voice.voice_service --check-vocab      # every grammar word exists in the model
python scripts/replay_voice.py tests/fixtures/voice/fireball.wav --benchmark
```

Real phone: see [docs/setup.md](docs/setup.md) (USB debugging, scrcpy, `scripts/calibrate_screen.py`,
then **Enable phone input** in the dashboard).

## Commands

| Kind | Examples |
| --- | --- |
| Deploy | `hog left bridge`, `valk middle`, `fire ball right tower`, `log left bridge then skeletons behind king` |
| Menus | `start battle`, `deck two`, `shop`, `open chest three`, `play again`, `emote one` |
| Control | `pause`, `cancel`, `stop`, `resume` |

Full list: [docs/supported_commands.md](docs/supported_commands.md).

## Engineering notes

**Efficiency.** One process, one Uvicorn worker, dedicated voice / vision / controller threads;
blocking work never runs on the event loop. Audio is 16 kHz mono in 50 ms blocks with a bounded
buffer that sheds old audio. The grammar-restricted decoder keeps CPU low. The ADB adapter keeps
one persistent `adb shell` and caches the phone-geometry check for 2 s, so a deploy is two taps
with no extra subprocesses. WebSockets push only changed snapshots.

**Security.** The server binds to `127.0.0.1` only and rejects foreign `Host` headers
(DNS-rebinding), cross-origin POSTs and cross-origin WebSockets. Responses carry a strict
Content-Security-Policy (`script-src 'self'`, `frame-ancestors 'none'`), `nosniff`, `DENY`
framing and `no-referrer`. Real input needs an explicit header switch plus a calibration file;
text input is length-bounded; subprocesses use fixed argv lists (no shell); the model
downloader is HTTPS-only and refuses path-traversal archives. See [SECURITY.md](SECURITY.md).

**Accessibility.** Every control is a real `<button>` with an accessible name; keyboard focus is
visible; a skip link jumps to the game; dialogs trap focus and return it on close; unavailable
actions are `disabled` + `aria-disabled` with a reason; status changes use live regions;
`prefers-reduced-motion` is honoured. Voice itself is the accessibility feature: the game can be
played hands-free.

**Testing.** `python -m pytest -q` runs 120+ tests: parser grammar and edge cases, partial/final
revision de-duplication, real Vosk decoding of recorded WAVs (skipped without the model),
controller validation, fake-ADB transport, vision on saved frames, API + WebSocket, security
boundaries, and every on-screen phrase through the real parser. CI runs ruff (including
bandit-style `S` rules) and the suite on Ubuntu and Windows.

## Layout

```text
voice/        microphone, Vosk recognizer, strict parser, voice service, optional speaker check
vision/       screen capture, card / elixir / screen detectors
controller/   queue, validator, mock + ADB executors, UI executor
core/         schemas, game-state store, event journal
data/         deck, card + location aliases, grammar, UI actions (JSON, no code)
frontend/     dashboard and practice arena (vanilla JS, no build step)
scripts/      model download, calibration, recording, replay benchmark, speaker enrolment
docs/         setup, architecture, commands, verification report, project page
tests/        pytest suite and small synthetic fixtures
```

## Limits

Physical microphone-to-phone latency and accuracy with real game audio still need a hardware
session. Automated input may break the game's terms of service; use the mock mode or a test
account.

## License

MIT — see [LICENSE](LICENSE).
