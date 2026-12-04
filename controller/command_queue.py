from collections import deque
from queue import Empty
from threading import Condition, RLock


class CommandQueue:
    def __init__(self, capacity=64):
        self.lock = RLock()
        self._ready = Condition(self.lock)
        self.capacity = capacity
        self._pending = deque()
        self._seen = set()
        self._paused = False
        self.epoch = 0

    @property
    def paused(self):
        with self.lock:
            return self._paused

    def submit(self, cmd):
        return self.submit_batch([cmd])

    def submit_batch(self, cmds):
        cmds = list(cmds)
        ids = {cmd.id for cmd in cmds}
        with self.lock:
            if (self._paused or len(cmds) + len(self._pending) > self.capacity
                    or len(ids) != len(cmds) or self._seen.intersection(ids)):
                return False
            self._seen.update(ids)
            self._pending.extend(cmds)
            self._ready.notify()
            return True

    def take(self, timeout):
        with self.lock:
            if not self._ready.wait_for(lambda: bool(self._pending), timeout):
                raise Empty
            return self._pending.popleft(), self.epoch

    def get(self, timeout=None):
        return self.take(timeout)[0]

    def pause(self):
        with self.lock:
            self.epoch += 1
            self._paused = True
            pending = list(self._pending)
            self._pending.clear()
            return pending

    def resume(self):
        with self.lock:
            self._paused = False
