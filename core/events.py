from collections import deque
from copy import deepcopy
from threading import RLock
from uuid import uuid4
from time import monotonic

from core.schemas import UiCommand


class Journal:
    def __init__(self):
        self.lock = RLock()
        self.history = deque(maxlen=180)
        self.voice_events = deque(maxlen=30)
        self.sources = {}
        self.revision = 0

    def voice(self, event):
        with self.lock:
            self.voice_events.append(deepcopy(event))
            self.revision += 1

    def record(self, result):
        cmd = result.command
        ui = isinstance(cmd, UiCommand)
        with self.lock:
            source = self.sources.get(cmd.id, "voice")
            self.history.append(dict(event_id=uuid4().hex, command_id=cmd.id, timestamp=monotonic(),
                card_name=f"UI {cmd.action}" if ui else cmd.card,
                action=cmd.action if ui else None, number=cmd.number if ui else None,
                zone=None if ui else cmd.location, status=result.status, reason=result.message,
                source=source, latency={"total_ms": result.latency_ms}))
            if result.status != "dispatched":
                self.sources.pop(cmd.id, None)
            self.revision += 1
