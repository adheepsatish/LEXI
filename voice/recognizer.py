"""Offline recognition. All model constructors receive explicit filesystem paths."""
import json
from collections import deque
import os
from pathlib import Path
import re
import subprocess
import sys

from voice.parser import Parser

ROOT = Path(__file__).resolve().parents[1]
MODEL = ROOT / "models/vosk-model-small-en-us-0.15"
SPK_MODEL = ROOT / "models/vosk-model-spk-0.4"


class Recognizer:
    def __init__(self, parser=None, model_path=None, speaker=False):
        path = Path(model_path or os.environ.get("LEXI_MODEL", MODEL))
        if not (path / "am/final.mdl").is_file():
            raise RuntimeError(f"Missing Vosk speech model at {path}. Run python scripts/download_models.py")
        import vosk
        self.model = vosk.Model(str(path))
        self.grammar = json.dumps((parser or Parser()).vocabulary)
        self.speaker_model = None
        if speaker:
            path = Path(os.environ.get("LEXI_SPEAKER_MODEL", SPK_MODEL))
            if not path.is_dir():
                raise RuntimeError("Missing speaker model. Run python scripts/download_models.py --speaker")
            self.speaker_model = vosk.SpkModel(str(path))
        self.reset()

    def reset(self):
        import vosk
        self.decoder = vosk.KaldiRecognizer(self.model, 16000, self.grammar)
        self.decoder.SetWords(True)
        # Enabling partial word alignments suppresses recent hypotheses until their
        # alignments stabilize. Use ordinary partials for immediate commands, then
        # take accurate word endpoints from Vosk's final result.
        self.decoder.SetPartialWords(False)
        if self.speaker_model is not None:
            self.decoder.SetSpkModel(self.speaker_model)
        self.frames = 0
        self.origin = None
        self.recent_audio = deque(maxlen=40)  # Two seconds of 50 ms microphone blocks.
        self.alignment = None

    def align_last_word(self, word):
        """Get a word endpoint without finalizing or delaying the streaming decoder."""
        import vosk
        end = self.recent_audio[-1].end_s
        if self.alignment and self.alignment[0] == word and end - self.alignment[1] < .09:
            return self.alignment[2]
        pcm = b"".join(block.data for block in self.recent_audio)
        probe = vosk.KaldiRecognizer(self.model, 16000, self.grammar)
        probe.SetWords(True)
        probe.AcceptWaveform(pcm)
        words = json.loads(probe.FinalResult()).get("result", [])
        aligned = None
        if words and words[-1]["word"] == word:
            aligned = end - len(pcm) / 32000 + words[-1]["end"]
        self.alignment = word, end, aligned
        return aligned

    def feed(self, block):
        self.recent_audio.append(block)
        self.frames += len(block.data) // 2
        # Keep timestamps on the clock of captured audio, even if decoding lags.
        self.origin = block.end_s - self.frames / 16000
        final = bool(self.decoder.AcceptWaveform(block.data))
        if final:
            self.recent_audio.clear()
            self.alignment = None
        payload = json.loads(self.decoder.Result() if final else self.decoder.PartialResult())
        return self._result(payload, final, block.end_s)

    def _result(self, payload, final, fallback):
        words = payload.get("result" if final else "partial_result", [])
        return dict(text=payload.get("text" if final else "partial", ""), final=final,
                    timing_source="word_end" if words else "audio_block_end",
                    timestamp=self.origin + words[-1]["end"] if words else fallback,
                    confidence=min((w["conf"] for w in words), default=None),
                    spk=payload.get("spk"), words=words)

    def finish(self, end_s):
        return self._result(json.loads(self.decoder.FinalResult()), True, end_s)


def check_vocabulary():
    # A subprocess captures native C/C++ stderr as well as Python exceptions on Windows and POSIX.
    proc = subprocess.run([sys.executable, "-m", "voice.recognizer", "--probe"],
                          cwd=ROOT, capture_output=True, text=True, errors="replace", timeout=120, check=False)
    if proc.returncode:
        raise RuntimeError(proc.stderr.strip() or "Vosk vocabulary probe failed")
    warnings = [line for line in proc.stderr.splitlines() if "Ignoring word missing in vocabulary" in line]
    return [re.split(r"vocabulary:", line)[-1].strip(" '") for line in warnings]


if __name__ == "__main__" and sys.argv[1:] == ["--probe"]:
    Recognizer()
