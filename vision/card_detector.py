from pathlib import Path

import cv2
import numpy as np

from core.schemas import Card
from .screen_capture import CalibrationError, crop


def feature(image):
    return cv2.resize(image, (24, 30), interpolation=cv2.INTER_AREA).astype(np.float32)


def load_image(path):
    image = cv2.imread(str(path), cv2.IMREAD_COLOR)
    if image is None:
        raise CalibrationError(f"Missing or unreadable calibration image: {path}")
    return image


def identify(image, examples, threshold, margin):
    """Compare registered crops; absolute error rejects blanks and ties fail closed."""
    target = feature(image)
    scores = sorted((min(float(np.abs(target - ref).mean()) for ref in refs), name)
                    for name, refs in examples.items())
    if scores and scores[0][0] <= threshold and (len(scores) == 1 or scores[1][0] - scores[0][0] >= margin):
        return scores[0][1]
    return None


class CardDetector:
    def __init__(self, regions, template_dir, costs):
        if len(regions) != 4:
            raise CalibrationError("Four hand slot rectangles are required")
        self.regions = regions
        self.costs = costs
        self.examples = {card: [feature(load_image(Path(template_dir) / card / f"{variant}.png"))
                                for variant in ("normal", "dimmed")] for card in costs}

    def read(self, frame):
        hand = []
        for slot, region in enumerate(self.regions, start=1):
            name = identify(crop(frame, region), self.examples, threshold=19, margin=3)
            if name:
                hand.append(Card(name=name, slot=slot, cost=self.costs[name]))
        return hand
