import numpy as np

from .screen_capture import crop


class ElixirDetector:
    """Sample ten segment interiors. Reject holes, transitions and unexpected colors."""
    def __init__(self, region, filled_bgr, empty_bgr, tolerance=46):
        self.region = region
        self.filled = np.asarray(filled_bgr, dtype=np.float32)
        self.empty = np.asarray(empty_bgr, dtype=np.float32)
        self.tolerance = tolerance
        if any(ref.shape != (3,) or (ref < 0).any() or (ref > 255).any()
               for ref in (self.filled, self.empty)):
            raise ValueError("Elixir calibration needs valid BGR colors")
        if np.linalg.norm(self.filled - self.empty) < tolerance * 2:
            raise ValueError("Filled and empty elixir samples are too similar")

    def read(self, frame):
        bar = crop(frame, self.region)
        h, w = bar.shape[:2]
        if w < 20:
            return None
        count = 0
        for i in range(10):
            patch = bar[h // 4:max(h // 4 + 1, 3*h // 4),
                        int((i + .22)*w/10):max(int((i + .22)*w/10)+1, int((i + .78)*w/10))]
            pixels = patch.astype(np.float32)
            if (np.linalg.norm(pixels - self.filled, axis=2) <= self.tolerance).mean() >= .72:
                if count != i:
                    return None
                count += 1
            elif (np.linalg.norm(pixels - self.empty, axis=2) <= self.tolerance).mean() < .72:
                return None
        return count
