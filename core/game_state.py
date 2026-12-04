from dataclasses import replace
from threading import Condition
from time import monotonic

from core.schemas import GameState


class GameStateStore:
    def __init__(self):
        self._cv = Condition()
        self._state = GameState([], None, False, float("-inf"))

    def update(self, state):
        with self._cv:
            if state.timestamp < self._state.timestamp:
                return False
            self._state = replace(state, hand=list(state.hand))
            self._cv.notify_all()
            return True

    def refresh(self):
        with self._cv:
            self.update(replace(self._state, timestamp=monotonic()))

    def latest(self):
        with self._cv:
            return replace(self._state, hand=list(self._state.hand))

    def wait_after(self, ts, timeout):
        with self._cv:
            if self._cv.wait_for(lambda: self._state.timestamp > ts, timeout):
                return self.latest()
            return None
