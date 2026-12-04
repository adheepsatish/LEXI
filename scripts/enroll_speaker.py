"""Enroll the local player with six prompted recordings. Stores only a voiceprint."""
import argparse
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

if __package__ in ("", None):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.record_voice_sample import record
from scripts.replay_voice import replay
from voice.speaker import PROFILE, enroll

PHRASES = [
    "Please play fireball on the right tower and then hog rider at the left bridge",
    "Drop the valkyrie in the middle and then put the cannon behind the king tower",
    "Open chest one and then open settings and select deck two",
    "Please play musketeer behind the left tower and skeletons at the right bridge",
    "Play the ice spirit on the left bridge and then play the log in the middle",
    "Start a friendly battle and then please deploy the cannon behind the right tower",
]


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--device", type=int)
    cli.add_argument("--output", type=Path, default=Path(os.environ.get("LEXI_SPEAKER_PROFILE", PROFILE)))
    args = cli.parse_args()
    samples = []
    with TemporaryDirectory() as tmp:
        clip = Path(tmp) / "sample.wav"
        for phrase in PHRASES:
            input(f"Press Enter and say: {phrase}\n")
            record(clip, 8, args.device)
            segments = [r for r in replay(clip, speaker=True) if r["spk"]]
            if not segments:
                cli.exit(1, "Too little voiced audio. Try again, speaking continuously.\n")
            samples.append(max(segments, key=lambda r: len(r["words"]))["spk"])
    profile = enroll(samples)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(profile), encoding="utf-8")
    print(f"Enrolled six samples. Similarity threshold {profile['threshold']:.2f}")
