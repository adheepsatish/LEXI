"""Thread-owned capture with latest-only publication; measurements use monotonic seconds."""
from __future__ import annotations

import json
from pathlib import Path
from threading import Event, Thread
from time import monotonic

from config import DATA_DIR
from core.schemas import GameState
from .card_detector import CardDetector
from .elixir_detector import ElixirDetector
from .match_detector import MatchDetector
from .screen_capture import Bounds, ScreenCapture


class FrameReader:
    def __init__(self, cards, elixir, screens):
        self.cards = cards
        self.elixir = elixir
        self.screens = screens

    def read(self, frame, timestamp):
        screen = self.screens.read(frame)
        if screen == "match":
            return screen, GameState(self.cards.read(frame), self.elixir.read(frame), True, timestamp)
        return screen, GameState([], None, False, timestamp)


class MockVisionService:
    def __init__(self, store, interval=.075, refresh=None):
        if not .05 <= interval <= .1:
            raise ValueError("Vision interval must be 50–100 ms")
        self.store = store
        self.refresh = refresh or store.refresh
        self.interval = interval
        self._stop = Event()
        self._worker = None
        self.error = None
        self.screen = "lobby"
        self.last_interval_ms = None

    def tick(self, timestamp):
        self.refresh()
        self.screen = "match" if self.store.latest().match_active else "lobby"

    def _run(self):
        last = None
        try:
            while not self._stop.is_set():
                start = monotonic()
                if last is not None:
                    self.last_interval_ms = (start - last) * 1000
                last = start
                try:
                    self.tick(start)
                    self.error = None
                except Exception as exc:
                    self.screen = "unknown"
                    self.error = str(exc)
                    self.store.update(GameState([], None, False, start))
                self._stop.wait(max(0, self.interval - (monotonic() - start)))
        finally:
            self._close()

    def _close(self):
        pass

    def start(self):
        if not self._worker or not self._worker.is_alive():
            self._stop.clear()
            self._worker = Thread(target=self._run, name="lexi-vision", daemon=True)
            self._worker.start()

    def stop(self):
        self._stop.set()
        if self._worker:
            self._worker.join()


class VisionService(MockVisionService):
    def __init__(self, store, capture, reader, interval=.075):
        super().__init__(store, interval)
        self.capture = capture
        self.reader = reader
        self.screen = "unknown"
        self.preview = None

    @classmethod
    def from_file(cls, store, path):
        path = Path(path)
        calibration = json.loads(path.read_text(encoding="utf-8-sig"))
        vision = calibration["vision"]
        cards = json.loads((DATA_DIR / "cards.json").read_text())
        deck = json.loads((DATA_DIR / "deck.json").read_text())
        capture = ScreenCapture(vision["window_title"], Bounds(**vision["window_bounds"]),
                                calibration["natural_size"], calibration["orientation"])
        reader = FrameReader(CardDetector(vision["hand_regions"], path.parent / vision["template_dir"],
                                          {name: cards[name]["cost"] for name in deck}),
                             ElixirDetector(vision["elixir_region"], vision["filled_bgr"], vision["empty_bgr"]),
                             MatchDetector(vision["screen_regions"], path.parent / vision["reference_dir"]))
        return cls(store, capture, reader)

    def tick(self, timestamp):
        try:
            frame = self.capture.grab()
            self.screen, state = self.reader.read(frame, timestamp)
        except Exception:
            self.preview = None
            raise
        self.preview = timestamp, frame
        self.store.update(state)

    def _close(self):
        self.capture.close()
