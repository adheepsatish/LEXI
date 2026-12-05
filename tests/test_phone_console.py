import json
from time import monotonic

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient

from api_server import create_app
from config import ROOT
from controller.adb_executor import AdbExecutor
from vision import phone_preview
from vision.screen_capture import crop

FIXTURE = ROOT / "tests/fixtures/vision"
HEADERS = {"x-lexi-preview": "1"}


def test_read_only_usb_preview_and_explicit_switch(monkeypatch, tmp_path):
    monkeypatch.setattr("api_server.ROOT", tmp_path)
    data = (FIXTURE / "match.png").read_bytes()
    calls = []
    def adb(*args):
        calls.append(args)
        return b"List of devices attached\nabc device model:Test_Phone\n" if args[0]=="devices" else data
    monkeypatch.setattr(phone_preview, "adb_output", adb)
    with TestClient(create_app()) as client:
        assert client.get("/api/phone/devices").json()["devices"][0]["model"] == "Test Phone"
        assert client.get("/api/phone/frame?serial=abc").status_code == 403
        response = client.get("/api/phone/frame?serial=abc", headers=HEADERS)
        assert response.content == data
        assert calls == [("devices", "-l"), ("-s", "abc", "exec-out", "screencap", "-p")]
        assert client.get("/api/state").json()["state"]["mode"] == "mock"
        assert client.post("/api/phone/enable").status_code == 400
        assert client.post("/api/phone/enable",headers={"x-lexi-phone-input":"enable"}).status_code == 409


def test_screen_frames_drive_voice_action_and_verification(monkeypatch,tmp_path):
    profile=json.loads((FIXTURE/"profile.json").read_text())
    doc={"serial":"fixture", "natural_size":[200,320], "orientation":0,
         "slots":[[.1,.9],[.3,.9],[.6,.9],[.85,.9]], "arena_rect":[0,.1,1,.75],
         "vision":dict(profile,window_title="test",window_bounds=dict(left=0,top=0,width=200,height=320),
                       template_dir=str(ROOT/"assets/card_templates"),reference_dir=str(FIXTURE/"anchors"))}
    (tmp_path/"calibration").mkdir()
    (tmp_path/"calibration/phone.json").write_text(json.dumps(doc))
    monkeypatch.setattr("api_server.ROOT", tmp_path)
    frame=cv2.imread(str(FIXTURE/"match.png"))
    frames=[cv2.imencode(".png",frame)[1].tobytes()]
    monkeypatch.setattr(phone_preview,"preview_png",lambda serial: frames[-1])
    monkeypatch.setattr(AdbExecutor,"check_geometry",lambda self: None)
    sends=[]
    def deploy(self,cmd,card,dispatch):
        def apply():
            sends.append((cmd.card,cmd.location,card.slot))
            changed=frame.copy()
            roi=crop(changed,profile["hand_regions"][card.slot-1])
            icon=cv2.imread(str(ROOT/"assets/card_templates/cannon/normal.png"))
            roi[:]=cv2.resize(icon,(roi.shape[1],roi.shape[0]),interpolation=cv2.INTER_AREA)
            frames.append(cv2.imencode(".png",changed)[1].tobytes())
        dispatch(apply)
    monkeypatch.setattr(AdbExecutor,"deploy",deploy)
    with TestClient(create_app()) as client:
        assert client.post("/api/phone/enable",headers={"x-lexi-phone-input":"enable","x-lexi-device":"other"}).status_code==409
        switch=client.post("/api/phone/enable",headers={"x-lexi-phone-input":"enable"})
        assert switch.status_code==200,switch.text
        state=client.get("/api/state").json()["state"]
        assert state["screen"]=="match" and state["elixir"]==6
        image=client.get("/api/phone/frame",headers=HEADERS)
        assert image.headers["content-type"]=="image/jpeg"
        decoded=cv2.imdecode(np.frombuffer(image.content,np.uint8),cv2.IMREAD_COLOR)
        assert decoded.shape==frame.shape
        runtime=client.app.state.runtime
        runtime.voice.process("valk middle",True,monotonic())
        with runtime.changed:
            assert runtime.changed.wait_for(lambda: any(h["status"]=="confirmed" for h in runtime.journal.history),2)
        assert sends==[("valkyrie","middle",1)]
        assert client.post("/api/phone/disable").json()=={"mode":"mock"}
        assert runtime.retired


def test_usb_capture_refuses_rotated_frame(monkeypatch):
    monkeypatch.setattr(phone_preview,"preview_png",lambda _: (FIXTURE/"match.png").read_bytes())
    with pytest.raises(ValueError,match="orientation"):
        phone_preview.UsbCapture(dict(serial="fixture",natural_size=[200,320],orientation=1)).grab()
