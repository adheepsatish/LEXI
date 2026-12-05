"""Live audio worker and streaming command router."""
import argparse
from collections import deque
from contextlib import suppress
from dataclasses import asdict, replace
import logging
import os
import numpy as np
from threading import Condition, Event, Lock, Thread
from time import monotonic
from uuid import uuid4

from controller.command_queue import CommandQueue
from core.schemas import UiCommand
from voice.microphone import Microphone
from voice.parser import Parser
from voice.recognizer import Recognizer, check_vocabulary
from voice.speaker import SpeakerCheck

log = logging.getLogger(__name__)


class VoiceService:
    def __init__(self, queue, on_transcript=None, on_control=None, on_metric=None,
                 on_event=None, on_ui_command=None, *, parser=None, mic_factory=Microphone,
                 recognizer_factory=None, speaker=None):
        self.queue = queue
        self.parser = parser or Parser()
        self.mic_factory = mic_factory
        self.recognizer_factory = recognizer_factory
        self.speaker = speaker
        self.on_ui_command = on_ui_command or queue.submit
        self.on_control = on_control or (lambda action: getattr(queue, action)())
        self.on_transcript, self.on_metric, self.on_event = on_transcript, on_metric, on_event
        self.error = None
        self.listening = False
        self.levels = ()
        self._run_lock = Lock()
        self._thread = None
        self._ready = Event()
        self._stop = Event()
        self._notices = deque(maxlen=256)
        self._notice_ready = Condition()
        self._viewer = None
        self._reset()

    def _reset(self):
        self.batch = uuid4().hex
        self.last_position = -1
        self.last_command = None
        self.control_fired = None
        self.optional = None
        self.last_transcript = None

    def _safe(self, fn, *args):
        try:
            return fn(*args)
        except Exception:
            log.exception("Voice callback failed")
            return False

    def _notify(self, fn, *args):
        if fn is None:
            return
        with self._notice_ready:
            self._notices.append((fn, args))
            if self._viewer is None or not self._viewer.is_alive():
                self._viewer = Thread(target=self._deliver, daemon=True, name="lexi-voice-events")
                self._viewer.start()
            self._notice_ready.notify()

    def _deliver(self):
        while True:
            with self._notice_ready:
                if not self._notice_ready.wait_for(lambda: self._notices, timeout=1):
                    self._viewer = None
                    return
                fn, args = self._notices.popleft()
            self._safe(fn, *args)

    def _event(self, kind, **fields):
        self._notify(self.on_event, {"type": kind, **fields})

    def process(self, text, final, timestamp, confidence=None, spk=None, words=None, timing_source=None,
                align_last_word=None):
        clean = " ".join(text.replace("[unk]", "").split())
        if final and not clean:
            if self.speaker and text.strip():
                self.speaker.verify(spk)
            self._reset()
            return
        if (clean, final) != self.last_transcript and clean:
            self._event("transcript", text=clean, final=final, partial=not final)
            self._notify(self.on_transcript, clean, final)
            self.last_transcript = (clean, final)
        verified = self.speaker is None
        if self.speaker:
            if final and text.strip():
                verified = self.speaker.verify(spk)
            elif not final:
                verified = self.speaker.trusted
        result = self.parser.parse(text, timestamp, confidence, final)
        if result.control:
            if result.control == "pause" or (verified and (not self.speaker or final)):
                if self.control_fired != "pause" and result.control != self.control_fired:
                    if self._safe(self.on_control, result.control) is False and result.control == "pause":
                        self.queue.pause()
                    self._event("control", action=result.control)
                    self.control_fired = result.control
            elif final:
                self._event("rejected", text=clean, reason="Speaker verification failed")
        elif not self.control_fired and verified:
            # An optional number gets a short grace period in a stable partial.
            if not final:
                complete = self.parser.parse(text, timestamp, confidence)
                if complete.commands:
                    tail = complete.commands[-1]
                    pos = complete.positions[-1]
                    if (isinstance(tail, UiCommand) and tail.number is None and pos not in result.positions
                            and self.parser.actions[tail.action]["number"] == "optional"):
                        key = (text, pos)
                        if self.optional is None or key != self.optional[0]:
                            self.optional = (key, monotonic(), tail)
                        elif monotonic() - self.optional[1] >= .35:
                            result.commands.append(self.optional[2])
                            result.positions.append(pos)
                    elif not isinstance(tail, UiCommand) and pos not in result.positions and pos > self.last_position:
                        end = timestamp if words else (align_last_word(text.split()[-1]) if align_last_word else None)
                        if end is not None and monotonic() - end >= .16:
                            result.commands.append(replace(tail, timestamp=end))
                            result.positions.append(pos)
                            timing_source = "word_end"
                    else:
                        self.optional = None
            endings = []
            if words:
                origin = timestamp - words[-1]["end"]
                clause = []
                for word in words:
                    if word["word"] in self.parser.separators:
                        if clause:
                            endings.append(origin + clause[-1]["end"])
                            clause.clear()
                    else:
                        clause.append(word)
                if clause:
                    endings.append(origin + clause[-1]["end"])
            choices = list(zip(result.positions, result.commands, strict=True))
            # A Vosk revision can insert an earlier clause. Realign the last
            # committed action before accepting the suffix of this hypothesis.
            def signature(cmd):
                return (cmd.action, cmd.number) if isinstance(cmd, UiCommand) else (cmd.card, cmd.location)

            if self.last_command is not None:
                for pos, cmd in choices:
                    if pos >= self.last_position and signature(cmd) == self.last_command:
                        self.last_position = pos
                        break
            for pos, parsed in choices:
                if pos <= self.last_position:
                    continue
                cmd = replace(parsed, timestamp=endings[pos]) if pos < len(endings) else parsed
                self.last_position = pos
                self.last_command = signature(cmd)
                ui = isinstance(cmd, UiCommand)
                accepted = self._safe(self.on_ui_command if ui else self.queue.submit, cmd)
                self._event("ui_command" if ui else "command", **asdict(cmd), batch=self.batch,
                            order=pos, speech_end_s=cmd.timestamp, accepted=bool(accepted),
                            timing_source=timing_source or ("word_end" if words else "audio_block_end"))
                self._notify(self.on_metric, {"name": "voice_handoff_ms",
                            "value": max(0, (monotonic() - cmd.timestamp) * 1000)})
            if final and text.strip():
                for raw, reason in result.rejected:
                    self._event("rejected", text=raw.replace("[unk]", "").strip(), reason=reason)
        elif final and not verified and clean:
            self._event("rejected", text=clean, reason="Speaker verification failed")
        if final:
            self._reset()

    def start(self):
        with self._run_lock:
            if self._thread and self._thread.is_alive():
                return self.listening
            self.error = None
            self._ready.clear()
            self._stop.clear()
            self._reset()
            self._thread = Thread(target=self._run, name="lexi-voice", daemon=True)
            self._thread.start()
            self._ready.wait()
            return self.error is None

    def _run(self):
        mic = None
        try:
            if self.speaker is None and os.getenv("LEXI_SPEAKER") == "1":
                self.speaker = SpeakerCheck()
            if self.speaker:
                self.speaker.until = 0
            factory = self.recognizer_factory or (lambda: Recognizer(self.parser, speaker=bool(self.speaker)))
            recognizer = factory()
            mic = self.mic_factory()
            mic.start()
            self.listening = True
            self._ready.set()
            previous = None
            while not self._stop.is_set():
                block = mic.read(.1)
                if block is None:
                    continue
                if previous is not None and block.sequence != previous + 1:
                    recognizer.reset()
                    self._reset()
                    if self.speaker:
                        self.speaker.until = 0
                    self._event("rejected", text="", reason="Audio overrun; incomplete utterance discarded")
                previous = block.sequence
                samples = np.frombuffer(block.data, dtype=np.int16).astype(np.float32)
                level = float(np.sqrt(np.mean(samples * samples))) / 32768 if samples.size else 0.
                self.levels = (*self.levels[-30:], round(level, 4))
                self.process(**recognizer.feed(block), align_last_word=getattr(recognizer, "align_last_word", None))
        except Exception as exc:
            self.error = str(exc) or type(exc).__name__
            self._event("error", message=self.error)
        finally:
            self.listening = False
            self.levels = ()
            try:
                if mic:
                    mic.close()
            except Exception as exc:
                self.error = str(exc) or type(exc).__name__
                self._event("error", message=self.error)
            finally:
                self._ready.set()

    def stop(self):
        with self._run_lock:
            self._stop.set()
            if self._thread:
                self._thread.join()


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument("--list-devices", action="store_true")
    cli.add_argument("--check-vocab", action="store_true")
    cli.add_argument("--device", type=int)
    args = cli.parse_args()
    try:
        if args.list_devices:
            import sounddevice
            print(sounddevice.query_devices())
            return 0
        if args.check_vocab:
            missing = check_vocabulary()
            print("Missing words: " + ", ".join(missing) if missing else
                  f"Verified {len(Parser().vocabulary)} grammar tokens against Vosk.")
            return int(bool(missing))
        queue = CommandQueue()
        service = VoiceService(queue, on_event=print, mic_factory=lambda: Microphone(args.device))
        if not service.start():
            raise RuntimeError(service.error)
        print("Listening offline. Press Ctrl+C to stop.")
        try:
            while service.listening:
                # Standalone voice diagnostic consumes commands without device input.
                from queue import Empty
                with suppress(Empty):
                    queue.get(timeout=.25)
        except KeyboardInterrupt:
            pass
        finally:
            service.stop()
        if service.error:
            raise RuntimeError(service.error)
        return 0
    except (RuntimeError, OSError, ImportError) as exc:
        print(exc)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
