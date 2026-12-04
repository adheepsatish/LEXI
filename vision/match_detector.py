from pathlib import Path

from .card_detector import feature, identify, load_image
from .screen_capture import CalibrationError, crop


class MatchDetector:
    def __init__(self, regions, reference_dir):
        self.regions = regions
        if set(regions) != {"lobby", "match", "results"}:
            raise CalibrationError("Calibrate lobby, match and results screen anchors")
        self.examples = {name: {name: [feature(load_image(Path(reference_dir) / f"{name}.png"))]}
                         for name in regions}

    def read(self, frame):
        hits = [name for name, region in self.regions.items()
                if identify(crop(frame, region), self.examples[name], threshold=15, margin=0)]
        return hits[0] if len(hits) == 1 else "unknown"
