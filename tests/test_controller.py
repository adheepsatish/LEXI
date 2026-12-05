from dataclasses import replace
from threading import Event, Thread
from time import monotonic

import pytest

from api_server import Runtime
from controller.controller_service import CANCELLED
from core.schemas import Command, UiCommand


def battle():
    rt = Runtime()
    rt.ui.execute(UiCommand("start_battle", None, monotonic()))
    return rt


@pytest.mark.parametrize("change,reason", [
    ("inactive", "Match inactive"), ("unknown", "Elixir unknown"), ("poor", "Insufficient elixir"),
    ("old_state", "Stale game state"), ("old_cmd", "Expired command"), ("target", "Illegal target"),
    ("absent", "Card not in hand"), ("zone", "Illegal target")])
def test_validations(change, reason):
    rt = battle()
    state = rt.store.latest()
    cmd = Command("valkyrie", "middle", monotonic())
    if change == "old_state":
        rt.controller.cfg = replace(rt.cfg, state_max_age_s=0)
    if change == "old_cmd":
        cmd = replace(cmd, timestamp=cmd.timestamp - 3)
    if change in ("unknown", "poor", "inactive"):
        rt.store.update(replace(state, elixir=None if change == "unknown" else 0,
                                match_active=change != "inactive", timestamp=monotonic()))
    if change == "target":
        cmd = replace(cmd, location="left_tower")
    if change == "zone":
        cmd = replace(cmd, location="moon")
    if change == "absent":
        cmd = replace(cmd, card="cannon")
    rt.controller.process(cmd, rt.queue.epoch)
    assert [(h["status"], h["reason"]) for h in rt.journal.history] == [("rejected", reason)]


def test_serial_cycle_and_cost():
    rt = battle()
    assert rt.store.latest().elixir == 5
    for _ in range(5):
        rt.executor.refill_at = 0
        rt.executor.refresh()
    for card, zone in [("valkyrie", "middle"), ("fireball", "right_tower")]:
        rt.controller.process(Command(card, zone, monotonic()), rt.queue.epoch)
    assert rt.store.latest().elixir == 2
    assert [c.name for c in rt.store.latest().hand[:2]] == ["the_log", "skeletons"]
    assert [h["status"] for h in rt.journal.history] == ["dispatched", "confirmed"] * 2
    rt.executor.refill_at = 0
    rt.executor.refresh()
    assert rt.store.latest().elixir == 3


def test_unknown_slot_unconfirmed_cancels_pending_no_retry():
    rt = battle()
    rt.controller.cfg = replace(rt.cfg, verification_timeout_s=.01)
    pending = Command("fireball", "middle", monotonic())
    rt.queue.submit(pending)
    calls = []
    def hide_slot(cmd, card, dispatch):
        calls.append(cmd.id)
        dispatch(lambda: rt.store.update(replace(rt.store.latest(), hand=[], timestamp=monotonic())))
    rt.executor.deploy = hide_slot
    rt.controller.process(Command("valkyrie", "middle", monotonic()), rt.queue.epoch)
    assert len(calls) == 1
    assert rt.queue.paused
    assert rt.journal.history[-1]["status"] == "unconfirmed"
    assert any(h["command_id"] == pending.id and h["reason"] == CANCELLED for h in rt.journal.history)


def test_pause_while_adapter_waits_blocks_second_tap_even_after_resume():
    rt = battle()
    started, release = Event(), Event()
    writes = []
    def delayed(cmd, card, dispatch):
        dispatch(lambda: writes.append("slot"))
        started.set()
        assert release.wait(1)
        dispatch(lambda: writes.append("arena"))
    rt.executor.deploy = delayed
    worker = Thread(target=rt.controller.process, args=(Command("valkyrie","middle",monotonic()),0))
    worker.start()
    assert started.wait(1)
    rt.controller.pause()
    rt.queue.resume()
    release.set()
    worker.join(1)
    assert writes == ["slot"]
    assert rt.queue.paused and rt.journal.history[-1]["status"] == "unconfirmed"
