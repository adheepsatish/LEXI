"""MSS capture of a calibrated, visible scrcpy client, in physical desktop pixels."""
from __future__ import annotations

import ctypes
import re
import subprocess
import sys
from dataclasses import asdict, dataclass

import cv2
import numpy as np


class CalibrationError(RuntimeError):
    """The current setup cannot safely use the supplied calibration."""


def check_visibility(title, bounds):
    """Fail closed if the desktop compositor could be showing another client."""
    if sys.platform != "win32":
        # On X11 require the mirror to be active. This also avoids confusing an
        # unrelated window of the same size with the intended mirror.
        active = subprocess.run(["xprop", "-root", "_NET_ACTIVE_WINDOW"], text=True,
                                capture_output=True, check=True, timeout=1).stdout
        window_id = re.search(r"0x[0-9a-fA-F]+", active)
        if window_id:
            report = subprocess.run(["xwininfo", "-id", window_id[0]], text=True,
                                    capture_output=True, check=True, timeout=1).stdout
            if any(line.startswith("xwininfo: Window id:") and line.endswith(f'"{title}"')
                   for line in report.splitlines()):
                return
        raise CalibrationError("Bring the X11 scrcpy mirror to the foreground")
    from ctypes import wintypes
    user = ctypes.windll.user32
    user.FindWindowW.restype = wintypes.HWND
    user.GetWindow.restype = wintypes.HWND
    target = user.FindWindowW(None, title)
    if not target:
        raise CalibrationError("Mirror disappeared")
    candidate = user.GetWindow(wintypes.HWND(target), 3)  # GW_HWNDPREV
    visited = set()
    while candidate:
        if candidate in visited:
            raise CalibrationError("Window stacking changed during capture")
        visited.add(candidate)
        handle = wintypes.HWND(candidate)
        if user.IsWindowVisible(handle) and not user.IsIconic(handle):
            cloaked = wintypes.DWORD()
            ctypes.windll.dwmapi.DwmGetWindowAttribute(handle, 14, ctypes.byref(cloaked), 4)
            rect = wintypes.RECT()
            if (not cloaked.value and user.GetWindowRect(handle, ctypes.byref(rect))
                    and rect.left < bounds.left + bounds.width and rect.right > bounds.left
                    and rect.top < bounds.top + bounds.height and rect.bottom > bounds.top):
                raise CalibrationError("Another window overlaps the mirror. Uncover scrcpy.")
        candidate = user.GetWindow(handle, 3)


@dataclass(frozen=True)
class Bounds:
    left: int
    top: int
    width: int
    height: int

    def __post_init__(self):
        if self.width <= 0 or self.height <= 0:
            raise CalibrationError("Mirror is minimized or has invalid dimensions")


def window_bounds(title):
    if sys.platform == "win32":
        from ctypes import wintypes
        user = ctypes.windll.user32
        # Thread-local, per-monitor physical coordinates, including scaled desktops.
        user.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))
        user.FindWindowW.restype = wintypes.HWND
        handle = wintypes.HWND(user.FindWindowW(None, title))
        if not handle or user.IsIconic(handle) or not user.IsWindowVisible(handle):
            raise CalibrationError(f"Show the scrcpy window titled {title!r}")
        rect, point = wintypes.RECT(), wintypes.POINT()
        if not user.GetClientRect(handle, ctypes.byref(rect)) or not user.ClientToScreen(handle, ctypes.byref(point)):
            raise CalibrationError("Cannot read scrcpy client geometry")
        return Bounds(point.x, point.y, rect.right, rect.bottom)
    result = subprocess.run(["xwininfo", "-name", title], capture_output=True, text=True, timeout=1, check=False)
    fields = ["Absolute upper-left X", "Absolute upper-left Y", "Width", "Height"]
    values = [re.search(rf"^\s*{name}:\s*(-?\d+)", result.stdout, re.M) for name in fields]
    if not all(values) or "Map State: IsViewable" not in result.stdout:
        raise CalibrationError(f"Cannot locate visible X11 mirror {title!r}")
    return Bounds(*(int(value[1]) for value in values))


def content_bounds(window, natural_size, orientation):
    """Fit the uncropped phone image inside scrcpy's black letterbox."""
    w, h = natural_size
    if orientation not in (0, 1, 2, 3) or min(w, h) < 1:
        raise CalibrationError("Invalid phone geometry")
    if orientation % 2:
        w, h = h, w
    scale = min(window.width / w, window.height / h)
    width, height = round(w * scale), round(h * scale)
    return Bounds(window.left + (window.width - width) // 2,
                  window.top + (window.height - height) // 2, width, height)


def pixel_rect(shape, region):
    if len(region) != 4 or not (0 <= region[0] < region[2] <= 1 and 0 <= region[1] < region[3] <= 1):
        raise CalibrationError(f"Invalid normalized ROI {region!r}")
    h, w = shape[:2]
    x1, y1, x2, y2 = (round(v * dim) for v, dim in zip(region, (w, h, w, h), strict=True))
    if x2 <= x1 or y2 <= y1:
        raise CalibrationError("Calibrated ROI is too small")
    return x1, y1, x2, y2


def crop(frame, region):
    x1, y1, x2, y2 = pixel_rect(frame.shape, region)
    return frame[y1:y2, x1:x2]


class ScreenCapture:
    def __init__(self, title, expected, natural_size, orientation, locate=window_bounds, factory=None,
                 visibility=check_visibility):
        self.title = title
        self.expected = expected
        self.content = content_bounds(expected, natural_size, orientation)
        self.locate = locate
        self.factory = factory
        self.visibility = visibility
        self.session = None
        self.invalid = False

    def _check(self):
        if self.invalid or self.locate(self.title) != self.expected:
            self.invalid = True
            raise CalibrationError("Mirror moved or resized. Recalibrate before continuing.")
        self.visibility(self.title, self.content)

    def grab(self):
        self._check()
        if self.session is None:
            if self.factory is None:
                from mss import mss
                self.factory = mss
            self.session = self.factory()
        frame = np.asarray(self.session.grab(asdict(self.content)))
        self._check()
        return cv2.cvtColor(frame, cv2.COLOR_BGRA2BGR)

    def close(self):
        if self.session:
            self.session.close()
            self.session = None
