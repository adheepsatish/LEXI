import json
from dataclasses import asdict
from pathlib import Path
from threading import Event, get_ident
from time import monotonic
from types import SimpleNamespace

import cv2
import numpy as np
import pytest

from config import DATA_DIR, ROOT
from core.game_state import GameStateStore
from core.schemas import Card, GameState
from scripts.calibrate_screen import configure
from vision.card_detector import CardDetector
from vision.elixir_detector import ElixirDetector
from vision.match_detector import MatchDetector
from vision.screen_capture import Bounds, CalibrationError, ScreenCapture, content_bounds, crop
from vision.vision_service import FrameReader, MockVisionService, VisionService

FIXTURE = Path(__file__).parent / "fixtures" / "vision"
PROFILE = json.loads((FIXTURE / "profile.json").read_text())
DECK = json.loads((DATA_DIR / "deck.json").read_text())
CARDS = json.loads((DATA_DIR / "cards.json").read_text())
TEMPLATES = ROOT / "assets" / "card_templates"


def image(name):
    return cv2.imread(str(FIXTURE / f"{name}.png"))


@pytest.fixture
def reader():
    return FrameReader(CardDetector(PROFILE["hand_regions"], TEMPLATES, {c: CARDS[c]["cost"] for c in DECK}),
                       ElixirDetector(PROFILE["elixir_region"], PROFILE["filled_bgr"], PROFILE["empty_bgr"]),
                       MatchDetector(PROFILE["screen_regions"], FIXTURE / "anchors"))


@pytest.mark.parametrize("screen", ["match", "lobby", "results", "unknown"])
def test_recorded_synthetic_frames(reader, screen):
    frame = image(screen) if screen != "unknown" else np.full_like(image("match"), 24)
    name, state = reader.read(frame, 12.)
    assert name == screen and state.timestamp == 12.
    assert state.match_active == (screen == "match")
    if state.match_active:
        assert state.hand == [Card(c,i,CARDS[c]["cost"]) for i,c in enumerate(DECK[:4], 1)]
        assert state.elixir == 6
    else:
        assert state.hand == [] and state.elixir is None


@pytest.mark.parametrize("card", DECK)
@pytest.mark.parametrize("variant", ["normal","dimmed"])
def test_all_templates(card, variant, reader):
    frame = image("match")
    roi = crop(frame, PROFILE["hand_regions"][1])
    source = cv2.imread(str(TEMPLATES/card/f"{variant}.png"))
    roi[:] = cv2.resize(source, (roi.shape[1],roi.shape[0]), interpolation=cv2.INTER_AREA)
    assert reader.cards.read(frame)[1] == Card(card,2,CARDS[card]["cost"])


def test_unknown_card_and_colors(reader):
    frame = image("match")
    crop(frame, PROFILE["hand_regions"][1])[:] = 0
    crop(frame, PROFILE["elixir_region"])[:] = (250,250,250)
    _, state = reader.read(frame, 15.)
    assert [c.slot for c in state.hand] == [1,3,4]
    assert state.elixir is None


@pytest.mark.parametrize("amount", range(11))
def test_bar_segments(reader, amount):
    frame = image("match")
    bar = crop(frame, PROFILE["elixir_region"])
    bar[:] = PROFILE["empty_bgr"]
    bar[:,:amount*18] = PROFILE["filled_bgr"]
    assert reader.elixir.read(frame) == amount


def test_bar_rejects_holes(reader):
    frame = image("match")
    bar = crop(frame, PROFILE["elixir_region"])
    bar[:,18:36] = PROFILE["empty_bgr"]
    assert reader.elixir.read(frame) is None


class Grabber:
    def __init__(self):
        self.seen = None
        self.closed = False

    def grab(self, region):
        self.seen = region
        return np.zeros((region["height"],region["width"],4), np.uint8)

    def close(self):
        self.closed = True


def test_mss_crop_and_sticky_geometry_invalidation():
    window = Bounds(-640,80,640,480)
    current = [window]
    fake = Grabber()
    capture = ScreenCapture("mirror", window, [1080,1920],0,lambda title: current[0],lambda: fake,
                            visibility=lambda title, bounds: None)
    assert capture.grab().shape == (480,270,3)
    assert fake.seen == asdict(Bounds(-455,80,270,480))
    current[0] = Bounds(-639,80,640,480)
    with pytest.raises(CalibrationError, match="moved"):
        capture.grab()
    current[0] = window
    with pytest.raises(CalibrationError):
        capture.grab()
    capture.close()
    assert fake.closed
    assert content_bounds(window,[1080,1920],1) == Bounds(-640,140,640,360)


def test_mock_worker_and_failure_invalidation(reader):
    store = GameStateStore()
    initial = GameState([Card("fireball",1,4)],8,True,monotonic())
    store.update(initial)
    mock = MockVisionService(store)
    mock.start()
    try:
        newer = store.wait_after(initial.timestamp, 1.)
        assert newer.hand == initial.hand and newer.elixir == 8
    finally:
        mock.stop()
    called = Event()
    class Broken:
        owner = None
        def grab(self):
            self.owner = get_ident()
            called.set()
            raise RuntimeError("Mirror disconnected")
        def close(self):
            assert self.owner == get_ident()
    broken = Broken()
    service = VisionService(store, broken, reader)
    service.start()
    try:
        assert called.wait(1.)
        assert store.wait_after(newer.timestamp, 1.).elixir is None
        assert service.screen == "unknown" and service.error == "Mirror disconnected"
    finally:
        service.stop()
    assert broken.owner != get_ident()


def test_from_calibration(tmp_path, capsys):
    data = {"serial":"example","natural_size":[200,320],"orientation":0,
            "vision": dict(PROFILE, window_title="mirror",window_bounds=asdict(Bounds(20,30,200,320)),
                           template_dir=str(TEMPLATES), reference_dir=str(FIXTURE / "anchors"))}
    path = tmp_path/"calibration.json"
    path.write_text(json.dumps(data))
    store = GameStateStore()
    service = VisionService.from_file(store,path)
    service.capture.grab = lambda: image("match")
    service.tick(monotonic())
    assert store.latest().elixir == 6
    configure(SimpleNamespace(file=path, command="inspect", frame=FIXTURE / "match.png"))
    report = json.loads(capsys.readouterr().out)
    assert report["source"] == "recorded frame"
    assert report["screen"] == "match" and report["state"]["elixir"] == 6
    assert report["detector_ms"] >= 0


def test_occlusion_between_geometry_checks_discards_frame():
    checks = []
    def visibility(title, bounds):
        checks.append(bounds)
        if len(checks) == 2:
            raise CalibrationError("Mirror obscured")
    window = Bounds(0,0,90,160)
    grabber = Grabber()
    source = ScreenCapture("mirror", window, [900,1600], 0, lambda title: window,
                           lambda: grabber, visibility)
    with pytest.raises(CalibrationError, match="obscured"):
        source.grab()
    assert grabber.seen == asdict(window) and len(checks) == 2
    source.close()
