from time import monotonic
from fastapi.testclient import TestClient
from api_server import create_app


def test_routes_meta_and_lifecycle():
    with TestClient(create_app()) as client:
        for url in ("/", "/play", "/play/play.css", "/play/play.js", "/controller-demo.js", "/project/"):
            assert client.get(url).status_code == 200
        meta = client.get("/api/play/meta").json()
        assert len(meta["deck"]) == len(meta["locations"]) == 8
        assert len(meta["ui_actions"]) >= 35
        assert client.get("/api/state").json()["state"]["mode"] == "mock"


def test_ordered_handoff_ws_reconnect_and_pause():
    with TestClient(create_app()) as client:
        post = lambda t: client.post("/api/command/text", json={"text":t})
        with client.websocket_connect("/ws/events") as socket:
            assert socket.receive_json()["state"]["screen"] == "lobby"
            response = post("deck two then start battle then valk middle then fireball right bridge")
            assert response.status_code == 200
            assert len(response.json()["ui_results"]) == 2
            assert len(response.json()["card_ids"]) == 2
            assert response.json()["queued"]
            deadline = monotonic() + 2
            while monotonic() < deadline:
                data = socket.receive_json()
                if len(data["history"]) == 5:
                    break
            assert [h["card_name"] for h in data["history"] if h["status"]=="confirmed"] == [
                "UI select_deck", "UI start_battle", "valkyrie"]
            assert data["history"][-1]["reason"] == "Insufficient elixir"
        with client.websocket_connect("/ws") as socket:
            assert socket.receive_json()["history"] == data["history"]
        assert post("valk middle and cancel").json()["paused"]
        assert post("deck two").status_code == 409
        assert not client.post("/api/resume").json()["paused"]
        assert post("banana").status_code == 422
        assert post("deck five").json()["ui_results"][0]["reason"] == "Wrong screen"
        assert client.post("/api/pause").json()["paused"]
        assert not post("resume").json()["paused"]


def test_microphone_error_and_stop(monkeypatch):
    with TestClient(create_app()) as client:
        voice = client.app.state.runtime.voice
        def missing():
            raise RuntimeError("Missing test model")
        monkeypatch.setattr(voice, "recognizer_factory", missing)
        response = client.post("/api/start")
        assert response.status_code == 503 and "Missing test model" in response.text
        assert not client.post("/api/stop").json()["listening"]


def test_ui_navigation_back():
    with TestClient(create_app()) as client:
        for phrase in ("shop", "back"):
            assert client.post("/api/command/text",json={"text":phrase}).json()["ui_results"][0]["status"]=="confirmed"
        assert client.get("/api/state").json()["state"]["screen"]=="lobby"
