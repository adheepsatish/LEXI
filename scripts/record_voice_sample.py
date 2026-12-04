"""Record a labelled offline speech fixture from the selected local microphone."""
import argparse
import json
from pathlib import Path
import wave


def record(path, seconds, device=None):
    import sounddevice as sd
    if not 0 < seconds <= 60:
        raise ValueError("Duration must be between zero and sixty seconds")
    samples = sd.rec(round(seconds * 16000), samplerate=16000, channels=1, dtype="int16", device=device)
    sd.wait()
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as writer:
        writer.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
        writer.writeframes(samples.astype("<i2").tobytes())


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("wav", type=Path)
    cli.add_argument("--text", required=True, help="exact expected utterance")
    cli.add_argument("--seconds", type=float, default=4)
    cli.add_argument("--device", type=int)
    args = cli.parse_args()
    metadata = args.wav.with_suffix(".json")
    if args.wav.exists() or metadata.exists():
        cli.error("Choose a new filename")
    print(f"Recording {args.seconds:g} seconds. Say: {args.text}", flush=True)
    record(args.wav, args.seconds, args.device)
    metadata.write_text(json.dumps({"text": args.text, "source": "microphone"}, indent=2), encoding="utf-8")
