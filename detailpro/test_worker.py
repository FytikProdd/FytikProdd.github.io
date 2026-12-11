#!/usr/bin/env python3
"""Static smoke checks for the optional Telegram lead worker."""

from pathlib import Path

ROOT = Path(__file__).resolve().parent
WORKER = ROOT / "integrations" / "telegram-worker" / "worker.js"
WRANGLER = ROOT / "integrations" / "telegram-worker" / "wrangler.example.jsonc"


def main():
    worker = WORKER.read_text(encoding="utf-8")
    wrangler = WRANGLER.read_text(encoding="utf-8")

    required_worker_parts = [
        "env.TELEGRAM_BOT_TOKEN",
        "env.TELEGRAM_CHAT_ID",
        "env.ALLOWED_ORIGIN",
        "request.method === 'OPTIONS'",
        "request.method !== 'POST'",
        "readJsonWithLimit",
        "payload_too_large",
        "rate_limited",
        "exceedsFieldLimits",
        "missing_required_fields",
        "lead.website",
        "disable_web_page_preview: true",
        "Access-Control-Allow-Origin",
    ]
    for part in required_worker_parts:
        assert part in worker, f"missing worker behavior marker: {part}"

    assert "parse_mode" not in worker, "worker should send plain text so user input cannot become markup"
    assert "TELEGRAM_BOT_TOKEN" not in wrangler.split("vars", 1)[-1], "bot token must stay a secret, not a committed var"
    assert "123456789" in wrangler, "wrangler example should contain only a placeholder chat id"
    assert "your-client-site.example" in wrangler, "wrangler example should contain only a placeholder origin"

    print("OK: telegram worker static checks passed")


if __name__ == "__main__":
    main()
