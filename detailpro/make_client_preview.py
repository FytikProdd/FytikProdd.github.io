#!/usr/bin/env python3
"""Generate personalized first-screen screenshots for outreach."""

import argparse
import json
import os
import subprocess
import sys
import tempfile
import threading
from functools import partial
from html import escape
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent
DEFAULT_CHROME = "/opt/.devin/chrome/chrome/linux-156.0.8078.47/chrome-linux64/chrome"


def chromium_launch_options():
    candidates = [os.environ.get("CHROME_PATH"), DEFAULT_CHROME]
    for candidate in candidates:
        if candidate and Path(candidate).exists():
            return {"executable_path": candidate}
    return {}


class QuietStaticHandler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def start_static_server(directory):
    server = ThreadingHTTPServer(("127.0.0.1", 0), partial(QuietStaticHandler, directory=directory))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server


def capture(page, url, width, height, output):
    page.set_viewport_size({"width": width, "height": height})
    page.goto(url, wait_until="domcontentloaded")
    try:
        page.wait_for_load_state("networkidle", timeout=5000)
    except Exception:
        pass
    page.wait_for_timeout(350)
    page.screenshot(path=output, full_page=False)


def write_contact_sheet(output_dir, business_name):
    html = f"""<!doctype html>
<html lang="ru">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Первый экран — {escape(business_name)}</title>
  <style>
    body {{ margin: 0; padding: 40px; background: #ffffff; color: #000000; font-family: Inter, Arial, sans-serif; }}
    h1 {{ margin: 0 0 24px; font-size: 20px; font-weight: 500; line-height: 24px; }}
    .grid {{ display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 24px; align-items: start; }}
    figure {{ margin: 0; }}
    img {{ display: block; width: 100%; height: auto; border: 1px solid rgba(0, 0, 0, 0.12); }}
    figcaption {{ margin: 0 0 12px; color: #666666; font-size: 14px; font-weight: 400; line-height: 20px; }}
    @media (max-width: 760px) {{ body {{ padding: 24px; }} .grid {{ grid-template-columns: 1fr; }} }}
  </style>
</head>
<body>
  <h1>Первый экран — {escape(business_name)}</h1>
  <div class="grid">
    <figure><figcaption>Десктоп — первый экран</figcaption><img src="desktop-hero.png" alt="Desktop first screen"></figure>
    <figure><figcaption>Мобильный — первый экран</figcaption><img src="mobile-hero.png" alt="Mobile first screen"></figure>
  </div>
</body>
</html>
"""
    (output_dir / "index.html").write_text(html, encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("config", help="client JSON config")
    parser.add_argument("--output", required=True, help="directory for preview images")
    parser.add_argument("--force", action="store_true", help="replace existing preview files")
    args = parser.parse_args()

    config_path = Path(args.config).resolve()
    config = json.loads(config_path.read_text(encoding="utf-8"))
    business_name = config.get("business", {}).get("name", "Клиент")
    output_dir = Path(args.output).resolve()
    if output_dir.exists() and not output_dir.is_dir():
        raise SystemExit(f"output is not a directory: {output_dir}")
    preview_files = ["desktop-hero.png", "mobile-hero.png", "index.html", "contact-sheet.jpg"]
    existing_files = [name for name in preview_files if (output_dir / name).exists()]
    if existing_files and not args.force:
        raise SystemExit(f"output already contains {', '.join(existing_files)}; use --force or choose an empty preview directory")
    output_dir.mkdir(parents=True, exist_ok=True, mode=0o700)

    with tempfile.TemporaryDirectory(prefix="detailpro-preview-build-") as temp:
        generated = Path(temp) / "site"
        result = subprocess.run(
            [sys.executable, str(ROOT / "adapt_template.py"), str(config_path), "--output", str(generated), "--force"],
            capture_output=True,
            text=True,
            check=False,
        )
        if result.returncode != 0:
            raise SystemExit(result.stderr.strip() or "adapt_template.py failed")

        server = start_static_server(generated)
        try:
            url = f"http://localhost:{server.server_address[1]}/"
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(headless=True, **chromium_launch_options())
                page = browser.new_page()
                capture(page, url, 1440, 1000, output_dir / "desktop-hero.png")
                capture(page, url, 390, 844, output_dir / "mobile-hero.png")
                write_contact_sheet(output_dir, business_name)
                page.set_viewport_size({"width": 1280, "height": 900})
                page.goto((output_dir / "index.html").as_uri(), wait_until="domcontentloaded")
                page.wait_for_timeout(250)
                page.screenshot(path=output_dir / "contact-sheet.jpg", type="jpeg", quality=88, full_page=True)
                browser.close()
        finally:
            server.shutdown()
            server.server_close()

    print(f"OK: preview generated in {output_dir}")
    print(output_dir / "desktop-hero.png")
    print(output_dir / "mobile-hero.png")
    print(output_dir / "index.html")
    print(output_dir / "contact-sheet.jpg")


if __name__ == "__main__":
    main()
