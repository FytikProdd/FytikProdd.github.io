#!/usr/bin/env python3
"""Generate a client-specific static copy of the DetailPro template.

Usage:
    python3 adapt_template.py client.config.example.json --output ../client-demo

The script intentionally uses only Python standard library. It is tied to the
current template markup, so rerun tests after changing index.html.
"""

import argparse
import json
import os
import re
import shutil
import sys
import tempfile
import uuid
from contextlib import contextmanager
from html import escape
from pathlib import Path
from urllib.parse import urljoin, urlparse

TEMPLATE_ROOT = Path(__file__).resolve().parent

DEFAULT_PACKAGES = [
    {
        "name": "Express Care",
        "price": 60,
        "features": [
            "двухфазная мойка кузова;",
            "чистка колёс и арок;",
            "протирка стёкол и пластика;",
            "чернение резины.",
        ],
    },
    {
        "name": "Deep Reset",
        "price": 390,
        "features": [
            "мойка и подготовка кузова;",
            "химчистка салона;",
            "лёгкая полировка отдельных зон;",
            "кондиционирование пластика и кожи.",
        ],
    },
    {
        "name": "Protect Finish",
        "price": 750,
        "features": [
            "подготовительная полировка;",
            "керамическое покрытие;",
            "защита фар и зон риска;",
            "финальный контроль качества.",
        ],
    },
]

SERVICE_KEYS = ["wash", "interior", "polishing", "ceramic", "ppf", "presale", "soundproof"]
SERVICE_MARKETING_LABELS = {
    "wash": "мойка",
    "interior": "химчистка",
    "polishing": "полировка",
    "ceramic": "керамика",
    "ppf": "PPF",
    "presale": "предпродажная подготовка",
    "soundproof": "шумоизоляция",
}
SERVICE_LABELS = {
    "wash": "Детейлинг-мойка",
    "interior": "Химчистка салона",
    "polishing": "Полировка кузова",
    "ceramic": "Керамическое покрытие",
    "ppf": "Оклейка PPF",
    "presale": "Подготовка к продаже",
    "soundproof": "Шумоизоляция",
}
DEFAULT_PRICES = {
    "wash": 60,
    "interior": 300,
    "polishing": 300,
    "ceramic": 450,
    "ppf": 1700,
    "presale": 390,
    "soundproof": 950,
}
DEFAULT_EXTRAS = {
    "wax": {"label": "быстрый воск или силант", "price": 35},
    "glass": {"label": "полировка стёкол", "price": 70},
    "engine": {"label": "мойка подкапотного пространства", "price": 55},
}


@contextmanager
def generation_lock(final_output_dir):
    lock_path = final_output_dir.with_name(f".{final_output_dir.name}.lock")
    fd = None
    try:
        fd = os.open(lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        os.write(fd, str(os.getpid()).encode("ascii"))
    except FileExistsError:
        fail(f"уже выполняется другая генерация в {final_output_dir}; если процесс завершился аварийно, удалите {lock_path}")

    try:
        yield
    finally:
        if fd is not None:
            os.close(fd)
        lock_path.unlink(missing_ok=True)


def fail(message):
    print(f"ERROR: {message}", file=sys.stderr)
    raise SystemExit(1)


def replace_required(text, old, new, label):
    if old not in text:
        fail(f"не найден фрагмент для замены: {label}")
    return text.replace(old, new)


def replace_meta_content(html, pattern, new_value, label):
    updated, count = re.subn(pattern, lambda m: m.group(1) + escape(new_value, quote=True) + m.group(3), html, count=1)
    if count != 1:
        fail(f"не удалось заменить meta: {label}")
    return updated


def js_string(value):
    return json.dumps(str(value), ensure_ascii=False).replace("</", "<\\/")


def regenerate_js_config(app_js, prices, extras, service_keys):
    price_lines = ["const prices = {"]
    for key in service_keys:
        price_lines.append(f"  {key}: {{ label: {js_string(SERVICE_LABELS[key])}, base: {int(prices[key])} }},")
    price_lines[-1] = price_lines[-1].rstrip(",")
    price_lines.append("};")
    prices_block = "\n".join(price_lines)

    extra_lines = ["const extras = {"]
    extra_items = list(extras.items())
    for index, (key, item) in enumerate(extra_items):
        comma = "," if index < len(extra_items) - 1 else ""
        extra_lines.append(f"  {key}: {{ label: {js_string(item['label'])}, price: {int(item['price'])} }}{comma}")
    extra_lines.append("};")
    extras_block = "\n".join(extra_lines)

    app_js, count = re.subn(r"const prices = \{.*?\n\};", prices_block, app_js, count=1, flags=re.S)
    if count != 1:
        fail("не удалось заменить блок prices в assets/app.js")
    app_js, count = re.subn(r"const extras = \{.*?\n\};", extras_block, app_js, count=1, flags=re.S)
    if count != 1:
        fail("не удалось заменить блок extras в assets/app.js")
    return app_js


def replace_service_price(html, key, price):
    pattern = rf'(<div class="service-meta"><span>от )\d+( BYN</span><button class="text-button" type="button" data-select-service="{key}">)'
    updated, count = re.subn(pattern, rf"\g<1>{int(price)}\g<2>", html, count=1)
    if count != 1:
        fail(f"не удалось заменить цену карточки услуги {key}")
    return updated


def replace_quick_strip(html, prices, service_keys):
    replacements = {
        "wash": ("Мойка от 60 BYN", f"Мойка от {int(prices['wash'])} BYN"),
        "interior": ("Химчистка от 300 BYN", f"Химчистка от {int(prices['interior'])} BYN"),
        "polishing": ("Полировка от 300 BYN", f"Полировка от {int(prices['polishing'])} BYN"),
        "ppf": ("PPF от 1700 BYN", f"PPF от {int(prices['ppf'])} BYN"),
    }
    for key, (old, new) in replacements.items():
        if key in service_keys:
            html = replace_required(html, old, new, f"quick strip {old}")
        else:
            html = re.sub(rf"\s*<span>{re.escape(old)}</span>", "", html, count=1)
    return html


def remove_disabled_services(html, disabled_keys):
    for key in disabled_keys:
        card_pattern = rf'\s*<article class="service-card(?: featured-service)?">(?:(?!</article>).)*data-select-service="{re.escape(key)}"(?:(?!</article>).)*</article>'
        html, count = re.subn(card_pattern, "", html, count=1, flags=re.S)
        if count != 1:
            fail(f"не удалось удалить карточку отключённой услуги {key}")
        option_pattern = rf'\s*<option value="{re.escape(key)}"[^>]*>[^<]+</option>'
        html, count = re.subn(option_pattern, "", html, count=1)
        if count != 1:
            fail(f"не удалось удалить option отключённой услуги {key}")
    return html


def replace_service_marketing(html, service_keys):
    if service_keys != SERVICE_KEYS:
        labels = [SERVICE_MARKETING_LABELS[key] for key in service_keys[:4]]
        labels[0] = labels[0][0].upper() + labels[0][1:]
        html = replace_required(
            html,
            "Детейлинг · полировка · керамика · PPF",
            escape(" · ".join(labels)),
            "hero service eyebrow",
        )

    if not {"ppf", "polishing"}.issubset(service_keys):
        fallback_service = escape(SERVICE_LABELS[service_keys[0]])
        html = replace_required(
            html,
            "<strong>PPF + полировка</strong>\n            <span>пример комплексной услуги</span>",
            f"<strong>{fallback_service}</strong>\n            <span>пример услуги студии</span>",
            "hero floating service card",
        )
    return html


def replace_extras_html(html, extras):
    pattern = r'(<fieldset>\s*<legend>Дополнительно</legend>)(.*?)(</fieldset>)'
    match = re.search(pattern, html, flags=re.S)
    if not match:
        fail("не удалось найти fieldset дополнительных работ")
    if not extras:
        return html[:match.start()] + html[match.end():]

    lines = []
    for key, item in extras.items():
        lines.append(
            f'            <label class="check-row"><input type="checkbox" value="{escape(key, quote=True)}"> {escape(str(item["label"]))}</label>'
        )
    replacement = match.group(1) + "\n" + "\n".join(lines) + "\n          " + match.group(3)
    return html[:match.start()] + replacement + html[match.end():]


def replace_packages(html, packages):
    if len(packages) != 3:
        fail("в config.packages должно быть ровно 3 пакета")
    original_names = [item["name"] for item in DEFAULT_PACKAGES]
    replacements = []

    for original_name in original_names:
        pattern = (
            rf'<h3>{re.escape(original_name)}</h3>\s*'
            r'(<p class="price">)от \d+ BYN(</p>)\s*'
            r'<ul>.*?</ul>\s*'
            rf'(<a class="[^"]+" href="#booking" data-package="){re.escape(original_name)}'
            r'(" data-package-price=")от \d+ BYN(">Выбрать пакет</a>)'
        )
        match = re.search(pattern, html, flags=re.S)
        if not match:
            fail(f"не удалось найти пакет {original_name}")
        replacements.append((match.start(), match.end(), match.groups()))

    for position, (start, end, groups) in sorted(enumerate(replacements), key=lambda item: item[1][0], reverse=True):
        package = packages[position]
        features = "\n".join(f"              <li>{escape(str(feature))}</li>" for feature in package["features"])
        rendered = (
            f'<h3>{escape(str(package["name"]))}</h3>\n'
            f'            {groups[0]}от {int(package["price"])} BYN{groups[1]}\n'
            f'            <ul>\n{features}\n            </ul>\n'
            f'            {groups[2]}{escape(str(package["name"]), quote=True)}'
            f'{groups[3]}от {int(package["price"])} BYN{groups[4]}'
        )
        html = html[:start] + rendered + html[end:]
    return html


def replace_colors(css, colors):
    for key in ("accent", "accent_2", "accent_dark"):
        value = colors.get(key)
        if not value:
            continue
        css_key = key.replace("_", "-")
        pattern = rf"--{css_key}:\s*#[0-9a-fA-F]{{6}};"
        updated, count = re.subn(pattern, f"--{css_key}: {value};", css, count=1)
        if count != 1:
            fail(f"не удалось заменить CSS-переменную --{css_key}")
        css = updated
    return css


def apply_html_config(html, config):
    business = config["business"]
    seo = config.get("seo", {})
    hero = config.get("hero", {})
    prices = config["prices"]
    packages = config.get("packages", DEFAULT_PACKAGES)

    name = business["name"]
    brand_parts = business.get("brand_parts")
    if brand_parts and len(brand_parts) == 2:
        brand_html = f"{escape(brand_parts[0])}<span>{escape(brand_parts[1])}</span>"
    else:
        brand_html = escape(name)
    initials = escape(business.get("brand_initials", "".join(part[0] for part in name.split()[:2]).upper()))

    html = replace_required(html, "<title>DetailPro — детейлинг, полировка и защита автомобиля в Минске</title>", f"<title>{escape(seo.get('title', f'{name} — детейлинг и защита автомобиля'))}</title>", "title")
    html = replace_meta_content(html, r'(<meta name="description" content=")(.*?)(">)', seo.get("description", "Детейлинг, полировка, керамика, PPF и химчистка. Быстрый расчёт стоимости и запись через Telegram."), "description")
    html = replace_meta_content(html, r'(<meta property="og:title" content=")(.*?)(">)', seo.get("og_title", f"{name} — детейлинг и защита автомобиля"), "og:title")
    html = replace_meta_content(html, r'(<meta property="og:description" content=")(.*?)(">)', seo.get("og_description", "Услуги, цены, калькулятор и запись в Telegram."), "og:description")
    canonical_url = seo.get("canonical_url", "")
    if canonical_url:
        og_type_tag = '<meta property="og:type" content="website">'
        html = replace_required(
            html,
            og_type_tag,
            og_type_tag
            + f'\n  <meta property="og:url" content="{escape(canonical_url, quote=True)}">'
            + f'\n  <link rel="canonical" href="{escape(canonical_url, quote=True)}">',
            "canonical url",
        )
        html = replace_required(
            html,
            '"telephone": "+375290000000",',
            f'"telephone": "+375290000000",\n    "url": {js_string(canonical_url)},',
            "schema url",
        )
    configured_image = seo.get("og_image", "")
    og_image_url = ""
    if canonical_url:
        configured_image = configured_image or "assets/img/2-150337678035.webp"
        if urlparse(configured_image).scheme:
            og_image_url = configured_image
        else:
            canonical_base = canonical_url if canonical_url.endswith("/") else canonical_url + "/"
            og_image_url = urljoin(canonical_base, configured_image)
    elif configured_image:
        og_image_url = configured_image
    if og_image_url:
        html = replace_meta_content(html, r'(<meta property="og:image" content=")(.*?)(">)', og_image_url, "og:image")
    if seo.get("robots"):
        html = replace_required(html, '<meta name="robots" content="noindex,nofollow">', f'<meta name="robots" content="{escape(seo["robots"], quote=True)}">', "robots")

    html = replace_required(html, '"name": "DetailPro Demo",', f'"name": {js_string(business.get("schema_name", name))},', "schema name")
    html = replace_required(html, '"telephone": "+375290000000",', f'"telephone": {js_string(business["phone_href"])},', "schema telephone")
    html = replace_required(html, '"addressLocality": "Минск",', f'"addressLocality": {js_string(business.get("city_schema", "Минск"))},', "schema city")

    if not business.get("keep_demo_notice", False):
        html = re.sub(r"\s*<div class=\"demo-strip\">.*?</div>\n", "\n", html, count=1)

    html = replace_required(html, 'aria-label="DetailPro — на главную"', f'aria-label="{escape(name, quote=True)} — на главную"', "brand aria")
    html = html.replace('<span class="brand-mark">DP</span>', f'<span class="brand-mark">{initials}</span>')
    html = html.replace('<span>Detail<span>Pro</span></span>', f'<span>{brand_html}</span>')

    html = replace_required(html, "Верните автомобилю блеск — узнайте цену до записи", escape(hero.get("title", "Верните автомобилю блеск — узнайте цену до записи")), "hero title")
    html = replace_required(
        html,
        "Премиальный уход за кузовом и салоном в Минске. Выберите услугу, получите ориентир стоимости за 30 секунд и отправьте заявку в Telegram.",
        escape(hero.get("lead", f"Уход за кузовом и салоном в {business.get('city_prepositional', 'Минске')}. Выберите услугу, получите ориентир стоимости за 30 секунд и отправьте заявку в Telegram.")),
        "hero lead",
    )

    telegram = business["telegram"].lstrip("@")
    html = html.replace("https://t.me/detailpro_demo", f"https://t.me/{telegram}")
    html = html.replace("@detailpro_demo", f"@{telegram}")
    html = html.replace("tel:+375290000000", f"tel:{escape(business['phone_href'], quote=True)}")
    html = html.replace("+375 29 000-00-00", escape(business["phone_display"]))
    html = replace_required(html, "Минск, адрес студии", escape(business["address"]), "address")
    html = replace_required(html, "Пн–Сб, 9:00–20:00", escape(business["hours"]), "hours")
    html = replace_required(
        html,
        "Демонстрационный шаблон для студий детейлинга. Не является сайтом реальной компании.",
        escape(business.get("footer_note", f"{name}. Детейлинг, защита и уход за автомобилем.")),
        "footer note",
    )

    service_keys = config.get("enabled_services", SERVICE_KEYS)
    invalid_keys = [key for key in service_keys if key not in SERVICE_KEYS]
    if invalid_keys:
        fail("неизвестные услуги в enabled_services: " + ", ".join(invalid_keys))
    if not service_keys:
        fail("enabled_services не может быть пустым")
    disabled_keys = [key for key in SERVICE_KEYS if key not in service_keys]

    lead_endpoint = config.get("integrations", {}).get("lead_endpoint", "")
    if lead_endpoint:
        form_open = '<form class="booking-form" id="booking" aria-label="Форма записи" method="post" inert>'
        html = replace_required(
            html,
            form_open,
            form_open[:-1] + f' data-lead-endpoint="{escape(lead_endpoint, quote=True)}">',
            "booking form endpoint",
        )
        html = replace_required(
            html,
            "После отправки сайт попробует скопировать текст заявки и откроет Telegram. Если браузер запретит копирование, текст появится ниже для ручного переноса.",
            "Заявка отправляется напрямую менеджеру студии. Если сервис временно недоступен, сайт подготовит резервный текст для Telegram.",
            "booking form endpoint copy",
        )
        html = replace_required(
            html,
            ">Подготовить заявку в Telegram</button>",
            ">Отправить заявку</button>",
            "booking submit copy",
        )

    html = replace_service_marketing(html, service_keys)
    html = replace_quick_strip(html, prices, service_keys)
    for key in service_keys:
        html = replace_service_price(html, key, prices[key])
    html = remove_disabled_services(html, disabled_keys)
    html = replace_extras_html(html, config.get("extras", DEFAULT_EXTRAS))
    html = replace_packages(html, packages)
    return html


IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".avif"}


def copy_images(output_dir, config_path, images):
    if not isinstance(images, dict):
        fail("config.images должен быть объектом")
    copied = []
    missing = []
    rewrites = {}
    for target, source in images.items():
        if not isinstance(target, str) or not isinstance(source, str):
            fail("ключи и значения config.images должны быть строками")
        if "\\" in target:
            fail(f"небезопасный путь изображения в config.images: {target}")
        requested_target_rel = Path(target)
        target_rel = requested_target_rel
        if target_rel.is_absolute() or ".." in target_rel.parts:
            fail(f"небезопасный путь изображения в config.images: {target}")
        if len(target_rel.parts) < 3 or target_rel.parts[:2] != ("assets", "img"):
            fail(f"config.images может заменять только файлы внутри assets/img/: {target}")
        if target_rel.suffix.lower() not in IMAGE_EXTENSIONS:
            fail(f"неподдерживаемое расширение целевого изображения {target}")

        if not (output_dir / target_rel).is_file():
            webp_target_rel = target_rel.with_suffix(".webp")
            if target_rel.suffix.lower() in {".jpg", ".jpeg"} and (output_dir / webp_target_rel).is_file():
                target_rel = webp_target_rel
            else:
                fail(f"целевое изображение не найдено в шаблоне: {target}")

        source_path = (config_path.parent / source).resolve()
        if not source_path.exists():
            missing.append(str(source))
            continue
        source_suffix = source_path.suffix.lower()
        if source_suffix not in IMAGE_EXTENSIONS:
            fail(f"неподдерживаемое расширение исходного изображения {source}")

        final_target_rel = target_rel if target_rel.suffix.lower() == source_suffix else target_rel.with_suffix(source_suffix)
        final_target_path = output_dir / final_target_rel
        final_target_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source_path, final_target_path)
        copied.append((source, final_target_rel.as_posix()))

        if final_target_rel != target_rel:
            (output_dir / target_rel).unlink(missing_ok=True)
            rewrites[target_rel.as_posix()] = final_target_rel.as_posix()
            rewrites[requested_target_rel.as_posix()] = final_target_rel.as_posix()
    return copied, missing, rewrites


def rewrite_image_references(html, image_rewrites, canonical_url):
    for old_image, new_image in image_rewrites.items():
        for quote in ('"', "'"):
            html = html.replace(quote + old_image, quote + new_image)
        if canonical_url:
            old_absolute = urljoin(canonical_url, old_image)
            new_absolute = urljoin(canonical_url, new_image)
            for quote in ('"', "'"):
                html = html.replace(quote + old_absolute, quote + new_absolute)
    return html


def main():
    parser = argparse.ArgumentParser(description="Adapt DetailPro static template from a JSON client config.")
    parser.add_argument("config", type=Path, help="path to client JSON config")
    parser.add_argument("--output", type=Path, required=True, help="output directory for the generated static site")
    parser.add_argument("--force", action="store_true", help="replace output directory if it exists")
    args = parser.parse_args()

    config_path = args.config.resolve()
    if not config_path.exists():
        fail(f"config not found: {config_path}")
    config = json.loads(config_path.read_text(encoding="utf-8"))

    for section in ("business", "prices"):
        if section not in config:
            fail(f"missing required section `{section}`")
    for field in ("name", "phone_display", "phone_href", "telegram", "address", "hours"):
        if not config["business"].get(field):
            fail(f"missing required business field `{field}`")
    if not re.fullmatch(r"\+?[0-9]{7,15}", config["business"]["phone_href"]):
        fail("business.phone_href должен содержать только 7–15 цифр и необязательный знак + в начале")
    if not re.fullmatch(r"@?[A-Za-z0-9_]{5,32}", config["business"]["telegram"]):
        fail("business.telegram должен быть валидным Telegram username")
    integrations = config.get("integrations", {})
    if not isinstance(integrations, dict):
        fail("integrations должен быть объектом")
    lead_endpoint = integrations.get("lead_endpoint", "")
    if lead_endpoint is None:
        lead_endpoint = ""
    if not isinstance(lead_endpoint, str):
        fail("integrations.lead_endpoint должен быть строкой")
    lead_endpoint = lead_endpoint.strip()
    integrations["lead_endpoint"] = lead_endpoint
    if lead_endpoint:
        parsed_endpoint = urlparse(lead_endpoint)
        localhost_http = parsed_endpoint.scheme == "http" and parsed_endpoint.hostname in {"localhost", "127.0.0.1"}
        if (parsed_endpoint.scheme != "https" and not localhost_http) or not parsed_endpoint.netloc:
            fail("integrations.lead_endpoint должен быть HTTPS URL, а для локального теста — http://localhost или http://127.0.0.1")
    seo = config.get("seo", {})
    if not isinstance(seo, dict):
        fail("seo должен быть объектом")
    canonical_url = seo.get("canonical_url", "")
    if canonical_url is None:
        canonical_url = ""
    if not isinstance(canonical_url, str):
        fail("seo.canonical_url должен быть строкой")
    canonical_url = canonical_url.strip()
    seo["canonical_url"] = canonical_url
    if canonical_url:
        parsed_canonical = urlparse(canonical_url)
        if parsed_canonical.scheme != "https" or not parsed_canonical.netloc or parsed_canonical.username or parsed_canonical.fragment or parsed_canonical.query or any(char.isspace() for char in canonical_url):
            fail("seo.canonical_url должен быть HTTPS URL без query, fragment и пробелов")
        if not parsed_canonical.path and not canonical_url.endswith("/"):
            canonical_url += "/"
            seo["canonical_url"] = canonical_url
        elif parsed_canonical.path != "/" and not canonical_url.endswith("/"):
            fail("seo.canonical_url для статической страницы в подкаталоге должен заканчиваться на /")
    og_image = seo.get("og_image", "")
    if og_image is None:
        og_image = ""
    if not isinstance(og_image, str):
        fail("seo.og_image должен быть строкой")
    og_image = og_image.strip()
    seo["og_image"] = og_image
    if og_image:
        parsed_image = urlparse(og_image)
        if parsed_image.scheme:
            if parsed_image.scheme != "https" or not parsed_image.netloc or any(char.isspace() for char in og_image):
                fail("seo.og_image должен быть корректным HTTPS URL или относительным путём внутри сайта")
        if not parsed_image.scheme:
            if og_image.startswith("/") or ".." in og_image.split("/") or "\\" in og_image or any(char.isspace() for char in og_image):
                fail("seo.og_image должен быть безопасным относительным путём без пробелов")
            og_path = Path(og_image)
            if og_path.suffix.lower() in {".jpg", ".jpeg"}:
                webp_path = og_path.with_suffix(".webp")
                if not (TEMPLATE_ROOT / og_path).exists() and (TEMPLATE_ROOT / webp_path).is_file():
                    og_image = webp_path.as_posix()
                    seo["og_image"] = og_image
            if not canonical_url:
                fail("seo.og_image как относительный путь требует seo.canonical_url")
    colors = config.get("colors", {})
    if colors is None:
        colors = {}
    if not isinstance(colors, dict):
        fail("colors должен быть объектом")
    allowed_color_keys = {"accent", "accent_2", "accent_dark"}
    unknown_color_keys = sorted(set(colors) - allowed_color_keys)
    if unknown_color_keys:
        fail("неизвестные ключи colors: " + ", ".join(unknown_color_keys))
    for color_key, color_value in colors.items():
        if not re.fullmatch(r"#[0-9a-fA-F]{6}", str(color_value)):
            fail(f"colors.{color_key} должен быть HEX-цветом вида #2878ff")
    config["colors"] = colors

    unknown_price_keys = sorted(set(config["prices"]) - set(DEFAULT_PRICES))
    if unknown_price_keys:
        fail("неизвестные ключи prices: " + ", ".join(unknown_price_keys))
    prices = dict(DEFAULT_PRICES)
    prices.update(config["prices"])
    for key, value in prices.items():
        try:
            prices[key] = int(value)
        except (TypeError, ValueError):
            fail(f"prices.{key} должен быть числом")
        if prices[key] <= 0:
            fail(f"prices.{key} должен быть больше нуля")
    config["prices"] = prices
    packages = config.get("packages", DEFAULT_PACKAGES)
    if not isinstance(packages, list):
        fail("packages должен быть списком")
    for package in packages:
        if not isinstance(package, dict):
            fail("каждый package должен быть объектом")
        if not isinstance(package.get("name"), str) or not package["name"].strip():
            fail("каждый package должен содержать непустое строковое name")
        features = package.get("features")
        invalid_features = not isinstance(features, list) or any(
            not isinstance(feature, str) or not feature.strip() for feature in features
        )
        if invalid_features or not features:
            fail(f"package {package['name']}: features должен быть непустым списком строк")
        try:
            if int(package["price"]) <= 0:
                raise ValueError
        except (KeyError, TypeError, ValueError):
            fail(f"package {package.get('name', 'без названия')} должен содержать положительную числовую price")
    config["packages"] = packages
    extras = config.get("extras", DEFAULT_EXTRAS)
    if not isinstance(extras, dict):
        fail("extras должен быть объектом")
    for key, item in extras.items():
        if not re.fullmatch(r"[A-Za-z_$][A-Za-z0-9_$]*", key):
            fail(f"extras.{key}: ключ должен быть валидным JS-идентификатором")
        if not isinstance(item, dict) or not item.get("label"):
            fail(f"extras.{key} должен содержать label")
        try:
            item["price"] = int(item["price"])
        except (KeyError, TypeError, ValueError):
            fail(f"extras.{key} должен содержать числовую price")
        if item["price"] < 0:
            fail(f"extras.{key} не может иметь отрицательную price")

    final_output_dir = args.output.resolve()
    if final_output_dir.exists() and not args.force:
        fail(f"output already exists: {final_output_dir}; use --force")
    final_output_dir.parent.mkdir(parents=True, exist_ok=True)
    output_dir = Path(tempfile.mkdtemp(prefix=f".{final_output_dir.name}-build-", dir=final_output_dir.parent))
    output_dir.chmod(0o755)
    published = False

    try:
        shutil.copytree(TEMPLATE_ROOT / "assets", output_dir / "assets")
        shutil.copy2(TEMPLATE_ROOT / "index.html", output_dir / "index.html")

        html_path = output_dir / "index.html"
        js_path = output_dir / "assets" / "app.js"
        css_path = output_dir / "assets" / "styles.css"

        html = html_path.read_text(encoding="utf-8")
        html = apply_html_config(html, config)
        html_path.write_text(html, encoding="utf-8")

        app_js = js_path.read_text(encoding="utf-8")
        service_keys = config.get("enabled_services", SERVICE_KEYS)
        app_js = regenerate_js_config(app_js, prices, extras, service_keys)
        app_js = app_js.replace("detailpro_demo", config["business"]["telegram"].lstrip("@"))
        app_js = app_js.replace("'Заявка с сайта DetailPro'", js_string(f"Заявка с сайта {config['business']['name']}"))
        js_path.write_text(app_js, encoding="utf-8")

        css = css_path.read_text(encoding="utf-8")
        css = replace_colors(css, config.get("colors", {}))
        css_path.write_text(css, encoding="utf-8")

        copied, missing, image_rewrites = copy_images(output_dir, config_path, config.get("images", {}))
        if image_rewrites:
            html = html_path.read_text(encoding="utf-8")
            html = rewrite_image_references(html, image_rewrites, canonical_url)
            html_path.write_text(html, encoding="utf-8")

        leftovers = []
        generated_files = {
            "index.html": html_path.read_text(encoding="utf-8"),
            "assets/app.js": js_path.read_text(encoding="utf-8"),
        }
        for filename, generated in generated_files.items():
            for marker in ("detailpro_demo", "+375290000000", "Демонстрационный шаблон"):
                if marker in generated:
                    leftovers.append(f"{filename}: {marker}")
        if leftovers:
            fail("в сгенерированных файлах остались демо-значения: " + ", ".join(leftovers))

        with generation_lock(final_output_dir):
            backup_dir = None
            if final_output_dir.exists():
                if not args.force:
                    fail(f"output already exists: {final_output_dir}; use --force")
                backup_dir = final_output_dir.with_name(f".{final_output_dir.name}-backup-{uuid.uuid4().hex}")
                final_output_dir.rename(backup_dir)
            try:
                output_dir.rename(final_output_dir)
            except Exception:
                if backup_dir and backup_dir.exists():
                    backup_dir.rename(final_output_dir)
                raise
            if backup_dir and backup_dir.exists():
                shutil.rmtree(backup_dir)
            published = True
    finally:
        if not published:
            shutil.rmtree(output_dir, ignore_errors=True)

    print(f"OK: generated {final_output_dir}")
    print(f"images replaced: {len(copied)}")
    if missing:
        print("WARNING: image sources not found: " + ", ".join(missing))
    print("Next: replace remaining stock photos, verify prices/services, publish, then run test_template.py against the local URL.")


if __name__ == "__main__":
    main()
