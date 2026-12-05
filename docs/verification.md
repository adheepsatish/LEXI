# Build and verification report

## Deliverables

| Area | Files created |
| --- | --- |
| Entry points | main.py, api_server.py, config.py, requirements.txt, pytest.ini, .gitignore |
| Core | core/schemas.py, game_state.py, events.py, metrics.py |
| Voice | voice/microphone.py, recognizer.py, parser.py, voice_service.py, speaker.py |
| Vision | vision/screen_capture.py, card_detector.py, elixir_detector.py, match_detector.py, vision_service.py |
| Controller | controller/command_queue.py, validator.py, coordinate_mapper.py, decision_engine.py, controller_service.py, action_executor.py, adb_executor.py, ui_executor.py |
| Dictionaries | data/deck.json, cards.json, card_aliases.json, location_aliases.json, arena_map.json, command_grammar.json, ui_actions.json, ui_buttons.json |
| Browser | frontend/public/index-mock.html, controller-demo.js, play/index.html, play/play.css, play/play.js, play/client.js, play/console.css, play/intro.css, play/royal-keep.webp |
| Calibration and models | scripts/download_models.py, calibrate_screen.py, record_voice_sample.py, replay_voice.py, enroll_speaker.py |
| Fixtures and artwork | 16 original normal/dimmed PNG card templates in assets/card_templates; synthetic lobby, match, results, three anchors and a profile in tests/fixtures/vision; three WAV/JSON pairs in tests/fixtures/voice |
| Tests | tests/test_core.py, test_voice_parser.py, test_voice_service.py, test_voice_replay.py, test_vision.py, test_controller.py, test_adb.py, test_api.py, test_frontend.py, test_frontend_browser.py |
| Documentation and CI | docs/setup.md, architecture.md, supported_commands.md, index.html, verification.md, .github/workflows/tests.yml |

Python package directories also contain __init__.py. The supplied HTML and CSS were incorporated into the local application and their root reference copies were deleted. The setup uses local model weights in the ignored models/ directory.

## Commands exercised

On this Windows machine, the default pytest run reported **116 passed, 1 skipped**. The only skip was `tests/test_frontend_browser.py::test_mobile_arena_controller_and_overlay` because LEXI_BROWSER was unset. With LEXI_BROWSER set to the installed Chrome executable, **117 passed, zero skipped**. The Vosk model was present in both runs. Chrome exercised /play at 375 px, including disabled tabs, grouped rejections, elixir regeneration and queued-to-terminal feedback. The Android tests used synthetic frames and fake taps.

After the submission hardening (security tests, lint fixes), a Linux run on Python 3.10 with the Vosk model reported **126 passed, 1 skipped** (the Chrome test, LEXI_BROWSER unset), `ruff check .` reported no findings, and `--check-vocab` verified all 124 grammar tokens.

Commands below use the project Python interpreter. The development environment used Windows, Python 3.14, and a virtual environment created with `python -m venv --system-site-packages .venv` to reuse installed offline-runtime libraries.

| Command | Check |
| --- | --- |
| `python -m pip install -r requirements.txt` | Resolved MSS and the OpenTelemetry cap in the virtual environment |
| `python -m pytest -q tests/test_core.py` | Copied state, timestamps, bounded FIFO, deduplication, batch admission and pause |
| `python -m pytest -q tests/test_voice_parser.py tests/test_voice_service.py tests/test_voice_replay.py` | Parser, synthetic voiceprints, noise-only finals and real Vosk decoding |
| `python -m voice.voice_service --check-vocab` | All 124 vocabulary tokens passed the native Vosk warning check |
| `python -m voice.voice_service --list-devices` | Enumerated audio devices |
| `python scripts/replay_voice.py tests/fixtures/voice/fireball.wav --benchmark` | Paced WAV through Vosk, parser, queue and controller to simulated input |
| `python scripts/replay_voice.py tests/fixtures/voice/fireball_left.wav --benchmark` | Measured the short location grace against an independent final word alignment and counted commands through the final result |
| `python -m pytest -q tests/test_vision.py` | 37 saved-frame, calibration, template, colour, capture and worker checks |
| `python scripts/calibrate_screen.py --help` | Verified calibration CLI entry |
| `python -m pytest -q tests/test_controller.py tests/test_adb.py` | Validation, two sequential deploys, cancellation between taps, geometry changes and persistent shell with fake ADB |
| `python main.py` | Selected deck two, entered a mock battle and confirmed both ordered deployments |
| `python -m pytest -q` | Includes API, WebSocket reconnect, routes, parser coverage and asset checks |
| `$env:LEXI_BROWSER = 'C:\Program Files\Google\Chrome\Application\chrome.exe'` followed by `python -m pytest -q --disable-warnings --tb=short` | Enabled the Chrome interaction test alongside the backend suite |
| `node --check` on the three browser scripts | Checked local JavaScript syntax |
| `python main.py --dashboard` | Served the mock controller and arena on loopback |

## Performance observations

| Measurement | Observed | Scope |
| --- | --- | --- |
| State publication interval | Median 78.05 ms, p95 79.86 ms, maximum 90.34 ms | 40 simulated intervals on Windows, 75 ms schedule, real detectors processing a saved synthetic frame |
| “Fireball right bridge” | 173.2 ms before final aligned speech end | One paced synthetic utterance, partial command, mock dispatch |
| “Fireball left” | 161.2 ms after final aligned speech end | One paced synthetic utterance, ambiguous location, one mock command |

The two audio measurements use an independent final Vosk alignment of the same WAV. They exclude physical microphone, USB and touch delivery. A partial can resolve before the aligned last word ends. The ambiguous-location replay met the 400 ms target on this machine. The short location grace uses a separate Vosk word alignment of recent captured audio. The earlier right-bridge measurement used the ordinary partial path.

## Hardware and repository status

ADB and scrcpy were installed on Windows. Both the CLI and the running console returned an empty device list. Live phone data requires an authorized device; preview can be checked before capturing the private calibration references.

Android USB dispatch, actual game frame accuracy, live mirror refresh intervals, human speech accuracy, enrolled-speaker performance and physical end-to-end latency require a hardware session. No Android input was sent during verification. The CI workflow runs ruff and the suite on Ubuntu and Windows with Python 3.10 and 3.12.

Local feature branches carry the team modules into main. A hosted pull request needs a configured remote repository. The checkout began without Git metadata or a remote.
