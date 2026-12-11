#!/usr/bin/env python3
"""Runtime smoke tests for the Telegram Cloudflare Worker in a browser JS runtime."""

from pathlib import Path
import json

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent
CHROME_CANDIDATES = [
    "/opt/.devin/chrome/chrome/linux-156.0.8078.47/chrome-linux64/chrome",
    "/usr/bin/google-chrome",
    "/usr/bin/chromium",
]


def chrome_path():
    for candidate in CHROME_CANDIDATES:
        if Path(candidate).exists():
            return candidate
    return None


def load_worker(page):
    source = (ROOT / "integrations/telegram-worker/worker.js").read_text()
    if "export default" not in source:
        raise AssertionError("worker.js должен экспортировать fetch handler")
    source = source.replace("export default", "globalThis.workerModule =", 1)
    page.evaluate(
        source
        + """
globalThis.telegramCalls = [];
globalThis.telegramStatus = 200;
globalThis.fetch = async (url, init) => {
  telegramCalls.push({ url, init });
  return new Response(JSON.stringify({ ok: true }), { status: telegramStatus });
};
globalThis.invokeWorker = async ({ method = "POST", origin = "https://client.example", ip = "198.51.100.10", body, status = 200 } = {}) => {
  telegramStatus = status;
  const headers = { "CF-Connecting-IP": ip };
  if (origin !== null) headers.Origin = origin;
  if (body !== undefined) {
    headers["Content-Type"] = "application/json";
    headers["Content-Length"] = String(new TextEncoder().encode(body).byteLength);
  }
  const headerMap = new Map(Object.entries(headers).map(([key, value]) => [key.toLowerCase(), value]));
  const request = {
    method,
    headers: { get: (name) => headerMap.get(String(name).toLowerCase()) || null },
    body: body === undefined ? null : new Response(body).body,
  };
  const response = await workerModule.fetch(request, {
    TELEGRAM_BOT_TOKEN: "token",
    TELEGRAM_CHAT_ID: "chat",
    ALLOWED_ORIGIN: "https://client.example",
    BUSINESS_NAME: "ShineLab",
  });
  return {
    status: response.status,
    body: await response.text(),
    cors: response.headers.get("Access-Control-Allow-Origin"),
    cache: response.headers.get("Cache-Control"),
    telegramCalls: telegramCalls.length,
  };
};
undefined;
"""
    )


def invoke(page, **kwargs):
    return page.evaluate("invokeWorker(" + json.dumps(kwargs) + ")")


def telegram_calls(page):
    return page.evaluate("telegramCalls")


def clear_calls(page):
    page.evaluate("telegramCalls.length = 0")


def valid_payload(**overrides):
    payload = {
        "name": "Иван",
        "contact": "+375291234567",
        "car": "BMW X5",
        "estimate": "Полировка; ориентир: от 300 BYN",
        "comment": "Нужна оценка капота",
        "website": "",
        "page": "https://client.example/",
    }
    payload.update(overrides)
    return json.dumps(payload, ensure_ascii=False)


def main():
    executable = chrome_path()
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            headless=True,
            executable_path=executable,
            args=["--no-sandbox"],
        ) if executable else playwright.chromium.launch(headless=True)
        page = browser.new_page()
        load_worker(page)

        valid = invoke(page, body=valid_payload(), ip="198.51.100.1")
        assert valid["status"] == 200 and '"ok":true' in valid["body"], valid
        assert valid["cors"] == "https://client.example", valid
        calls = telegram_calls(page)
        assert len(calls) == 1, calls
        telegram_body = json.loads(calls[0]["init"]["body"])
        assert telegram_body["chat_id"] == "chat"
        assert telegram_body["disable_web_page_preview"] is True
        assert "parse_mode" not in telegram_body
        assert "Заявка с сайта ShineLab" in telegram_body["text"]
        assert "BMW X5" in telegram_body["text"]

        clear_calls(page)
        bad_origin = invoke(page, origin="https://evil.example", body=valid_payload(), ip="198.51.100.2")
        assert bad_origin["status"] == 403 and not telegram_calls(page), bad_origin

        no_origin = invoke(page, origin=None, body=valid_payload(), ip="198.51.100.12")
        assert no_origin["status"] == 403 and "origin_not_allowed" in no_origin["body"], no_origin

        honeypot = invoke(page, body=valid_payload(website="spam"), ip="198.51.100.3")
        assert honeypot["status"] == 200 and not telegram_calls(page), honeypot

        missing = invoke(page, body=valid_payload(car=""), ip="198.51.100.4")
        assert missing["status"] == 400 and "missing_required_fields" in missing["body"], missing

        too_long = invoke(page, body=valid_payload(comment="x" * 1501), ip="198.51.100.5")
        assert too_long["status"] == 400 and "field_too_long" in too_long["body"], too_long

        invalid_json = invoke(page, body="{", ip="198.51.100.6")
        assert invalid_json["status"] == 400 and "invalid_json" in invalid_json["body"], invalid_json

        options = invoke(page, method="OPTIONS", ip="198.51.100.7")
        assert options["status"] == 204 and options["cors"] == "https://client.example", options

        clear_calls(page)
        telegram_failure = invoke(page, body=valid_payload(), ip="198.51.100.8", status=500)
        assert telegram_failure["status"] == 502 and "telegram_delivery_failed" in telegram_failure["body"], telegram_failure

        rate_results = []
        for _ in range(6):
            rate_results.append(invoke(page, body=valid_payload(), ip="198.51.100.9")["status"])
        assert rate_results[:5] == [200] * 5 and rate_results[5] == 429, rate_results

        browser.close()
    print("OK: telegram worker runtime checks passed")


if __name__ == "__main__":
    main()
