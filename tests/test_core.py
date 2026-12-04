from dataclasses import replace
from queue import Empty
import pytest
from core.schemas import Card, GameState, Command
from core.game_state import GameStateStore
from controller.command_queue import CommandQueue


def test_store_copies_and_orders():
    store = GameStateStore()
    state = GameState([Card("knight", 2, 3)], None, False, 12)
    store.update(state)
    state.hand.clear()
    assert not store.update(replace(state, timestamp=11))
    store.latest().hand.clear()
    assert len(store.wait_after(11, 0).hand) == 1
    assert store.wait_after(12, 0) is None


def test_queue_batch_atomic_and_emergency():
    q = CommandQueue(2)
    a, b = [Command("hog", "mid", 3) for _ in range(2)]
    assert not q.submit_batch([a, a])
    assert q.submit_batch([a, b])
    assert q.get(0) == a
    assert not q.submit(a)
    assert q.pause() == [b]
    assert not q.submit(replace(b, id="fresh"))
    with pytest.raises(Empty):
        q.get(0)
    q.resume()
    assert q.submit(replace(b, id="fresh"))
