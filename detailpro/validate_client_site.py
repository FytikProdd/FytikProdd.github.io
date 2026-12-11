#!/usr/bin/env python3
"""Pre-delivery checks for a generated DetailPro static site."""

import argparse
import re
import sys
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlparse

ASSET_REF = re.compile(r'''(?:src|href|content)=["'](assets/[^"']+)["']''')


class HeadDataParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.og_image = None
        self.og_url = None
        self.canonical = None
        self.robots = None

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if tag == "meta":
            if attributes.get("property") == "og:image" and self.og_image is None:
                content = attributes.get("content")
                if content and content.strip():
                    self.og_image = content
            if attributes.get("property") == "og:url" and self.og_url is None:
                content = attributes.get("content")
                if content and content.strip():
                    self.og_url = content
            if attributes.get("name") == "robots" and self.robots is None:
                content = attributes.get("content")
                if content and content.strip():
                    self.robots = content
        elif tag == "link" and attributes.get("rel") == "canonical" and self.canonical is None:
            href = attributes.get("href")
            if href and href.strip():
                self.canonical = href


DEMO_MARKERS = (
    "detailpro_demo",
    "+375290000000",
    "+375 29 000-00-00",
    "Минск, адрес студии",
    "DetailPro Demo",
    "Демонстрационный шаблон",
)


def local_og_path(og_url, canonical_url):
    parsed_image = urlparse(og_url)
    if parsed_image.scheme:
        if not canonical_url:
            return None
        parsed_canonical = urlparse(canonical_url)
        if (parsed_image.scheme, parsed_image.netloc) != (parsed_canonical.scheme, parsed_canonical.netloc):
            return None
        base_path = parsed_canonical.path or "/"
        if not base_path.endswith("/"):
            base_path += "/"
        if not parsed_image.path.startswith(base_path):
            return None
        relative_path = parsed_image.path[len(base_path):]
    else:
        relative_path = parsed_image.path
    relative_path = unquote(relative_path).lstrip("/")
    if not relative_path or relative_path.endswith("/"):
        return None
    if any(part in {"", ".."} for part in Path(relative_path).parts):
        return None
    return relative_path


def same_homepage_url(first, second):
    if first == second:
        return True
    first_parts = urlparse(first)
    second_parts = urlparse(second)
    if first_parts.path not in ("", "/") or second_parts.path not in ("", "/"):
        return False
    return first.rstrip("/") == second.rstrip("/")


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
    head_data = HeadDataParser()
    head_data.feed(html)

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

    canonical_url = head_data.canonical or ""
    if head_data.og_image is None:
        problems.append("не найден meta og:image")
    else:
        og_asset = local_og_path(head_data.og_image, canonical_url)
        if og_asset and not (site / og_asset).is_file():
            problems.append(f"og:image указывает на отсутствующий файл: {og_asset}")

    if args.production:
        if not canonical_url:
            problems.append("production-версия без canonical: невозможно проверить абсолютный og:image и канонический адрес")
        else:
            parsed_canonical = urlparse(canonical_url)
            if parsed_canonical.scheme != "https" or not parsed_canonical.netloc:
                problems.append("production canonical должен быть абсолютным HTTPS URL")
        if not head_data.og_url:
            problems.append("production-версия без og:url")
        elif canonical_url and not same_homepage_url(head_data.og_url, canonical_url):
            problems.append("og:url не совпадает с canonical")
        if head_data.og_image:
            parsed_og_image = urlparse(head_data.og_image)
            if parsed_og_image.scheme != "https" or not parsed_og_image.netloc:
                problems.append("production og:image должен быть абсолютным HTTPS URL")
        if head_data.robots is None:
            problems.append("не найден meta robots")
        else:
            robots_tokens = {token.strip().lower() for token in head_data.robots.split(",")}
            blocked_tokens = robots_tokens & {"noindex", "none"}
            if blocked_tokens:
                problems.append("production-версия запрещает индексацию: " + ", ".join(sorted(blocked_tokens)))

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
