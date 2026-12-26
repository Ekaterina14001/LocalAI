import json
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread

import pytest

from localai.config import Settings
from localai.llm import ask_model, probe_model
from localai.netguard import LocalNetworkError


class _Handler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        return

    def do_GET(self):
        if self.path == "/api/tags":
            self._json({"models": [{"name": "local-test"}]})
            return
        self.send_error(404)

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        body = json.loads(self.rfile.read(length).decode("utf-8"))
        if self.path == "/api/chat":
            content = body["messages"][-1]["content"]
            self._json({"message": {"role": "assistant", "content": "Локальный ответ: " + content[:40]}})
            return
        self.send_error(404)

    def _json(self, payload):
        data = json.dumps(payload).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


@pytest.fixture
def ollama_server():
    server = HTTPServer(("127.0.0.1", 0), _Handler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()
    thread.join(timeout=2)


def test_probe_and_ask_local_server(ollama_server):
    settings = Settings(base_url=ollama_server, model="", api="ollama")
    status = probe_model(settings)
    assert status.available
    assert "local-test" in status.models
    answer = ask_model(
        settings,
        [{"name": "schet.csv", "kind": "table", "text": "Сумма 10", "warning": ""}],
        "Какая сумма?",
    )
    assert "Локальный ответ" in answer


def test_missing_model_does_not_call_cloud():
    settings = Settings(base_url="http://127.0.0.1:9", model="none", api="ollama")
    status = probe_model(settings)
    assert not status.available
    assert "Облачный сервис не вызывается" in status.message
    with pytest.raises(LocalNetworkError):
        ask_model(settings, [{"name": "a.txt", "text": "текст", "kind": "text"}], "вопрос")


def test_ask_rejects_remote_url_even_if_forced():
    settings = Settings(base_url="http://127.0.0.1:11434", api="ollama")
    settings.base_url = "http://example.com"
    with pytest.raises(LocalNetworkError):
        ask_model(settings, [], "вопрос")
