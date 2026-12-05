"""Explicit, one-time online model installation. Runtime never downloads models."""
import argparse
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parents[1]
SPEECH = "vosk-model-small-en-us-0.15"
SPEAKER = "vosk-model-spk-0.4"


def download(name, models):
    target = models / name
    marker = "am/final.mdl" if name == SPEECH else "final.ext.raw"
    if (target / marker).is_file():
        print(f"Already installed: {target}")
        return
    if target.exists():
        raise ValueError(f"Incomplete installation at {target}; move it aside and retry")
    models.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=models) as temp:
        folder = Path(temp)
        archive = folder / "model.zip"
        url = f"https://alphacephei.com/vosk/models/{name}.zip"
        print(f"Downloading {url}")
        # The URL is a fixed https:// constant, never user input (bandit B310 is a false positive).
        with urllib.request.urlopen(url, timeout=90) as source, archive.open("wb") as output:  # noqa: S310  # nosec B310
            shutil.copyfileobj(source, output)
        with zipfile.ZipFile(archive) as z:
            for info in z.infolist():
                dest = (folder / info.filename).resolve()
                if not dest.is_relative_to(folder / name):
                    raise ValueError("Unexpected model archive layout")
            z.extractall(folder)
        extracted = folder / name
        if not (extracted / marker).is_file():
            raise ValueError("Archive lacks required model file")
        extracted.rename(target)
    print(f"Installed {target}")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--speaker", action="store_true", help="also install the speaker model")
    args = cli.parse_args()
    download(SPEECH, ROOT / "models")
    if args.speaker:
        download(SPEAKER, ROOT / "models")
