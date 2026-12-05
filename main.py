import argparse
from time import monotonic

from api_server import Runtime, create_app


def mock_demo():
    rt = Runtime()
    rt.start()
    try:
        rt.text("deck two then start battle")
        ids = rt.text("valk middle")["card_ids"]
        # Each play in this demo is player-specified. Allow the simulated bar to refill.
        with rt.changed:
            if not rt.changed.wait_for(lambda: any(h["command_id"] == ids[0] and h["status"] == "confirmed"
                                                   for h in rt.journal.history), 3):
                raise RuntimeError("First mock deployment was not confirmed")
        deadline = monotonic() + 10
        state = rt.store.latest()
        while state.elixir < 4:
            state = rt.store.wait_after(state.timestamp, max(0, deadline - monotonic()))
            if state is None:
                raise RuntimeError("Mock elixir did not refill")
        ids.extend(rt.text("fireball right bridge")["card_ids"])
        with rt.changed:
            if not rt.changed.wait_for(lambda: all(any(e["command_id"] == cid and e["status"] == "confirmed"
                    for e in rt.journal.history) for cid in ids), 3):
                raise RuntimeError("Mock integration failed to confirm both plays")
        for item in rt.snapshot()["history"]:
            print(f"{item['card_name']:18} {item['status']:10} {item['latency']['total_ms']:7.2f} ms simulated")
    finally:
        rt.stop()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="LEXI offline voice controller")
    parser.add_argument("--dashboard", action="store_true")
    parser.add_argument("--phone-input", action="store_true", help="Enable calibrated ADB phone input")
    parser.add_argument("--calibration", metavar="FILE")
    parser.add_argument("--capture-source", choices=("mirror", "usb"), default="usb",
                        help="Phone mode: capture the Android framebuffer or the visible scrcpy mirror")
    args = parser.parse_args()
    if args.phone_input != bool(args.calibration) or (args.phone_input and not args.dashboard):
        parser.error("Real input requires --dashboard --phone-input --calibration FILE")
    if args.dashboard:
        import uvicorn
        uvicorn.run(create_app(args.calibration, args.capture_source), host="127.0.0.1", port=8000, workers=1)
    else:
        mock_demo()
