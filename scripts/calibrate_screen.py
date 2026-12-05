"""Capture machine-specific reference crops and coordinates. Sends no input to Android."""
from __future__ import annotations

import argparse
import base64
import json
import re
import subprocess
import sys
from dataclasses import asdict
from pathlib import Path
from time import monotonic, sleep
from uuid import uuid4

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from config import DATA_DIR, ROOT
from core.game_state import GameStateStore
from vision.elixir_detector import ElixirDetector
from vision.match_detector import MatchDetector
from vision.screen_capture import Bounds, CalibrationError, ScreenCapture, crop, window_bounds
from vision.vision_service import VisionService


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def phone_geometry(serial):
    def adb(*args):
        return subprocess.run(["adb", "-s", serial, "shell", *args], check=True,
                              capture_output=True, text=True, timeout=5).stdout
    size = re.findall(r"(?:Physical|Override) size:\s*(\d+)x(\d+)", adb("wm", "size"))
    orientation = re.search(r"SurfaceOrientation:\s*([0-3])\b", adb("dumpsys", "input"))
    if not size or not orientation:
        raise CalibrationError("Cannot determine active device size and orientation from ADB")
    return list(map(int, size[-1])), int(orientation[1])


class Picker:
    """Use Tk and the already captured PNG, with no OpenCV GUI dependency."""
    def __init__(self, frame):
        import tkinter as tk
        self.tk = tk
        self.root = tk.Tk()
        self.root.title("LEXI calibration")
        self.hint = tk.Label(self.root, padx=8, pady=8)
        self.hint.pack()
        h, w = frame.shape[:2]
        scale = min(1., (self.root.winfo_screenwidth()-60)/w, (self.root.winfo_screenheight()-140)/h)
        self.w, self.h = max(1, round(w*scale)), max(1, round(h*scale))
        png = cv2.imencode(".png", cv2.resize(frame, (self.w, self.h)))[1]
        self.image = tk.PhotoImage(data=base64.b64encode(png).decode())
        self.canvas = tk.Canvas(self.root, width=self.w, height=self.h, highlightthickness=0, cursor="crosshair")
        self.canvas.pack()
        self.canvas.create_image(0, 0, image=self.image, anchor="nw")
        self.result = tk.IntVar()
        self.point = None
        self.canvas.bind("<Button-1>", self._click)
        self.root.protocol("WM_DELETE_WINDOW", self._cancel)
        self.root.bind("<Escape>", self._cancel)

    def _click(self, event):
        self.point = [min(1, max(0, event.x / self.w)), min(1, max(0, event.y / self.h))]
        self.result.set(self.result.get() + 1)

    def _cancel(self, *unused):
        self.point = None
        self.result.set(self.result.get() + 1)

    def select(self, label):
        self.hint.configure(text=label)
        self.root.wait_variable(self.result)
        if self.point is None:
            raise CalibrationError("Calibration cancelled")
        return self.point

    def rectangle(self, label):
        x1, y1 = self.select(f"{label} — top left")
        x2, y2 = self.select(f"{label} — bottom right")
        if x2 <= x1 or y2 <= y1:
            raise CalibrationError(f"Invalid {label} rectangle")
        return [x1, y1, x2, y2]


def sample(frame, x, y):
    h, w = frame.shape[:2]
    px, py = min(w-1, int(x*w)), min(h-1, int(y*h))
    patch = frame[max(0,py-1):py+2, max(0,px-1):px+2]
    return np.median(patch.reshape(-1, 3), axis=0).astype(int).tolist()


def save_crop(path, patch):
    path.parent.mkdir(exist_ok=True, parents=True)
    if not cv2.imwrite(str(path), patch):
        raise OSError(f"Failed writing {path}")


def configure(args):
    path = args.file
    if args.command == "inspect":
        service = VisionService.from_file(GameStateStore(), path)
        try:
            if args.frame is None:
                print("Focus the calibrated mirror. Capturing in three seconds.", flush=True)
                sleep(3)
                frame = service.capture.grab()
            else:
                frame = cv2.imread(str(args.frame), cv2.IMREAD_COLOR)
                if frame is None:
                    raise CalibrationError(f"Cannot load recorded frame {args.frame}")
                bounds = service.capture.content
                if frame.shape[:2] != (bounds.height, bounds.width):
                    raise CalibrationError("Recorded frame dimensions must match the calibrated content")
            start = monotonic()
            screen, state = service.reader.read(frame, start)
            print(json.dumps(dict(screen=screen, state=asdict(state),
                                  detector_ms=round((monotonic() - start)*1000, 2),
                                  source="recorded frame" if args.frame else "live mirror"), indent=2))
        finally:
            service.capture.close()
        return
    if args.command == "init":
        size, orient = phone_geometry(args.serial)
        title = args.title
        geometry = window_bounds(title)
        session = uuid4().hex[:12]
        vision = {"window_title": title, "window_bounds": asdict(geometry),
                  "template_dir": f"{session}/card_templates",
                  "reference_dir": f"{session}/screen_templates", "screen_regions": {}}
        document = dict(serial=args.serial, natural_size=size, orientation=orient, vision=vision,
                        ui_buttons=read_json(DATA_DIR / "ui_buttons.json"))
    else:
        document = read_json(path)
        size, orient = phone_geometry(document["serial"])
        if (size, orient) != (document["natural_size"], document["orientation"]):
            raise CalibrationError("Phone geometry changed. Run init again.")
        vision = document["vision"]
        title, geometry = vision["window_title"], Bounds(**vision["window_bounds"])
    capture = ScreenCapture(title, geometry, size, orient)
    try:
        print(f"Bring {title!r} to the foreground. Capturing in three seconds.", flush=True)
        sleep(3)
        frame = capture.grab()
    finally:
        capture.close()
    path.parent.mkdir(exist_ok=True, parents=True)
    if args.command == "card":
        patch = crop(frame, vision["hand_regions"][args.slot-1])
        save_crop(path.parent / vision["template_dir"] / args.name / f"{args.variant}.png", patch)
        print(f"Saved {args.name} {args.variant} from slot {args.slot}.")
        return
    picker = Picker(frame)
    try:
        if args.command == "init":
            document["arena_rect"] = picker.rectangle("Playable arena")
            regions = [picker.rectangle(f"Stable card art inside slot {i} (exclude overlays)") for i in range(1, 5)]
            vision["hand_regions"] = regions
            document["slots"] = [[(left + right) / 2, (top + bottom) / 2] for left, top, right, bottom in regions]
            vision["elixir_region"] = picker.rectangle("Ten elixir segments, excluding border")
            for key, prompt in [("filled_bgr", "Click a filled elixir segment"),
                                ("empty_bgr", "Click an empty elixir segment")]:
                vision[key] = sample(frame, *picker.select(prompt))
            ElixirDetector(vision["elixir_region"], vision["filled_bgr"], vision["empty_bgr"])
        elif args.command == "screen":
            region = picker.rectangle(f"Distinctive, static {args.name} screen anchor")
            patch = crop(frame, region)
            if np.std(cv2.cvtColor(patch, cv2.COLOR_BGR2GRAY)) < 10:
                raise CalibrationError("Select an anchor with a distinctive pattern")
            save_crop(path.parent / vision["reference_dir"] / f"{args.name}.png", patch)
            vision["screen_regions"][args.name] = region
        else:
            buttons = document["ui_buttons"]
            defaults = read_json(DATA_DIR / "ui_buttons.json")
            numbered = isinstance(defaults[args.name], list)
            optional = read_json(DATA_DIR / "ui_actions.json")[args.name]["number"] == "optional"
            if numbered and not (args.number is None and optional) and (
                    args.number is None or not 1 <= args.number <= len(defaults[args.name])):
                raise CalibrationError(f"Choose a button number from 1 to {len(defaults[args.name])}")
            if not numbered and args.number is not None:
                raise CalibrationError("This button has no number")
            point = picker.select(f"Tap location for {args.name}")
            if optional:
                prior = buttons[args.name]
                if isinstance(prior, list):
                    prior = {str(i): p for i, p in enumerate(prior, 1)}
                prior["default" if args.number is None else str(args.number)] = point
                buttons[args.name] = prior
            elif numbered:
                buttons[args.name][args.number-1] = point
            else:
                buttons[args.name] = point
    finally:
        picker.root.destroy()
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(document, indent=2), encoding="utf-8")
    temp.replace(path)
    print(f"Saved {path}.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--file", type=Path, default=ROOT / "calibration" / "phone.json")
    subs = parser.add_subparsers(dest="command", required=True)
    inspect = subs.add_parser("inspect", help="Read one saved content frame or live mirror without sending input")
    inspect.add_argument("--frame", type=Path, help="Previously recorded mirror content PNG")
    init = subs.add_parser("init", help="Start or replace geometry while a match has partially filled elixir")
    init.add_argument("--serial", required=True)
    init.add_argument("--title", default="LEXI Mirror", help="Exact scrcpy window title")
    screen = subs.add_parser("screen")
    screen.add_argument("name", choices=sorted(MatchDetector.screens))
    card = subs.add_parser("card")
    card.add_argument("name", choices=read_json(DATA_DIR / "deck.json"))
    card.add_argument("slot", type=int, choices=range(1,5))
    card.add_argument("variant", choices=["normal","dimmed"])
    button = subs.add_parser("button")
    button.add_argument("name", choices=read_json(DATA_DIR / "ui_buttons.json"))
    button.add_argument("number", type=int, nargs="?")
    try:
        configure(parser.parse_args())
    except (OSError, ValueError, RuntimeError, KeyError, subprocess.SubprocessError, ImportError) as exc:
        parser.exit(2, f"Calibration failed: {exc}\n")


if __name__ == "__main__":
    main()
