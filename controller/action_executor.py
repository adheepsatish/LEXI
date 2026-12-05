from collections import deque
from dataclasses import replace
from threading import RLock
from time import monotonic
from core.schemas import Card, GameState


class MockActionExecutor:
    def __init__(self, store, deck, cards):
        self.store = store
        self.deck = deck
        self.cards = cards
        self.reserve = deque()
        self.screen = "lobby"
        self.deck_number = 1
        self.lock = RLock()
        self.reset(False)

    def card(self, name, slot):
        return Card(name, slot, self.cards[name]["cost"])

    def reset(self, active):
        self.refill_at = monotonic() + 2.8
        self.reserve = deque(self.deck[4:])
        self.store.update(GameState([self.card(n, i + 1) for i, n in enumerate(self.deck[:4])],
                                    5 if active else 10, active, monotonic()))

    def deploy(self, cmd, card, dispatch=None):
        if dispatch:
            return dispatch(lambda: self.deploy(cmd, card))
        with self.lock:
            state = self.store.latest()
            hand = list(state.hand)
            hand[card.slot - 1] = self.card(self.reserve.popleft(), card.slot)
            self.reserve.append(card.name)
            self.store.update(replace(state, hand=hand, elixir=state.elixir - card.cost, timestamp=monotonic()))

    def refresh(self):
        with self.lock:
            now = monotonic()
            state = self.store.latest()
            if state.match_active and now >= self.refill_at:
                self.refill_at = now + 2.8
                self.store.update(replace(state, elixir=min(10, state.elixir + 1), timestamp=now))
            else:
                self.store.refresh()
