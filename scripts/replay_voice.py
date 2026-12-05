"""Decode 16 kHz mono PCM WAV locally without microphone or input dispatch."""
import argparse
from dataclasses import asdict
import json
from pathlib import Path
import sys
from threading import Event
from time import monotonic, sleep
import wave

if __package__ in ("", None):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from voice.microphone import AudioBlock
from voice.parser import Parser
from voice.recognizer import Recognizer


def replay(path, model=None, speaker=False):
    recognizer = Recognizer(model_path=model, speaker=speaker)
    results = []
    with wave.open(str(path), "rb") as audio:
        if (audio.getnchannels(), audio.getsampwidth(), audio.getframerate(), audio.getcomptype()) != (1, 2, 16000, "NONE"):
            raise ValueError("WAV must be 16 kHz mono int16 PCM")
        seq = 0
        while data := audio.readframes(800):
            seq += 1
            event = recognizer.feed(AudioBlock(data, audio.tell() / 16000, seq))
            if event["final"] and event["text"]:
                results.append(event)
        event = recognizer.finish(audio.tell() / 16000)
        if event["text"]:
            results.append(event)
    return results


def benchmark(path, model=None):
    """Pace one deploy through the real worker and controller, with a simulated phone."""
    from api_server import Runtime
    from core.schemas import Command

    aligned = replay(path, model)
    if len(aligned) != 1 or not aligned[0]["words"]:
        raise ValueError("Benchmark needs one speech segment with a Vosk final word alignment")
    reference = aligned[0]
    parsed = Parser().parse(reference["text"])
    if len(parsed.commands) != 1 or not isinstance(parsed.commands[0], Command):
        raise ValueError("Benchmark a single playable deploy, e.g. tests/fixtures/voice/fireball.wav")
    expected = parsed.commands[0]
    with wave.open(str(path), "rb") as wav:
        pcm = wav.readframes(wav.getnframes())
    # Two seconds of silence allow the streaming decoder to close the utterance.
    audio = pcm + bytes(64000)
    drained = Event()

    class PacedWav:
        def start(self):
            self.start_s = monotonic()
            self.offset = 0

        def read(self, timeout):
            data = audio[self.offset:self.offset + 1600]
            if not data:
                drained.set()
                sleep(timeout)
                return None
            self.offset += len(data)
            end_s = self.start_s + self.offset / 32000
            sleep(max(0, end_s - monotonic()))
            return AudioBlock(data, end_s, (self.offset + 1599) // 1600)

        def close(self):
            pass

    source = PacedWav()
    runtime = Runtime()  # No calibration; never constructs a phone executor.
    runtime.voice.mic_factory = lambda: source
    runtime.voice.recognizer_factory = lambda: Recognizer(runtime.parser, model)
    measured = {}
    sent = Event()
    deploy = runtime.executor.deploy

    def measured_deploy(cmd, card, dispatch=None):
        if dispatch is not None:
            return deploy(cmd, card, dispatch)
        entered = monotonic()
        deploy(cmd, card)
        if not sent.is_set():
            measured.update(card=cmd.card, location=cmd.location, dispatch_s=entered)
            sent.set()

    runtime.executor.deploy = measured_deploy
    runtime.start()
    try:
        runtime.text("start battle")
        if not runtime.voice.start():
            raise RuntimeError(runtime.voice.error)
        if not sent.wait(len(audio) / 32000 + 2):
            raise RuntimeError(f"No mock dispatch. History: {runtime.snapshot()['history']}")
        if not drained.wait(len(audio) / 32000 + 2):
            raise RuntimeError("Voice stream did not reach its final result")
        if (measured["card"], measured["location"]) != (expected.card, expected.location):
            raise RuntimeError("First dispatched command disagreed with the aligned transcription")
        aligned_end = reference["words"][-1]["end"]
        ms = (measured["dispatch_s"] - source.start_s - aligned_end) * 1000
        command_ids = {h["command_id"] for h in runtime.snapshot()["history"] if h["source"] == "voice"}
        return {"mode": "simulated", "heard": reference["text"], "card": expected.card,
                "command_count": len(command_ids),
                "location": expected.location, "aligned_speech_end_s": aligned_end,
                "speech_end_to_first_mock_dispatch_ms": round(ms, 1),
                "reference": "Vosk final word end on a separate decode of the same WAV",
                "dispatch": "monotonic time entering MockActionExecutor.deploy on the controller worker"}
    finally:
        runtime.stop()


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("wav", type=Path)
    cli.add_argument("--model", type=Path)
    cli.add_argument("--benchmark", action="store_true",
                     help="pace a single deploy through Runtime and measure simulated dispatch")
    args = cli.parse_args()
    if args.benchmark:
        print(json.dumps(benchmark(args.wav, args.model), indent=2))
        raise SystemExit(0)
    parser = Parser()
    for event in replay(args.wav, args.model):
        print(json.dumps({"heard": event["text"], "commands": [asdict(c) for c in
                         parser.parse(event["text"], event["timestamp"], event["confidence"]).commands]}))
