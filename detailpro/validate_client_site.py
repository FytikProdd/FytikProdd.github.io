#!/usr/bin/env python3
"""Pre-delivery checks for a generated DetailPro static site."""

import argparse
import re
import sys
from pathlib import Path

ASSET_REF = re.compile(r'''(?:src|href|content)=["'](assets/[^"']+)["']''')
OG_IMAGE = re.compile(r'''<meta\s+property=["']og:image["']\s+content=["']([^"']+)["']''')
ROBOTS = re.compile(r'''<meta\s+name=["']robots["']\s+content=["']([^"']+)["']''')
DEMO_MARKERS = ("detailpro_demo", "+375290000000", "Демонстрационный шаблон")


def fail(message):
    print(f"ERROR: {message}", file=sys.stderr)
    raise SystemExit(1)


def main():
    parser = argparse.ArgumentParser(description="Validate a generated DetailPro client site before delivery.")
    parser.add_argument("site", type=Path, help="generated static site directory")
    parser.add_argument("--production", action="store_true", help="also require indexable production SEO metadata")
    args = parser.parse_args()

    site = args.site
    index_path = site / "index.html"
    if not index_path.is_file():
        fail(f"index.html not found in {site}")
    html = index_path.read_text(encoding="utf-8")

    problems = []
    text_files = {"index.html": html}
    for relative in ("assets/app.js", "assets/styles.css"):
        path = site / relative
        if path.is_file():
            text_files[relative] = path.read_text(encoding="utf-8")
    for relative, text in text_files.items():
        for marker in DEMO_MARKERS:
            if marker in text:
                problems.append(f"осталось демо-значение в {relative}: {marker}")

    local_refs = sorted(set(ASSET_REF.findall(html)))
    missing = [ref for ref in local_refs if not (site / ref).is_file()]
    for ref in missing:
        problems.append(f"локальный ресурс не найден: {ref}")

    og_match = OG_IMAGE.search(html)
    if not og_match:
        problems.append("не найден meta og:image")
    elif "assets/img/" in og_match.group(1):
        og_asset = "assets/img/" + og_match.group(1).split("assets/img/", 1)[1]
        if not (site / og_asset).is_file():
            problems.append(f"og:image указывает на отсутствующий файл: {og_asset}")

    robots_match = ROBOTS.search(html)
    if args.production:
        if not robots_match:
            problems.append("не найден meta robots")
        elif "noindex" in robots_match.group(1).lower():
            problems.append("production-версия всё ещё содержит noindex")

    app_js = site / "assets" / "app.js"
    styles = site / "assets" / "styles.css"
    if not app_js.is_file():
        problems.append("не найден assets/app.js")
    if not styles.is_file():
        problems.append("не найден assets/styles.css")

    if problems:
        for problem in problems:
            print(f"ERROR: {problem}", file=sys.stderr)
        raise SystemExit(1)
    print(f"OK: delivery checks passed for {site}")


if __name__ == "__main__":
    main()
