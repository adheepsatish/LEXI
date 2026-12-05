import re
import subprocess
from queue import Empty, Queue
from threading import Thread
from time import monotonic
from uuid import uuid4


class AdbExecutor:
    def __init__(self, calibration, zones, run=subprocess.run, popen=subprocess.Popen):
        self.calibration = calibration
        self.zones = zones
        self.run = run
        self.popen = popen
        self.shell = None
        self.geometry_checked = None

    def _query(self, *args):
        return self.run(["adb", "-s", self.calibration.serial, "shell", *args],
                        capture_output=True, text=True, check=True, timeout=2).stdout

    def check_geometry(self):
        self.geometry_checked = None
        report = self._query("wm", "size")
        sizes = re.findall(r"(?:Physical|Override) size:\s*(\d+)x(\d+)", report)
        orientation = re.search(r"SurfaceOrientation:\s*(\d+)", self._query("dumpsys", "input"))
        if (not sizes or tuple(map(int, sizes[-1])) != self.calibration.natural_size or
                not orientation or int(orientation[1]) != self.calibration.orientation):
            raise ValueError("Phone geometry changed or unavailable. Recalibrate.")
        self.geometry_checked = monotonic()

    def _ensure_geometry(self):
        if self.geometry_checked is None or monotonic() - self.geometry_checked >= 2:
            self.check_geometry()

    def _connect(self):
        self.shell = self.popen(["adb", "-s", self.calibration.serial, "shell", "-T"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, bufsize=1)
        self.replies = Queue()
        def read(stream, replies):
            try:
                for line in stream:
                    replies.put(line.strip())
            finally:
                replies.put(None)
        Thread(target=read, args=(self.shell.stdout, self.replies), daemon=True).start()

    def tap(self, fraction, dispatch=None):
        self._ensure_geometry()
        self._tap(fraction, dispatch)

    def _tap(self, fraction, dispatch):
        pixels = self.calibration.pixels(fraction)
        if self.shell is None:
            try:
                self._connect()
            except OSError:
                self.geometry_checked = None
                raise
        token = uuid4().hex
        x, y = pixels
        def write():
            self.shell.stdin.write(f"input tap {x} {y}; echo {token}-$?\n")
            self.shell.stdin.flush()
        try:
            if dispatch:
                dispatch(write)
            else:
                write()
        except OSError:
            self.close()
            raise
        try:
            reply = self.replies.get(timeout=2)
        except Empty:
            reply = None
        if reply != token + "-0":
            self.close()
            raise RuntimeError("ADB input outcome unknown")

    def deploy(self, cmd, card, dispatch=None):
        self._ensure_geometry()
        self._tap(self.calibration.slots[card.slot - 1], dispatch)
        self._tap(self.calibration.arena_point(self.zones[cmd.location]), dispatch)

    def close(self):
        self.geometry_checked = None
        if self.shell is not None:
            if self.shell.poll() is None:
                self.shell.kill()
            self.shell.wait(timeout=2)
            self.shell.stdin.close()
            self.shell.stdout.close()
            self.shell = None
