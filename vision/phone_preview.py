"""On-demand, read-only Android preview before game calibration."""
import subprocess
import cv2
import numpy as np


def adb_output(*args):
    try:
        return subprocess.run(["adb", *args], capture_output=True, timeout=5, check=True).stdout
    except FileNotFoundError as exc:
        raise ValueError("ADB is unavailable. Install Android platform tools and add adb to PATH.") from exc
    except subprocess.TimeoutExpired as exc:
        raise ValueError("The phone timed out. Check the USB connection.") from exc
    except subprocess.CalledProcessError as exc:
        raise ValueError(exc.stderr.decode(errors="replace").strip() or "ADB connection failed.") from exc


def devices():
    found = []
    for line in adb_output("devices", "-l").decode(errors="replace").splitlines()[1:]:
        fields = line.split()
        if len(fields) >= 2:
            model = next((f[6:].replace("_", " ") for f in fields[2:] if f.startswith("model:")), fields[0])
            found.append(dict(serial=fields[0], status=fields[1], model=model))
    return found


def preview_png(serial):
    frame = adb_output("-s", serial, "exec-out", "screencap", "-p")
    if not frame.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError("The device returned an unreadable frame.")
    return frame


class UsbCapture:
    """Read the device framebuffer even when the desktop covers the scrcpy window."""
    def __init__(self, profile):
        self.serial = profile["serial"]
        w, h = profile["natural_size"]
        self.aspect = h / w if profile["orientation"] % 2 else w / h

    def grab(self):
        png = preview_png(self.serial)
        frame = cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_COLOR)
        if frame is None:
            raise ValueError("Unreadable USB frame")
        height, width = frame.shape[:2]
        if abs(width / height / self.aspect - 1) > .01:
            raise ValueError("Phone aspect ratio changed. Restore the calibrated orientation.")
        return frame

    def close(self):
        pass
