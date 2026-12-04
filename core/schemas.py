from dataclasses import dataclass, field
from typing import Literal
from uuid import uuid4


def new_id():
    return uuid4().hex


@dataclass(frozen=True)
class Command:
    card: str
    location: str
    timestamp: float
    confidence: float | None = None
    id: str = field(default_factory=new_id)


@dataclass(frozen=True)
class UiCommand:
    action: str
    number: int | None
    timestamp: float
    confidence: float | None = None
    id: str = field(default_factory=new_id)


@dataclass(frozen=True)
class Card:
    name: str
    slot: int
    cost: int


@dataclass(frozen=True)
class GameState:
    hand: list[Card]
    elixir: int | None
    match_active: bool
    timestamp: float


@dataclass(frozen=True)
class ActionResult:
    command: Command | UiCommand
    status: Literal["dispatched", "confirmed", "rejected", "unconfirmed"]
    message: str
    latency_ms: float

    @property
    def success(self):
        return self.status == "confirmed"
