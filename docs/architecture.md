# Architecture

The laptop hosts one Python process with one Uvicorn worker. FastAPI serves local assets and HTTP handlers. Voice, capture and serial execution have dedicated workers. Viewers poll for changed snapshots over independent WebSockets. The controller never writes to a client socket. Synchronous API work runs in the thread pool.

## Command lifecycle

The live console uses /api/phone/devices for discovery and /api/phone/frame for the latest image. Before calibration a selected device supplies a read-only ADB preview. Enabling phone input loads the machine's profile, validates geometry and waits for a fresh capture. The vision worker retains the very frame it classified. JPEG encoding happens on the request thread, and each viewer fetches again only after its last request finishes. Direct USB capture works with the desktop mirror covered. The alternate MSS source requires a visible, calibrated scrcpy window.

POST /api/command/text returns command_ids (also ids), card_ids, ui_results (also ui) and reasons. Card submissions set queued to true. The terminal outcome arrives in WebSocket history under the same command ID.

Microphone samples are 16 kHz mono int16 in 50 ms blocks. A bounded buffer sheds older audio under pressure. A grammar-constrained Vosk decoder emits partials and finals. Longest-phrase parsing and strict command patterns prevent isolated words from becoming moves. Clause positions suppress duplicate dispatch on partial-to-final revisions. A pause clears pending commands. It cannot undo input already sent.

Typed and spoken commands use the same parser and bounded queue. The controller validates command age, capture age, active screen, hand slot, target and cost. Unknown elixir prevents deployment. The ADB adapter converts oriented screen fractions to logical phone pixels and checks geometry at startup and caches a successful check for two seconds. A deploy checks the cache before its slot tap and keeps that geometry through its arena tap. Failed ADB writes or acknowledgements invalidate the cache before another action. A queue generation check immediately before each write prevents resumed sessions from sending previously cancelled work. An acknowledged ADB tap only establishes transport success. A new recognized card in the original slot confirms a deployment. Missing or ambiguous slot observations cannot confirm it.

A submitted UI command and a deployment share the same FIFO. Mock UI actions update simulated screens. Real UI confirmation records successful execution of the calibrated tap. Hardware screen recognition requires lobby, match and results anchors and accepts optional menu anchors. Private calibration contains the per-machine window geometry and templates.

## Measurement

All process times use monotonic seconds. Capture timestamps represent acquisition start. The first dispatch timestamp is sampled immediately before the executor writes input, after geometry queries. The history reports elapsed milliseconds from the command's audio timestamp, or from parsing for a typed request. Mock adapters label timings as simulated. Compare independent final word alignment against dispatch when benchmarking partial ASR. An observed partial may become available after speech has ended.

Latest-only vision storage copies each hand and refuses older timestamps. The event journal retains 180 history records and 30 voice events. Clients use unique event IDs and an initial state snapshot to recover from disconnection. Achievements and XP live in browser localStorage.

## Team ownership

| Member | Feature area |
| --- | --- |
| 1 | Offline audio, grammar, recognition, speaker verification and replay |
| 2 | Capture, state detection, calibration and synthetic frame fixtures |
| 3 | Contracts, controller, ADB, integrations and API lifecycle |
| 4 | Local dashboard, overlay, arena and interaction tests |

Pull requests can target main after a remote repository is configured. Model weights, logs, runtime caches, local enrollment and phone calibration are excluded from Git.
