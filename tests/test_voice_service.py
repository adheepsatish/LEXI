from queue import Empty
from threading import Event
from time import monotonic, sleep

import pytest

from controller.command_queue import CommandQueue
from voice.microphone import AudioBlock, Microphone
from voice.speaker import SpeakerCheck, enroll
from voice.voice_service import VoiceService


def wait(predicate):
    end = monotonic() + 2
    while not predicate() and monotonic() < end:
        sleep(.01)
    assert predicate()


def test_fake_worker_and_viewer():
    seen, ui = [], []
    class Mic:
        def start(self):
            self.frames = iter(range(1, 5))
        def read(self, timeout):
            n = next(self.frames, None)
            if n:
                return AudioBlock(b"\x00\x00", monotonic(), n)
            sleep(.01)
        def close(self):
            pass
    class Decoder:
        def feed(self, block):
            text = ["valk left", "valk left back", "valk left back then deck two",
                    "valk left back then deck two"][block.sequence - 1]
            return dict(text=text, final=block.sequence == 4, timestamp=block.end_s)
    def viewer(e):
        seen.append(e)
        raise ValueError("viewer disconnected")
    q = CommandQueue()
    s = VoiceService(q, on_event=viewer, on_ui_command=lambda c: ui.append(c) or True,
                     mic_factory=Mic, recognizer_factory=Decoder)
    assert s.start()
    try:
        assert q.get(1).location == "left_back"
        wait(lambda: len(seen) >= 6)
        with pytest.raises(Empty):
            q.get(.01)
        assert len(ui) == 1 and ui[0].number == 2
        events = [e for e in seen if e["type"] in {"ui_command", "command"}]
        assert [e["order"] for e in events] == [0, 1]
        assert events[0]["batch"] == events[1]["batch"]
        assert all(e["accepted"] for e in events)
    finally:
        s.stop()
    assert not s.listening


def test_slow_viewer_and_pause():
    blocked = Event()
    reached = Event()
    def viewer(e):
        reached.set()
        blocked.wait(2)
    q = CommandQueue()
    v = VoiceService(q, on_event=viewer)
    try:
        v.process("valk mid", False, 100)
        assert reached.wait(1)
        v.process("valk mid then cancel", False, 101)
        assert q.paused
        v.process("resume", True, 102)  # same utterance, prior stop still wins
        assert q.paused
        v.process("resume", True, 103)
        assert not q.paused
        with pytest.raises(Empty):
            q.get(.01)
    finally:
        blocked.set()


def test_clauses_use_audio_clock():
    q = CommandQueue()
    v = VoiceService(q)
    words = [{"word": word, "end": i} for i, word in enumerate(["hog", "mid", "then", "deck", "two"], 1)]
    v.process("hog mid then deck two", True, 105, words=words)
    assert [q.get(.1).timestamp, q.get(.1).timestamp] == [102, 105]


def test_revised_clause_position_and_intentional_repeat():
    q = CommandQueue()
    service = VoiceService(q)
    service.process("fireball middle", False, 1)
    service.process("banana then fireball middle", False, 1.1)
    service.process("banana then fireball middle then fireball middle", True, 1.2)
    assert [q.get(0).timestamp, q.get(0).timestamp] == [1, 1.2]
    with pytest.raises(Empty):
        q.get(0)


def test_optional_wait(monkeypatch):
    clock = [5.]
    monkeypatch.setattr("voice.voice_service.monotonic", lambda: clock[0])
    q = CommandQueue()
    service = VoiceService(q)
    service.process("open chest", False, 7.)
    with pytest.raises(Empty):
        q.get(.01)
    clock[0] += .4
    service.process("open chest", False, 7.)
    assert q.get(.1).action == "open_chest"
    service.process("open chest", True, 7.)
    with pytest.raises(Empty):
        q.get(.01)


@pytest.mark.parametrize("text",["", "[unk]", "[unk] [unk]"])
def test_noise_final_produces_no_events(text, monkeypatch):
    service = VoiceService(CommandQueue())
    monkeypatch.setattr(service, "_event", lambda *a, **kw: pytest.fail("Noise emitted an event"))
    service.process(text, True, monotonic())
    with pytest.raises(Empty):
        service.queue.get(0)


def test_aligned_location_grace_and_later_final(monkeypatch):
    clock = [10.15]
    monkeypatch.setattr("voice.voice_service.monotonic", lambda: clock[0])
    service = VoiceService(CommandQueue())
    words = [{"word":"fireball","end":.6},{"word":"left","end":1.}]
    service.process("fireball left", False, 10., words=words)
    with pytest.raises(Empty):
        service.queue.get(0)
    clock[0] = 10.2
    service.process("fireball left", False, 10., words=words)
    cmd = service.queue.get(0)
    assert cmd.timestamp == 10. and cmd.location == "left_bridge"
    service.process("fireball left bridge", True, 10.5)
    with pytest.raises(Empty):
        service.queue.get(0)


def test_missing_device_without_crash():
    class Missing:
        def start(self):
            raise OSError("No input device")
        def close(self):
            pass
    s = VoiceService(CommandQueue(), mic_factory=Missing, recognizer_factory=object)
    assert not s.start() and not s.listening and "No input device" in s.error
    s.stop()


def test_enrollment_and_trust():
    profile = enroll([[1., .01 * i] for i in range(6)])
    assert profile["threshold"] == .75
    clock = [10.]
    gate = SpeakerCheck(profile, lambda: clock[0])
    q = CommandQueue()
    v = VoiceService(q, speaker=gate)
    v.process("hog mid", False, 10)
    v.process("hog mid", True, 10, spk=[-1, 0])
    with pytest.raises(Empty):
        q.get(.01)
    v.process("hog mid", True, 11, spk=[1, 0])
    assert q.get(.1).card == "hog_rider" and gate.trusted
    v.process("valk middle", False, 12)
    assert q.get(.1).card == "valkyrie"
    v.process("valk middle", True, 12, spk=None)
    assert not gate.trusted
    v.process("stop", False, 13)
    assert q.paused
    v.process("stop", True, 14)
    v.process("resume", True, 15, spk=[-1, 0])
    assert q.paused
    v.process("resume", True, 16, spk=[1, 0])
    assert not q.paused
    clock[0] += 15
    assert not gate.trusted


def test_microphone_drops_oldest():
    from types import SimpleNamespace
    mic = Microphone(capacity=2)
    for i in range(3):
        mic._capture(bytes([i]), 800, SimpleNamespace(inputBufferAdcTime=1., currentTime=1.05),
                     SimpleNamespace(input_overflow=False))
    assert [mic.read().sequence, mic.read().sequence] == [2, 3]
