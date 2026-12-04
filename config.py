from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA_DIR = ROOT / "data"


@dataclass(frozen=True)
class ControllerConfig:
    command_max_age_s: float = 2.0
    state_max_age_s: float = 0.5
    verification_timeout_s: float = 0.4
    queue_capacity: int = 64
