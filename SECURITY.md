# Security

LEXI controls a real phone, so the local server is treated as a privileged interface.

| Threat | Mitigation | Test |
| --- | --- | --- |
| A web page sends commands to `127.0.0.1` | Cross-origin POSTs → 403; cross-origin WebSockets closed (1008) | `tests/test_security.py` |
| DNS rebinding (foreign `Host` resolving to loopback) | `TrustedHostMiddleware` allows only loopback names → 400 | `tests/test_security.py` |
| Script injection / clickjacking | CSP `script-src 'self'`, `object-src 'none'`, `frame-ancestors 'none'`; all UI text set with `textContent` | `tests/test_security.py` |
| Accidental real input | Phone mode needs a calibration file **and** an explicit `x-lexi-phone-input: enable` request; geometry re-checked; stale state or commands are rejected | `tests/test_api.py`, `tests/test_controller.py` |
| Oversized input | Text commands limited to 1–2048 characters; queue capacity 64 | `tests/test_security.py` |
| Shell injection | All subprocesses (`adb`, `scrcpy`, Vosk probe) use fixed argument lists, never `shell=True` | ruff `S` rules in CI |
| Malicious model archive | Fixed HTTPS URL; zip entries outside the model folder are refused | `tests/test_security.py` |
| Leaking personal data | Calibration, speaker profiles, logs and models are git-ignored; nothing leaves the laptop | `.gitignore` |

Report a problem by opening a private security advisory on the GitHub repository.
