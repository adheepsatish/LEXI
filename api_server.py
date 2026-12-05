import asyncio
from contextlib import asynccontextmanager
from dataclasses import asdict
import json
import subprocess
from time import monotonic
import cv2
from pathlib import Path
from threading import Condition, Lock
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Request, WebSocket
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from config import ROOT, DATA_DIR, ControllerConfig
from controller.action_executor import MockActionExecutor
from controller.adb_executor import AdbExecutor
from controller.command_queue import CommandQueue
from controller.controller_service import ControllerService
from controller.coordinate_mapper import PhoneCalibration
from controller.ui_executor import AdbUiExecutor, MockUiExecutor
from core.events import Journal
from core.game_state import GameStateStore
from core.schemas import UiCommand
from vision.vision_service import MockVisionService, VisionService
from vision import phone_preview
from voice.parser import Parser
from voice.voice_service import VoiceService

PUBLIC = ROOT / "frontend/public"
# The dashboard drives a real phone, so it only answers on loopback names. This blocks
# DNS-rebinding pages that would otherwise reach 127.0.0.1 under a foreign Host header.
ALLOWED_HOSTS = ["127.0.0.1", "localhost", "[::1]", "::1", "testserver"]
SECURITY_HEADERS = {
    "Content-Security-Policy": ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
                                "img-src 'self' data: blob:; connect-src 'self'; object-src 'none'; "
                                "base-uri 'none'; frame-ancestors 'none'; form-action 'self'"),
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "X-Frame-Options": "DENY",
    "Permissions-Policy": "camera=(), geolocation=(), microphone=()",
}


def data(name):
    return json.loads((DATA_DIR / f"{name}.json").read_text(encoding="utf-8"))


class Runtime:
    def __init__(self, calibration=None, capture_source="mirror"):
        self.cfg = ControllerConfig()
        self.queue = CommandQueue(self.cfg.queue_capacity)
        self.store = GameStateStore()
        self.journal = Journal()
        self.changed = Condition(self.journal.lock)
        self.parser = Parser()
        self.mic_lock = Lock()
        self.retired = False
        self.deck, self.cards = data("deck"), data("cards")
        self.zones, self.actions = data("arena_map"), data("ui_actions")
        self.mode = "phone" if calibration is not None else "mock"
        if calibration is None:
            self.executor = MockActionExecutor(self.store, self.deck, self.cards)
            self.ui = MockUiExecutor(self.executor)
            self.vision = MockVisionService(self.store, refresh=self.executor.refresh)
        else:
            profile = json.loads(Path(calibration).read_text(encoding="utf-8-sig"))
            self.vision = VisionService.from_file(self.store, calibration)
            if capture_source == "usb":
                self.vision.capture = phone_preview.UsbCapture(profile)
            self.executor = AdbExecutor(PhoneCalibration.from_dict(profile), self.zones)
            self.executor.check_geometry()
            self.ui = AdbUiExecutor(self.executor, data("ui_buttons") | profile.get("ui_buttons", {}))
        self.controller = ControllerService(self.queue, self.store, self.executor, self.ui,
            self.screen, self.cfg, self.cards, self.zones, self.actions, self.record)
        self.voice = VoiceService(self.queue, parser=self.parser, on_control=self.control,
                                  on_event=self.journal.voice, on_ui_command=self.queue.submit)

    def record(self, result):
        with self.changed:
            self.journal.record(result)
            self.changed.notify_all()

    def screen(self):
        return self.executor.screen if self.mode == "mock" else self.vision.screen

    def start(self):
        self.vision.start()
        self.controller.start()

    def stop(self):
        self.retired = True
        self.controller.pause()
        with self.mic_lock:
            self.voice.stop()
        self.controller.stop()
        self.vision.stop()
        if self.mode == "phone":
            self.executor.close()

    def control(self, action):
        if self.retired:
            return {"paused": True}
        if action == "pause":
            self.controller.pause()
        elif action == "resume":
            self.queue.resume()
        return {"paused": self.queue.paused}

    def snapshot(self):
        state = self.store.latest()
        paused = self.queue.paused
        with self.journal.lock:
            return {"state": {"hand": [asdict(c) for c in state.hand], "elixir": state.elixir,
                    "match_active": state.match_active, "paused": paused, "listening": self.voice.listening,
                    "voice_error": self.voice.error, "vision_error": self.vision.error,
                    "mic_levels": list(self.voice.levels),
                    "vision_fresh": monotonic() - state.timestamp <= self.cfg.state_max_age_s,
                    "vision_interval_ms": self.vision.last_interval_ms,
                    "mode": self.mode, "screen": self.screen(), "deck_number": getattr(self.executor, "deck_number", None),
                    "hand_regions": self.vision.reader.cards.regions if self.mode == "phone" else [],
                    "phone_serial": self.executor.calibration.serial if self.mode == "phone" else None,
                    "voice_events": list(self.journal.voice_events)}, "history": list(self.journal.history)}

    def meta(self):
        aliases = data("card_aliases")
        return {"deck": [{"id": name, **self.cards[name], "nicknames": [a for a, n in aliases.items()
                           if n == name and a != self.cards[name]["say"]]} for name in self.deck],
                "locations": [{"id": k, "x": v[0], "y": v[1], "say": k.replace("_", " ")}
                              for k, v in self.zones.items()],
                "ui_actions": [{"id": k, "say": v["aliases"][0], **v} for k, v in self.actions.items()]}

    def text(self, text):
        result = self.parser.parse(text)
        if result.control:
            self.journal.voice({"type": "control", "source": "text", "action": result.control})
            return self.control(result.control)
        if self.queue.paused:
            raise HTTPException(409, "Controller paused")
        if not result.commands:
            raise HTTPException(422, result.reasons)
        with self.queue.lock:
            if not self.queue.submit_batch(result.commands):
                raise HTTPException(409, "Controller paused or queue full")
            with self.journal.lock:
                self.journal.sources.update({cmd.id: "text" for cmd in result.commands})
        ui_ids = {c.id for c in result.commands if isinstance(c, UiCommand)}
        card_ids = [c.id for c in result.commands if not isinstance(c, UiCommand)]
        with self.changed:
            def results():
                return [h for h in self.journal.history if h["command_id"] in ui_ids and h["status"] != "dispatched"]
            if ui_ids:
                self.changed.wait_for(lambda: len(results()) == len(ui_ids), timeout=self.cfg.command_max_age_s + 1)
            ids = [c.id for c in result.commands]
            ui = results()
            return {"card_ids": card_ids, "ui_results": ui, "command_ids": ids, "ids": ids, "ui": ui, "queued": bool(card_ids),
                    "reasons": result.reasons}


class TextRequest(BaseModel):
    text: str = Field(min_length=1, max_length=2048)


def create_app(calibration=None, capture_source="mirror"):
    @asynccontextmanager
    async def lifespan(app):
        runtime = await run_in_threadpool(Runtime, calibration, capture_source)
        app.state.runtime = runtime
        app.state.switch_lock = Lock()
        await run_in_threadpool(runtime.start)
        try:
            yield
        finally:
            await run_in_threadpool(app.state.runtime.stop)

    app = FastAPI(title="LEXI", lifespan=lifespan, docs_url=None, redoc_url=None)
    def runtime():
        return app.state.runtime

    @app.middleware("http")
    async def local_requests(request: Request, call_next):
        origin = request.headers.get("origin")
        if request.method == "POST" and origin and urlsplit(origin).netloc != request.headers.get("host"):
            return JSONResponse({"detail": "Local dashboard origin required"}, status_code=403)
        response = await call_next(request)
        response.headers.update(SECURITY_HEADERS)
        return response

    # Added last so it runs first: reject foreign Host headers before any route or origin check.
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=ALLOWED_HOSTS)

    @app.get("/")
    def index():
        return FileResponse(PUBLIC / "index-mock.html")

    @app.get("/play")
    @app.get("/play/")
    def play():
        return FileResponse(PUBLIC / ("play/index.html" if runtime().mode == "mock" else "index-mock.html"))

    @app.get("/api/phone/devices")
    def phone_devices():
        try:
            return {"devices": phone_preview.devices()}
        except ValueError as exc:
            raise HTTPException(503, str(exc)) from exc

    @app.post("/api/phone/enable")
    def enable_phone(request: Request):
        if request.headers.get("x-lexi-phone-input") != "enable":
            raise HTTPException(400, "Explicit phone input switch required")
        with app.state.switch_lock:
            if runtime().mode == "phone":
                return {"mode":"phone"}
            path = ROOT / "calibration" / "phone.json"
            if not path.is_file():
                raise HTTPException(409, "Calibrate your phone first. The local calibration/phone.json profile is missing.")
            try:
                selected = request.headers.get("x-lexi-device")
                if selected and selected != json.loads(path.read_text(encoding="utf-8-sig"))["serial"]:
                    raise HTTPException(409, "The preview phone differs from the calibrated phone. Select the calibrated device.")
                candidate = Runtime(path, "usb")
            except (OSError, ValueError, KeyError, RuntimeError, subprocess.SubprocessError) as exc:
                raise HTTPException(503, str(exc)) from exc
            start = monotonic()
            candidate.start()
            first = candidate.store.wait_after(start, 6)
            if not first or candidate.vision.preview is None or monotonic() - first.timestamp > candidate.cfg.state_max_age_s:
                candidate.stop()
                raise HTTPException(503, candidate.vision.error or "A fresh calibrated phone frame is required.")
            runtime().stop()
            app.state.runtime = candidate
            return {"mode":"phone"}

    @app.post("/api/phone/disable")
    def disable_phone():
        with app.state.switch_lock:
            if runtime().mode == "phone":
                runtime().stop()
                replacement = Runtime()
                replacement.start()
                app.state.runtime = replacement
            return {"mode":"mock"}

    @app.get("/api/phone/frame")
    def phone_frame(request: Request, serial: str = ""):
        if request.headers.get("x-lexi-preview") != "1":
            raise HTTPException(403, "Use the local phone viewer")
        rt = runtime()
        if rt.mode == "phone":
            latest = rt.vision.preview
            if latest is None or monotonic() - latest[0] > rt.cfg.state_max_age_s:
                raise HTTPException(503, rt.vision.error or "Waiting for a fresh calibrated mirror frame.")
            ok, jpeg = cv2.imencode(".jpg", latest[1], [cv2.IMWRITE_JPEG_QUALITY, 78])
            if not ok:
                raise HTTPException(503, "Frame encoding failed")
            return Response(jpeg.tobytes(), media_type="image/jpeg", headers={"Cache-Control":"no-store"})
        if not serial or len(serial) > 128:
            raise HTTPException(409, "Select an authorized Android device first.")
        try:
            return Response(phone_preview.preview_png(serial), media_type="image/png", headers={"Cache-Control":"no-store"})
        except ValueError as exc:
            raise HTTPException(503, str(exc)) from exc

    @app.get("/controller-demo.js")
    def dashboard_script():
        return FileResponse(PUBLIC / "controller-demo.js", media_type="text/javascript")

    @app.get("/api/state")
    def state():
        return runtime().snapshot()

    @app.get("/api/play/meta")
    def meta():
        return runtime().meta()

    @app.post("/api/command/text")
    def text_command(req: TextRequest):
        return runtime().text(req.text)

    @app.post("/api/start")
    def start():
        rt = runtime()
        with rt.mic_lock:
            if rt.retired:
                raise HTTPException(409, "Controller mode changed")
            if not rt.voice.start():
                raise HTTPException(503, rt.voice.error or "Microphone unavailable")
            return {"listening": rt.voice.listening}

    @app.post("/api/stop")
    def stop():
        rt = runtime()
        with rt.mic_lock:
            was_listening = rt.voice.listening
            try:
                rt.voice.stop()
            except Exception as exc:
                raise HTTPException(503, str(exc)) from exc
            if was_listening and rt.voice.error:
                raise HTTPException(503, rt.voice.error)
            return {"listening": rt.voice.listening}

    @app.post("/api/pause")
    def pause():
        return runtime().control("pause")

    @app.post("/api/resume")
    def resume():
        return runtime().control("resume")

    @app.websocket("/ws")
    @app.websocket("/ws/events")
    async def events(ws: WebSocket):
        origin = ws.headers.get("origin")
        if origin and urlsplit(origin).netloc != ws.headers.get("host"):
            await ws.close(code=1008)
            return
        await ws.accept()
        async def send_changes():
            last = None
            while True:
                snapshot = await run_in_threadpool(runtime().snapshot)
                if snapshot != last:
                    await asyncio.wait_for(ws.send_json(snapshot), 2)
                    last = snapshot
                await asyncio.sleep(.075)
        async def disconnect():
            while (await ws.receive())["type"] != "websocket.disconnect":
                pass
        tasks = {asyncio.create_task(send_changes()), asyncio.create_task(disconnect())}
        try:
            await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)

    app.mount("/play", StaticFiles(directory=PUBLIC / "play", html=True), name="play")
    app.mount("/project", StaticFiles(directory=ROOT / "docs", html=True, check_dir=False), name="project")
    return app


app = create_app()
