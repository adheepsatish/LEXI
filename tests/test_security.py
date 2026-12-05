"""Security boundaries of the local dashboard API."""
import zipfile

import pytest
from fastapi.testclient import TestClient

from api_server import create_app
from scripts import download_models


@pytest.fixture(scope="module")
def client():
    with TestClient(create_app()) as c:
        yield c


def test_foreign_host_header_is_rejected(client):
    # DNS rebinding: a page on evil.example resolves to 127.0.0.1 but keeps its own Host.
    assert client.get("/api/state", headers={"host": "evil.example"}).status_code == 400
    assert client.post("/api/pause", headers={"host": "evil.example"}).status_code == 400


def test_cross_origin_post_is_rejected(client):
    response = client.post("/api/command/text", json={"text": "pause"},
                           headers={"origin": "http://evil.example"})
    assert response.status_code == 403


def test_cross_origin_websocket_is_closed(client):
    from starlette.websockets import WebSocketDisconnect
    with pytest.raises(WebSocketDisconnect), client.websocket_connect(
            "/ws", headers={"origin": "http://evil.example"}) as socket:
        socket.receive_json()


@pytest.mark.parametrize("url", ["/", "/play/", "/api/state"])
def test_security_headers(client, url):
    headers = client.get(url).headers
    assert "script-src 'self'" in headers["content-security-policy"]
    assert "frame-ancestors 'none'" in headers["content-security-policy"]
    assert headers["x-content-type-options"] == "nosniff"
    assert headers["x-frame-options"] == "DENY"


@pytest.mark.parametrize("text", ["", "x" * 2049])
def test_text_command_length_is_bounded(client, text):
    assert client.post("/api/command/text", json={"text": text}).status_code == 422


def test_phone_switch_needs_explicit_header(client):
    assert client.post("/api/phone/enable").status_code == 400
    assert client.get("/api/phone/frame").status_code == 403


def test_model_archive_path_traversal_is_refused(tmp_path, monkeypatch):
    evil = tmp_path / "evil.zip"
    with zipfile.ZipFile(evil, "w") as z:
        z.writestr("../../outside.txt", "x")

    def fake_urlopen(url, timeout):
        assert url.startswith("https://alphacephei.com/")
        return evil.open("rb")

    monkeypatch.setattr(download_models.urllib.request, "urlopen", fake_urlopen)
    with pytest.raises(ValueError, match="archive layout"):
        download_models.download("vosk-model-small-en-us-0.15", tmp_path / "models")
    assert not (tmp_path / "outside.txt").exists()
