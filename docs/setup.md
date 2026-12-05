# Set up LEXI

Run commands from the repository root with Python 3.10, 3.11 or 3.12 (Vosk wheels). On Windows:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt
python main.py
python main.py --dashboard
```

On Linux use `python3 -m venv .venv` and `source .venv/bin/activate`. PortAudio is required for a real microphone. Install the distribution's PortAudio runtime and Tk for interactive calibration. The mock workflow and ordinary tests run without a microphone, ADB or a display.

Open the [live battle workspace](http://127.0.0.1:8000/) or [compact overlay](http://127.0.0.1:8000/?overlay=1). In simulated mode, [/play](http://127.0.0.1:8000/play/) opens the practice battle and its game controls. With phone input enabled, that route opens the live workspace. The glitter intro plays once per browser tab.

To see your Android screen before calibration, enable USB debugging, connect a data cable, authorize the laptop on the phone and click **Find USB device**. If several devices appear, select one. This preview uses on-demand ADB screenshots. Detected game state and microphone actions become available after enabling calibrated phone input.

## Local voice

```
python scripts/download_models.py
python -m voice.voice_service --check-vocab
python -m voice.voice_service --list-devices
python scripts/replay_voice.py tests/fixtures/voice/deck_two.wav
python scripts/replay_voice.py tests/fixtures/voice/fireball.wav --benchmark
python scripts/replay_voice.py tests/fixtures/voice/fireball_left.wav --benchmark
```

Select the mic control in the dashboard. Use `python -m voice.voice_service` for standalone recognition diagnostics. Stop the standalone listener before starting the dashboard mic. Download models once with network access, or copy the extracted directories into models/ offline. Vosk uses explicit local paths. See each script's `--help` for recording and device options.

Optional speaker verification requires `python scripts/download_models.py --speaker`, followed by `python scripts/enroll_speaker.py`. Record all six phrases with the intended microphone. Set `$env:LEXI_SPEAKER="1"` in PowerShell or `export LEXI_SPEAKER=1` on Linux before launching the dashboard. A failed final verification closes the 15-second trust window. Partial commands already released during a trust window can already have executed.

## Calibrate an Android device

Automated input may carry account risk. Choose a practice environment. Install Android platform tools and scrcpy, enable USB debugging, authorize the connected laptop on the phone and obtain its serial from `adb devices`. Start the mirror with `scrcpy -s SERIAL --window-title "LEXI Mirror"`. Keep its content visible, unobstructed and at fixed size and position. Linux live capture uses X11 with xprop and xwininfo.

1. In a match with partially filled elixir, run `python scripts/calibrate_screen.py init --serial SERIAL`. Select arena bounds, four card-art rectangles, the ten-segment elixir region, and filled/empty colour samples.
2. Run `python scripts/calibrate_screen.py screen lobby`, then repeat with `match` and `results` while viewing each screen. Pick a distinctive static visual anchor each time. For menu navigation also capture the optional cards, shop, clan and events anchors.
3. Capture each fixed-deck card when visible using `python scripts/calibrate_screen.py card CARD_ID SLOT normal`. Repeat for the dimmed version. Calibration uses private samples under calibration/. The original geometric emblems shipped with the project support the synthetic vision tests.
4. Use `python scripts/calibrate_screen.py button ACTION [NUMBER]` to mark only the buttons you intend to operate. Each calibration capture gives you time to refocus the mirror.
5. Inspect a saved content-only frame with `python scripts/calibrate_screen.py inspect --frame PATH`, then inspect the live mirror with `python scripts/calibrate_screen.py inspect`. Check all four slots, elixir and the screen classification.
6. In the live workspace, open **Device settings → Enable real phone input**. LEXI loads calibration/phone.json, checks the device geometry and requires a fresh frame before switching. Choose **Start microphone** and give your command. **Disable phone input** stops the live workers. You can also launch directly with `python main.py --dashboard --phone-input --calibration calibration/phone.json`.

Phone mode defaults to direct USB screen capture, so the browser can cover the scrcpy window after calibration. Actual capture speed depends on the device and USB connection. Add `--capture-source mirror` at launch to use the calibrated, unobstructed MSS mirror instead. In both modes the viewer and detectors share the captured image. Old or failed captures stop valid deployments.

For hardware acceptance, record results from one deployment, an ordered pair, slot rotation, low elixir and a partial such as “valk left” extended to “valk left back.” Check a fresh, positively identified replacement card before counting a success. Use pause and manual reconciliation after uncertain input. The controller refuses input on unrecognized physical screens.

## Tests

```
python -m pytest -q
```

Real-model tests skip when weights are unavailable. For the optional mobile browser test set LEXI_BROWSER to a local Chromium-family executable. Run `python -m pytest -q tests/test_frontend_browser.py`. Source fixtures are synthetic speech and original arena images. A hardware run is needed to establish live ASR accuracy and real speech-end-to-input latency.
