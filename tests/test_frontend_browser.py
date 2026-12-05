"""Opt-in end-to-end test against Chromium and a real loopback mock backend."""
import json
import os
from dataclasses import replace

import socket
import subprocess
import threading
import time
from urllib.request import urlopen

import pytest


def eventually(operation, timeout=8):
    deadline = time.monotonic() + timeout
    while True:
        result = operation()
        if result:
            return result
        if time.monotonic() >= deadline:
            raise AssertionError(f"Timed out waiting for {operation}")
        time.sleep(.05)


@pytest.mark.skipif(not os.getenv("LEXI_BROWSER"), reason="Set LEXI_BROWSER to a Chromium executable")
def test_mobile_arena_controller_and_overlay(tmp_path, monkeypatch):
    import uvicorn
    from websockets.sync.client import connect

    monkeypatch.delenv("LEXI_SPEAKER", raising=False)
    from api_server import app, Runtime
    from config import ROOT
    from vision import phone_preview
    png = (ROOT / "tests/fixtures/vision/match.png").read_bytes()
    monkeypatch.setattr(phone_preview, "devices", lambda: [{"serial":"test","model":"Fixture phone","status":"device"}])
    monkeypatch.setattr(phone_preview, "preview_png", lambda serial: png)
    original_meta = Runtime.meta
    def meta_without_lobby_close(runtime):
        meta = original_meta(runtime)
        close = next(a for a in meta["ui_actions"] if a["id"] == "close")
        close["screens"] = [s for s in close["screens"] if s != "lobby"]
        return meta
    monkeypatch.setattr(Runtime, "meta", meta_without_lobby_close)

    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, log_level="info"))
    thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
    thread.start()
    profile = tmp_path / "browser"
    profile.mkdir()
    browser = None
    try:
        eventually(lambda: server.started, timeout=30)
        browser = subprocess.Popen([
            os.environ["LEXI_BROWSER"], "--headless=new", "--disable-gpu",
            "--no-first-run", "--no-default-browser-check", "--no-sandbox",
            "--disable-background-networking", "--remote-debugging-port=0",
            f"--user-data-dir={profile}", "about:blank",
        ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        marker = profile / "DevToolsActivePort"
        debugging = eventually(lambda: marker.read_text().splitlines()[0] if marker.exists() and marker.stat().st_size else None)
        with urlopen(f"http://127.0.0.1:{debugging}/json/list", timeout=5) as response:
            endpoint = next(p for p in json.load(response) if p["type"] == "page")
        with connect(endpoint["webSocketDebuggerUrl"], open_timeout=5) as ws:
            sequence = 0
            exceptions = []

            def call(method, **params):
                nonlocal sequence
                sequence += 1
                ws.send(json.dumps(dict(id=sequence, method=method, params=params)))
                while True:
                    msg = json.loads(ws.recv(timeout=6))
                    if msg.get("method") == "Runtime.exceptionThrown":
                        exceptions.append(msg["params"]["exceptionDetails"])
                    if msg.get("id") == sequence:
                        assert "error" not in msg, msg
                        return msg["result"]

            def js(expression):
                result = call("Runtime.evaluate", expression=expression, returnByValue=True)
                assert "exceptionDetails" not in result, result
                return result["result"].get("value")

            def wait(expression):
                return eventually(lambda: js(expression))

            def click(selector):
                wait(f'Boolean(document.querySelector({json.dumps(selector)}))')
                js(f'document.querySelector({json.dumps(selector)}).click()')

            base = f"http://127.0.0.1:{port}"
            call("Runtime.enable")
            call("Emulation.setDeviceMetricsOverride", width=375, height=800, deviceScaleFactor=1, mobile=True)
            call("Page.navigate", url=base + "/")
            wait("document.querySelector('.lexi-intro') !== null")
            wait("document.querySelector('.lexi-intro') === null && document.querySelector('#connection')?.classList.contains('on')")
            assert js("document.documentElement.scrollWidth") == 375
            click("#connect")
            wait("document.querySelector('#frame').naturalWidth === 200 && !document.querySelector('#frame').hidden")
            assert js("document.querySelector('#mic').disabled")
            assert js("document.querySelector('#input-state').textContent") == "Off"
            call("Page.navigate", url=base + "/play/")
            wait("document.querySelector('#mode-badge')?.textContent === 'SIMULATED'")
            assert js("!document.querySelector('.lexi-intro')")
            click("#btn-achievements")
            wait("!document.querySelector('#info-modal').hidden")
            rt = app.state.runtime
            size = len(rt.snapshot()["history"])
            js("document.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',bubbles:true}))")
            assert js("document.querySelector('#info-modal').hidden")
            click('[data-deck="2"]')
            wait("document.querySelector('#active-deck-label')?.textContent === '#2'")
            assert len(rt.snapshot()["history"]) == size + 1
            click('[data-say="start battle"]')
            wait("document.querySelector('#screen-battle')?.classList.contains('is-active')")
            assert js("document.querySelectorAll('.drop-zone').length") == 8
            wait("document.querySelector('#elixir-value').textContent === '5'")
            assert js("Array.from(document.querySelectorAll('[data-tab]')).every(b=>b.disabled && b.getAttribute('aria-disabled')==='true' && b.title==='Not available in battle')")
            size = len(rt.snapshot()["history"])
            click('[data-tab="shop"]')
            rt.voice.process("[unk] [unk]", True, time.monotonic())
            wait("document.querySelectorAll('.elixir-seg.is-filled').length === 6")
            assert len(rt.snapshot()["history"]) == size
            assert js("getComputedStyle(document.querySelector('.elixir-seg'),'::before').transitionProperty") == "transform"
            with rt.executor.lock:
                old = rt.store.latest()
                rt.store.update(replace(old, hand=old.hand[:3], timestamp=time.monotonic()))
            wait("document.querySelector('.empty-slot')?.getAttribute('aria-label') === 'Empty slot'")
            assert js("document.querySelector('.empty-slot').textContent") == ""
            with rt.executor.lock:
                rt.store.update(replace(rt.store.latest(), hand=old.hand, timestamp=time.monotonic()))
            click('.hand-card:not(:disabled)')
            click('[data-zone="middle"]')
            wait("document.querySelector('#plays-feed-list .status-confirmed') && document.querySelector('#res-cards-played')?.textContent === '1'")
            wait("document.querySelector('#heard-text').dataset.status === 'confirmed'")
            assert js("getComputedStyle(document.querySelector('#heard-text')).color") == "rgb(134, 239, 172)"
            assert js("document.querySelector('#plays-feed-list').textContent.includes('sim')")
            assert not js("JSON.parse(localStorage.getItem('lexi.player.v1')).awards.includes('Quick draw')")
            js("document.querySelector('#cmd-input').value='fireball right bridge';document.querySelector('#cmd-form').requestSubmit()")
            wait("document.querySelector('#heard-text').textContent === 'Queued: fireball right bridge'")
            wait("document.querySelector('#heard-text').textContent.includes('Insufficient elixir')")
            assert js("getComputedStyle(document.querySelector('#heard-text')).color") == "rgb(252, 165, 165)"
            rt.voice.process("fireball right bridge", True, time.monotonic())
            wait("document.querySelector('#plays-feed-list .status-rejected')?.textContent === 'rejected ×2'")
            assert js("document.querySelectorAll('#plays-feed-list .status-rejected').length") == 1
            rt.voice.process("shop", True, time.monotonic())
            rt.voice.process("shop", True, time.monotonic())
            wait("Array.from(document.querySelectorAll('.play-item')).some(li=>li.textContent.includes('UI tab shop') && li.textContent.includes('×2'))")
            monkeypatch.setattr("core.events.monotonic",lambda: time.monotonic()+4)
            rt.voice.process("shop", True, time.monotonic())
            wait("Array.from(document.querySelectorAll('.play-item')).filter(li=>li.textContent.includes('UI tab shop')).length === 2")
            click('[data-say="leave"]')
            wait("document.querySelector('#screen-results')?.classList.contains('is-active')")
            assert js("document.querySelector('#res-latency-note').textContent") == "(simulated)"
            click('[data-say="okay"]')
            wait("document.querySelector('#screen-lobby')?.classList.contains('is-active')")
            click('[data-tab="cards"]')
            wait("document.querySelector('#screen-cards')?.classList.contains('is-active')")
            assert js("document.querySelectorAll('.deck-detail-card').length") == 8
            assert js("document.documentElement.scrollWidth") == 375
            call("Page.navigate", url=base + "/?overlay=1")
            wait("document.querySelector('#overlay-mode')?.textContent.includes('Simulated')")
            assert not exceptions, exceptions
            ws.send(json.dumps(dict(id=sequence+1, method="Browser.close")))
    finally:
        if browser is not None:
            try:
                browser.wait(timeout=3)
            except subprocess.TimeoutExpired:
                browser.terminate()
                browser.wait(timeout=5)
        server.should_exit = True
        thread.join(timeout=5)
        sock.close()
