#!/usr/bin/env python3
"""Smoke test for personalized outreach preview generation."""

import stat
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def png_size(path):
    data = path.read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n", f"not a PNG: {path}"
    width, height = struct.unpack(">II", data[16:24])
    return width, height


def main():
    with tempfile.TemporaryDirectory(prefix="detailpro-preview-test-") as temp:
        output = Path(temp) / "preview"
        result = subprocess.run(
            [
                sys.executable,
                str(ROOT / "make_client_preview.py"),
                str(ROOT / "client.config.example.json"),
                "--output",
                str(output),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        assert result.returncode == 0, result.stderr
        assert stat.S_IMODE(output.stat().st_mode) & 0o077 == 0
        assert png_size(output / "desktop-hero.png") == (1440, 1000)
        assert png_size(output / "mobile-hero.png") == (390, 844)
        contact_sheet = (output / "index.html").read_text(encoding="utf-8")
        assert "Первый экран — ShineLab" in contact_sheet
        assert "desktop-hero.png" in contact_sheet
        assert "mobile-hero.png" in contact_sheet
        contact_jpg = output / "contact-sheet.jpg"
        assert contact_jpg.read_bytes()[:3] == b"\xff\xd8\xff"
        assert contact_jpg.stat().st_size > 10_000

        occupied = Path(temp) / "occupied"
        occupied.mkdir()
        landing = occupied / "index.html"
        landing.write_text("existing client landing", encoding="utf-8")
        result = subprocess.run(
            [
                sys.executable,
                str(ROOT / "make_client_preview.py"),
                str(ROOT / "client.config.example.json"),
                "--output",
                str(occupied),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        assert result.returncode != 0, "preview generation unexpectedly replaced an existing index.html"
        assert "use --force" in result.stderr
        assert landing.read_text(encoding="utf-8") == "existing client landing"
    print("OK: preview generator smoke test passed")


if __name__ == "__main__":
    main()
