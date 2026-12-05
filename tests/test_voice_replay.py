import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from voice.recognizer import MODEL, Recognizer, check_vocabulary

fixtures = Path(__file__).parent / "fixtures/voice"
requires_model = pytest.mark.skipif(not (Path(os.environ.get("LEXI_MODEL", MODEL)) / "am/final.mdl").is_file(),
                                    reason="Install local Vosk speech model for audio integration tests")


def test_missing_model(tmp_path):
    with pytest.raises(RuntimeError, match="Missing Vosk"):
        Recognizer(model_path=tmp_path)


@requires_model
def test_vocabulary():
    assert check_vocabulary() == []


@requires_model
@pytest.mark.parametrize("fixture", sorted(fixtures.glob("*.json")), ids=lambda p: p.stem)
def test_recorded_replay(fixture):
    expected = json.loads(fixture.read_text())
    proc = subprocess.run([sys.executable, "-m", "scripts.replay_voice", str(fixture.with_suffix(".wav"))],
                          capture_output=True, text=True, timeout=90, check=True)
    events = [json.loads(line) for line in proc.stdout.splitlines()]
    text = " ".join(e["heard"] for e in events)
    assert text == expected["text"]
    commands = [cmd for event in events for cmd in event["commands"]]
    assert len(commands) == 1
    for key in ("card", "location", "action", "number"):
        if key in expected:
            assert commands[0][key] == expected[key]


@requires_model
@pytest.mark.parametrize("clip,location",[("fireball","right_bridge"),("fireball_left","left_bridge")])
def test_simulated_runtime_benchmark(clip, location):
    result = subprocess.run([sys.executable, "-m", "scripts.replay_voice",
                             str(fixtures / f"{clip}.wav"), "--benchmark"],
                            check=True, capture_output=True, text=True, timeout=90)
    report = json.loads(result.stdout)
    assert report["mode"] == "simulated"
    assert (report["card"], report["location"]) == ("fireball", location)
    assert report["command_count"] == 1
    if clip == "fireball_left":
        assert report["speech_end_to_first_mock_dispatch_ms"] < 400
    assert report["aligned_speech_end_s"] > 0
    assert isinstance(report["speech_end_to_first_mock_dispatch_ms"], (float, int))
