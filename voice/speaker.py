"""Local Vosk voiceprints. Trust expires on a monotonic clock."""
import json
import os
from pathlib import Path
from time import monotonic

import numpy as np

PROFILE = Path(__file__).resolve().parents[1] / "models/player-profile.json"


def unit(vector):
    x = np.asarray(vector, dtype=float)
    norm = np.linalg.norm(x)
    if x.ndim != 1 or not np.isfinite(norm) or norm < 1e-8:
        raise ValueError("Invalid speaker vector")
    return x / norm


def enroll(samples):
    if len(samples) != 6:
        raise ValueError("Six voice samples required")
    vectors = np.array([unit(v) for v in samples])
    center = unit(vectors.mean(axis=0))
    # Score each utterance against the other five, excluding its own contribution.
    scores = [float(v @ unit(vectors.sum(axis=0) - v)) for v in vectors]
    return {"vector": center.tolist(), "threshold": float(np.clip(min(scores) - .10, .35, .75))}


class SpeakerCheck:
    def __init__(self, profile=None, clock=monotonic):
        if profile is None:
            path = Path(os.environ.get("LEXI_SPEAKER_PROFILE", PROFILE))
            if not path.is_file():
                raise ValueError("Speaker profile missing. Run python scripts/enroll_speaker.py")
            profile = json.loads(path.read_text(encoding="utf-8"))
        self.vector = unit(profile["vector"])
        self.threshold = float(profile["threshold"])
        if not .35 <= self.threshold <= .75:
            raise ValueError("Invalid speaker threshold")
        self.clock = clock
        self.until = 0

    @property
    def trusted(self):
        return self.clock() < self.until

    def verify(self, vector):
        try:
            score = float(self.vector @ unit(vector))
        except (ValueError, TypeError):
            score = -1
        good = score >= self.threshold
        self.until = self.clock() + 15 if good else 0
        return good
