# LEXI correction checks

| Item | Implementation | Verification |
| --- | --- | --- |
| 0 · Line endings | `.gitattributes:1` sets LF for text and marks WEBP, PNG and WAV binary. Commit `15c0a86` records the policy. | Ran `git add --renormalize .`. Tracked text was already LF in the index. After normalizing the working copies, `git ls-files --eol` reported no CRLF or mixed working files. |
| 1 · B1 | `controller/adb_executor.py:32` checks the two-second cache once per deploy. A failed acknowledgement closes the shell and invalidates its geometry. | `tests/test_adb.py:47` checks two writes and zero geometry queries on a fresh cache, including expiry between taps. It also checks the next action after a failed acknowledgement. |
| 2 · B2 | `voice/recognizer.py:48` aligns recent captured speech without finalizing the streaming recognizer. `voice/voice_service.py:128` uses the word endpoint and 160 ms grace for an extendable location. | `tests/test_voice_service.py:126` checks the wait, the original endpoint and deduplication after “left bridge”. `tests/test_voice_replay.py:44` checks one command and the 400 ms budget on paced audio. |
| 3 · C1 | `voice/voice_service.py:86` ends a noise-only utterance before publishing events. | `tests/test_voice_service.py:118` checks empty text, one unknown token and repeated unknown tokens. Each produces zero events and zero queued commands. |
| 4 · D1 | `frontend/public/play/play.js:115` sets disabled, aria-disabled and the unavailable title using action metadata. | `tests/test_frontend_browser.py:122` checks every battle tab. Clicking Shop and processing noise leave history unchanged while the bar refills. |
| 5 · D2 | `frontend/public/play/play.js:196` groups matching rejected actions and reasons using the journal event time. Raw history retains individual outcomes. | `tests/test_frontend_browser.py:148` checks ×2 for rejected plays and UI actions. Another rejection after the three-second window gets its own row. |
| 6 · D3 | `frontend/public/play/play.js:61` shows the queued phrase. `frontend/public/play/play.js:69` matches terminal outcomes by command ID, including history that arrives before the HTTP response. | `tests/test_frontend_browser.py:143` observes “Queued: fireball right bridge” followed by red “Insufficient elixir”. The preceding successful play turns green. |
| 7 · D4 | `controller/action_executor.py:26` starts a battle at five elixir. `controller/action_executor.py:43` regenerates one every 2.8 seconds up to ten. `frontend/public/play/play.css:1121` animates each filled segment. | `tests/test_frontend_browser.py:121` observes five, then six filled segments and the CSS transition. |
| 8 · D5 | `frontend/public/play/play.js:216` labels simulated feed latency “sim”. `frontend/public/play/play.js:256` gates Quick draw on real execution. | `tests/test_frontend_browser.py:141` checks the feed and persisted achievements after a confirmed mock play. |
| 9 · D6 | `frontend/public/play/play.js:341` dismisses the modal locally on Escape, then checks the current screen before sending close. | `tests/test_frontend_browser.py:113` checks immediate dismissal with close excluded from the current screen and verifies no extra history item. |
| 10 · D7 | `frontend/public/play/play.js:172` gives an empty slot an accessible label. `frontend/public/play/play.css:1126` draws its outline. | `tests/test_frontend_browser.py:132` checks “Empty slot” and empty visible text after removing a slot from the observed hand. |
| 11 · D8 | `tests/test_play_phrases.py:7` extracts every data-say from the practice HTML. | `test_every_data_say_is_one_real_command` runs the production parser on every phrase and checks for exactly one command and no rejection. |
| 12 · A3 | `docs/verification.md:23` records the default and browser-enabled Windows runs. | Both command outputs appear below. All local-model checks ran in both suites. |

## Acceptance results

The project virtual environment ran these checks. The Chrome run exercised the simulated battle at `/play/`. The live phone workspace remains at `/`.

```text
python -m pytest -q -rs --disable-warnings --tb=short
SKIPPED [1] tests\test_frontend_browser.py:26: Set LEXI_BROWSER to a Chromium executable
116 passed, 1 skipped, 237 warnings in 21.56s

$env:LEXI_BROWSER='C:\Program Files\Google\Chrome\Application\chrome.exe'
python -m pytest -q -rs --disable-warnings --tb=short
117 passed, 244 warnings in 26.60s

python -m voice.voice_service --check-vocab
Verified 124 grammar tokens against Vosk.

python scripts/replay_voice.py tests/fixtures/voice/fireball_left.wav --benchmark
mode: simulated
command_count: 1
location: left_bridge
aligned_speech_end_s: 1.14
speech_end_to_first_mock_dispatch_ms: 161.2

python main.py
UI select_deck     confirmed     0.14 ms simulated
UI start_battle    confirmed     0.18 ms simulated
valkyrie           dispatched    0.11 ms simulated
valkyrie           confirmed     0.11 ms simulated
fireball           dispatched    0.33 ms simulated
fireball           confirmed     0.33 ms simulated
```

The replay uses an independent final Vosk alignment of the same WAV as its reference. Its latency covers dispatch to the mock executor. Physical microphone-to-phone latency remains unverified.
