#!/usr/bin/env python3
"""End-to-end test of direct lead delivery through a mock endpoint."""

import json
import subprocess
import sys
import tempfile
import threading
from functools import partial
from http.server import BaseHTTPRequestHandler, SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent
CHROME = "/opt/.devin/chrome/chrome/linux-156.0.8078.47/chrome-linux64/chrome"


class MockLeadHandler(BaseHTTPRequestHandler):
    received = []
    confirm = True

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        self.__class__.received.append(json.loads(self.rfile.read(length)))
        body = json.dumps({"ok": self.__class__.confirm}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


class QuietStaticHandler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def start_server(handler, directory=None):
    if directory:
        handler = partial(handler, directory=directory)
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server


def main():
    MockLeadHandler.received = []
    MockLeadHandler.confirm = True
    mock_server = start_server(MockLeadHandler)
    mock_port = mock_server.server_address[1]

    with tempfile.TemporaryDirectory(prefix="detailpro-endpoint-test-") as temp:
        temp_dir = Path(temp)
        config = json.loads((ROOT / "client.config.example.json").read_text(encoding="utf-8"))
        config["integrations"]["lead_endpoint"] = f"http://localhost:{mock_port}"
        config_path = temp_dir / "client.config.json"
        config_path.write_text(json.dumps(config, ensure_ascii=False), encoding="utf-8")
        output = temp_dir / "site"
        result = subprocess.run(
            [sys.executable, str(ROOT / "adapt_template.py"), str(config_path), "--output", str(output), "--force"],
            capture_output=True,
            text=True,
            check=False,
        )
        assert result.returncode == 0, result.stderr

        static_server = start_server(QuietStaticHandler, directory=output)
        static_port = static_server.server_address[1]
        try:
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(headless=True, executable_path=CHROME, args=["--no-sandbox"])
                page = browser.new_page()
                popups = []
                page.on("popup", lambda popup: popups.append(popup.url))
                page.goto(f"http://localhost:{static_port}/?" + "utm=" + "x" * 350, wait_until="domcontentloaded")
                page.fill('input[name="name"]', "Тест")
                page.fill('input[name="contact"]', "@tester")
                page.fill('input[name="car"]', "BMW X5")
                page.fill('textarea[name="comment"]', "проверка endpoint")
                page.locator('button[type="submit"]').click()
                page.wait_for_selector("text=Заявка отправлена", timeout=5000)
                assert not popups, "direct endpoint flow should not open Telegram fallback"

                MockLeadHandler.confirm = False
                page.fill('input[name="name"]', "Тест")
                page.fill('input[name="contact"]', "@tester")
                page.fill('input[name="car"]', "BMW X5")
                page.fill('textarea[name="comment"]', "endpoint без подтверждения")
                page.locator('button[type="submit"]').click()
                page.wait_for_selector('a:text("Открыть Telegram")', timeout=5000)
                assert 'Заявка отправлена' not in page.locator('#form-status').inner_text()
                browser.close()
        finally:
            static_server.shutdown()
            static_server.server_close()

    mock_server.shutdown()
    mock_server.server_close()

    assert len(MockLeadHandler.received) == 2, MockLeadHandler.received
    payload = MockLeadHandler.received[0]
    assert payload["name"] == "Тест"
    assert payload["contact"] == "@tester"
    assert payload["car"] == "BMW X5"
    assert payload["comment"] == "проверка endpoint"
    assert "website" in payload
    assert payload["page"].startswith("http://localhost:")
    assert "?" not in payload["page"]
    print("OK: direct endpoint flow passed")


if __name__ == "__main__":
    main()
