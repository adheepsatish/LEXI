from dataclasses import dataclass
from math import isfinite


def point(value):
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        raise ValueError("Calibrate both coordinates")
    if not all(type(n) in (int, float) and isfinite(n) and 0 <= n <= 1 for n in value):
        raise ValueError("Coordinates must be fractions from zero to one")
    return tuple(value)


@dataclass(frozen=True)
class PhoneCalibration:
    serial: str
    natural_size: tuple
    orientation: int
    slots: tuple
    arena_rect: tuple

    @classmethod
    def from_dict(cls, data):
        width, height = data["natural_size"]
        orientation = data["orientation"]
        serial = data["serial"]
        if (not isinstance(serial, str) or not serial.strip() or
                type(orientation) is not int or orientation not in range(4) or
                any(type(n) is not int or n < 2 for n in (width, height))):
            raise ValueError("Invalid phone identity, size or orientation")
        slots = tuple(point(p) for p in data["slots"])
        rect = data["arena_rect"]
        left, top = point(rect[:2])
        right, bottom = point(rect[2:])
        if len(slots) != 4 or len(set(slots)) != 4 or left >= right or top >= bottom:
            raise ValueError("Calibrate all four distinct slots and the arena")
        return cls(serial, (width, height), orientation, slots, (left, top, right, bottom))

    def pixels(self, fraction):
        # Fractions were measured on the oriented screen; ADB input uses that display.
        x, y = point(fraction)
        w, h = self.natural_size
        if self.orientation % 2:
            w, h = h, w
        return round(x * (w - 1)), round(y * (h - 1))

    def arena_point(self, fraction):
        x, y = point(fraction)
        left, top, right, bottom = self.arena_rect
        return left + x * (right - left), top + y * (bottom - top)
