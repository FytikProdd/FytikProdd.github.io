#!/usr/bin/env python3
"""Repeatable smoke tests for adapt_template.py."""

import json
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ADAPTER = ROOT / "adapt_template.py"
EXAMPLE_CONFIG = ROOT / "client.config.example.json"


def load_config():
    return json.loads(EXAMPLE_CONFIG.read_text(encoding="utf-8"))


def write_config(directory, config):
    path = directory / "client.config.json"
    path.write_text(json.dumps(config, ensure_ascii=False), encoding="utf-8")
    return path


def run_adapter(config_path, output_dir):
    return subprocess.run(
        [sys.executable, str(ADAPTER), str(config_path), "--output", str(output_dir), "--force"],
        capture_output=True,
        text=True,
        check=False,
    )




def run_validator(site_dir, production=False):
    command = [sys.executable, str(ROOT / "validate_client_site.py"), str(site_dir)]
    if production:
        command.append("--production")
    return subprocess.run(command, capture_output=True, text=True, check=False)


def assert_contains(path, needle):
    content = path.read_text(encoding="utf-8")
    assert needle in content, f"{needle!r} not found in {path}"


def assert_not_contains(path, needle):
    content = path.read_text(encoding="utf-8")
    assert needle not in content, f"unexpected {needle!r} in {path}"


def main():
    with tempfile.TemporaryDirectory(prefix="detailpro-adapter-test-") as temp:
        temp_dir = Path(temp)

        config = load_config()
        config_path = write_config(temp_dir, config)
        output = temp_dir / "generated"
        result = run_adapter(config_path, output)
        assert result.returncode == 0, result.stderr

        html = output / "index.html"
        app_js = output / "assets" / "app.js"
        css = output / "assets" / "styles.css"
        assert_contains(html, "ShineLab")
        assert_contains(html, "tel:+375291234567")
        assert_contains(html, "https://t.me/shinelab_minsk")
        assert_contains(app_js, "https://t.me/shinelab_minsk")
        assert_contains(app_js, "Заявка с сайта ShineLab")
        assert_contains(css, "--accent: #2878ff;")
        output_mode = stat.S_IMODE(output.stat().st_mode)
        assert output_mode & 0o005, oct(output_mode)
        for artifact in (html, app_js):
            assert_not_contains(artifact, "detailpro_demo")
            assert_not_contains(artifact, "+375290000000")
            assert_not_contains(artifact, "Демонстрационный шаблон")

        renamed = load_config()
        renamed["packages"][0]["name"] = "City Wash"
        renamed["packages"][0]["price"] = 70
        renamed["packages"][1]["name"] = "Sale Ready"
        renamed["packages"][1]["price"] = 430
        renamed["packages"][2]["name"] = "Armor Plus"
        renamed["packages"][2]["price"] = 820
        renamed["prices"].update({"wash": 70, "interior": 320, "ppf": 1800})
        renamed_path = write_config(temp_dir, renamed)
        renamed_output = temp_dir / "renamed"
        result = run_adapter(renamed_path, renamed_output)
        assert result.returncode == 0, result.stderr
        renamed_html = renamed_output / "index.html"
        renamed_js = renamed_output / "assets" / "app.js"
        for text in ('data-package="City Wash"', 'data-package-price="от 430 BYN"', 'data-package="Armor Plus"'):
            assert_contains(renamed_html, text)
        assert_contains(renamed_js, 'wash: { label: "Детейлинг-мойка", base: 70 }')
        assert_contains(renamed_js, 'ppf: { label: "Оклейка PPF", base: 1800 }')

        limited = load_config()
        limited["enabled_services"] = ["wash", "interior", "presale"]
        limited_path = write_config(temp_dir, limited)
        limited_output = temp_dir / "limited"
        result = run_adapter(limited_path, limited_output)
        assert result.returncode == 0, result.stderr
        limited_html = (limited_output / "index.html").read_text(encoding="utf-8")
        limited_js = (limited_output / "assets" / "app.js").read_text(encoding="utf-8")
        assert limited_html.count('class="service-card') == 3
        assert limited_html.count("<option value=") == 3
        assert 'data-select-service="ppf"' not in limited_html
        assert "ppf:" not in limited_js
        assert 'data-select-service="soundproof"' not in limited_html
        assert "soundproof:" not in limited_js
        assert "Мойка · химчистка · предпродажная подготовка" in limited_html
        assert "PPF + полировка" not in limited_html
        assert "<strong>Детейлинг-мойка</strong>" in limited_html

        endpointed = load_config()
        endpointed["integrations"]["lead_endpoint"] = "http://localhost:8787"
        endpointed_path = write_config(temp_dir, endpointed)
        endpointed_output = temp_dir / "endpointed"
        result = run_adapter(endpointed_path, endpointed_output)
        assert result.returncode == 0, result.stderr
        endpointed_html = (endpointed_output / "index.html").read_text(encoding="utf-8")
        assert 'data-lead-endpoint="http://localhost:8787"' in endpointed_html
        assert ">Отправить заявку</button>" in endpointed_html
        assert "Заявка отправляется напрямую менеджеру студии" in endpointed_html

        seoed = load_config()
        seoed["seo"]["canonical_url"] = "https://client.example/detailing/"
        seoed["seo"]["robots"] = "index,follow"
        seoed_path = write_config(temp_dir, seoed)
        seoed_output = temp_dir / "seoed"
        result = run_adapter(seoed_path, seoed_output)
        assert result.returncode == 0, result.stderr
        seoed_html = (seoed_output / "index.html").read_text(encoding="utf-8")
        assert '<meta name="robots" content="index,follow">' in seoed_html
        assert '<meta property="og:url" content="https://client.example/detailing/">' in seoed_html
        assert '<link rel="canonical" href="https://client.example/detailing/">' in seoed_html
        assert '<meta property="og:image" content="https://client.example/detailing/assets/img/2-150337678035.webp">' in seoed_html
        assert '"url": "https://client.example/detailing/"' in seoed_html

        validation = run_validator(seoed_output, production=True)
        assert validation.returncode == 0, validation.stderr

        reordered_canonical_html_path = seoed_output / "index.html"
        reordered_canonical_html = reordered_canonical_html_path.read_text(encoding="utf-8")
        original_canonical = '<link rel="canonical" href="https://client.example/detailing/">'
        assert original_canonical in reordered_canonical_html
        reordered_canonical_html_path.write_text(
            reordered_canonical_html.replace(original_canonical, '<link href="https://client.example/detailing/" rel="canonical">'),
            encoding="utf-8",
        )
        validation = run_validator(seoed_output, production=True)
        assert validation.returncode == 0, validation.stderr

        valid_seoed_html = reordered_canonical_html_path.read_text(encoding="utf-8")
        absolute_og = '<meta property="og:image" content="https://client.example/detailing/assets/img/2-150337678035.webp">'
        assert absolute_og in valid_seoed_html
        reordered_canonical_html_path.write_text(
            valid_seoed_html.replace(absolute_og, '<meta property="og:image" content="assets/img/2-150337678035.webp">'),
            encoding="utf-8",
        )
        validation = run_validator(seoed_output, production=True)
        assert validation.returncode != 0
        assert "og:image должен быть абсолютным HTTPS URL" in validation.stderr

        og_url_tag = '<meta property="og:url" content="https://client.example/detailing/">'
        assert og_url_tag in valid_seoed_html
        reordered_canonical_html_path.write_text(valid_seoed_html.replace(og_url_tag + "\n  ", ""), encoding="utf-8")
        validation = run_validator(seoed_output, production=True)
        assert validation.returncode != 0
        assert "production-версия без og:url" in validation.stderr

        reordered_canonical_html_path.write_text(
            valid_seoed_html.replace(og_url_tag, '<meta property="og:url" content="https://client.example/other/">'),
            encoding="utf-8",
        )
        validation = run_validator(seoed_output, production=True)
        assert validation.returncode != 0
        assert "og:url не совпадает с canonical" in validation.stderr
        reordered_canonical_html_path.write_text(valid_seoed_html, encoding="utf-8")

        homepage_html = valid_seoed_html.replace(
            '<link href="https://client.example/detailing/" rel="canonical">',
            '<link href="https://client.example" rel="canonical">',
        ).replace(
            og_url_tag,
            '<meta property="og:url" content="https://client.example/">',
        ).replace(
            absolute_og,
            '<meta property="og:image" content="https://client.example/assets/img/2-150337678035.webp">',
        )
        reordered_canonical_html_path.write_text(homepage_html, encoding="utf-8")
        validation = run_validator(seoed_output, production=True)
        assert validation.returncode == 0, validation.stderr
        reordered_canonical_html_path.write_text(valid_seoed_html, encoding="utf-8")

        demo_validation = run_validator(ROOT)
        assert demo_validation.returncode != 0
        assert "detailpro_demo" in demo_validation.stderr
        assert "+375 29 000-00-00" in demo_validation.stderr
        assert "Минск, адрес студии" in demo_validation.stderr

        cdn_og = load_config()
        cdn_og["seo"]["canonical_url"] = "https://client.example/detailing/"
        cdn_og["seo"]["robots"] = "index,follow"
        cdn_og["seo"]["og_image"] = "https://cdn.example.com/assets/img/external-preview.jpg"
        cdn_og_path = write_config(temp_dir, cdn_og)
        cdn_og_output = temp_dir / "cdn-og"
        result = run_adapter(cdn_og_path, cdn_og_output)
        assert result.returncode == 0, result.stderr
        validation = run_validator(cdn_og_output, production=True)
        assert validation.returncode == 0, validation.stderr

        local_og = load_config()
        local_og["seo"]["canonical_url"] = "https://client.example/detailing/"
        local_og["seo"]["robots"] = "index,follow"
        local_og["seo"]["og_image"] = "images/og-preview.jpg"
        local_og_path = write_config(temp_dir, local_og)
        local_og_output = temp_dir / "local-og"
        result = run_adapter(local_og_path, local_og_output)
        assert result.returncode == 0, result.stderr
        validation = run_validator(local_og_output, production=True)
        assert validation.returncode != 0
        assert "images/og-preview.jpg" in validation.stderr
        (local_og_output / "images").mkdir()
        (local_og_output / "images/og-preview.jpg").write_bytes(b"og")
        validation = run_validator(local_og_output, production=True)
        assert validation.returncode == 0, validation.stderr

        robots_none = load_config()
        robots_none["seo"]["canonical_url"] = "https://client.example/detailing/"
        robots_none["seo"]["robots"] = "none"
        robots_none_path = write_config(temp_dir, robots_none)
        robots_none_output = temp_dir / "robots-none"
        result = run_adapter(robots_none_path, robots_none_output)
        assert result.returncode == 0, result.stderr
        validation = run_validator(robots_none_output, production=True)
        assert validation.returncode != 0
        assert "none" in validation.stderr

        manual_production = load_config()
        manual_production["seo"]["robots"] = "index,follow"
        manual_production["seo"]["og_image"] = "https://client.example/assets/img/missing-preview.jpg"
        manual_production_path = write_config(temp_dir, manual_production)
        manual_production_output = temp_dir / "manual-production"
        result = run_adapter(manual_production_path, manual_production_output)
        assert result.returncode == 0, result.stderr
        validation = run_validator(manual_production_output, production=True)
        assert validation.returncode != 0
        assert "canonical" in validation.stderr

        empty_meta = temp_dir / "empty-meta"
        (empty_meta / "assets").mkdir(parents=True)
        (empty_meta / "assets/app.js").write_text("", encoding="utf-8")
        (empty_meta / "assets/styles.css").write_text("", encoding="utf-8")
        (empty_meta / "index.html").write_text(
            '<html><head>'
            '<meta property="og:image" content="">'
            '<meta name="robots" content=" ">'
            '<link rel="canonical" href="https://client.example/detailing/">'
            '</head><body></body></html>',
            encoding="utf-8",
        )
        validation = run_validator(empty_meta, production=True)
        assert validation.returncode != 0
        assert "og:image" in validation.stderr
        assert "robots" in validation.stderr

        og_only = load_config()
        og_only["seo"]["og_image"] = "https://cdn.example/og-preview.jpg"
        og_only_path = write_config(temp_dir, og_only)
        og_only_output = temp_dir / "og-only"
        result = run_adapter(og_only_path, og_only_output)
        assert result.returncode == 0, result.stderr
        assert_contains(og_only_output / "index.html", '<meta property="og:image" content="https://cdn.example/og-preview.jpg">')

        reordered = load_config()
        reordered["packages"][0]["name"] = "Deep Reset"
        reordered["packages"][0]["price"] = 111
        reordered["packages"][1]["name"] = "Interior Reset"
        reordered["packages"][1]["price"] = 222
        reordered["packages"][2]["name"] = "Armor"
        reordered["packages"][2]["price"] = 333
        reordered_path = write_config(temp_dir, reordered)
        reordered_output = temp_dir / "reordered"
        result = run_adapter(reordered_path, reordered_output)
        assert result.returncode == 0, result.stderr
        reordered_html = (reordered_output / "index.html").read_text(encoding="utf-8")
        assert 'data-package="Deep Reset" data-package-price="от 111 BYN"' in reordered_html
        assert 'data-package="Interior Reset" data-package-price="от 222 BYN"' in reordered_html
        assert 'data-package="Armor" data-package-price="от 333 BYN"' in reordered_html
        assert reordered_html.index('data-package="Deep Reset"') < reordered_html.index('data-package="Interior Reset"') < reordered_html.index('data-package="Armor"')

        custom_extras = load_config()
        custom_extras["extras"] = {
            "ceramic_boost": {"label": "усиленный кварцевый состав", "price": 90},
            "glass": {"label": "полировка стёкол", "price": 70},
        }
        extras_path = write_config(temp_dir, custom_extras)
        extras_output = temp_dir / "extras"
        result = run_adapter(extras_path, extras_output)
        assert result.returncode == 0, result.stderr
        extras_html = (extras_output / "index.html").read_text(encoding="utf-8")
        extras_js = (extras_output / "assets" / "app.js").read_text(encoding="utf-8")
        assert 'value="ceramic_boost"> усиленный кварцевый состав' in extras_html
        assert 'value="wax"' not in extras_html
        assert 'ceramic_boost: { label: "усиленный кварцевый состав", price: 90 }' in extras_js

        photo_dir = temp_dir / "photos"
        photo_dir.mkdir()
        (photo_dir / "real-polishing.jpg").write_bytes(b"jpg-demo-bytes")
        (photo_dir / "real-hero.png").write_bytes(b"png-demo-bytes")
        imaged = load_config()
        imaged["images"] = {
            "assets/img/pexels-5233261.webp": "photos/real-polishing.jpg",
            "assets/img/2-150337678035.webp": "photos/real-hero.png",
        }
        imaged_path = write_config(temp_dir, imaged)
        imaged_output = temp_dir / "imaged"
        result = run_adapter(imaged_path, imaged_output)
        assert result.returncode == 0, result.stderr
        imaged_html = (imaged_output / "index.html").read_text(encoding="utf-8")
        assert (imaged_output / "assets/img/pexels-5233261.jpg").read_bytes() == b"jpg-demo-bytes"
        assert (imaged_output / "assets/img/2-150337678035.png").read_bytes() == b"png-demo-bytes"
        assert not (imaged_output / "assets/img/pexels-5233261.webp").exists()
        assert not (imaged_output / "assets/img/2-150337678035.webp").exists()
        assert "assets/img/pexels-5233261.jpg" in imaged_html
        assert "assets/img/2-150337678035.png" in imaged_html
        assert "assets/img/pexels-5233261.webp" not in imaged_html
        assert "assets/img/2-150337678035.webp" not in imaged_html

        legacy_jpg = load_config()
        legacy_jpg["images"] = {
            "assets/img/pexels-5233261.jpg": "photos/real-polishing.jpg",
        }
        legacy_path = write_config(temp_dir, legacy_jpg)
        legacy_output = temp_dir / "legacy-jpg"
        result = run_adapter(legacy_path, legacy_output)
        assert result.returncode == 0, result.stderr
        legacy_html = (legacy_output / "index.html").read_text(encoding="utf-8")
        assert (legacy_output / "assets/img/pexels-5233261.jpg").read_bytes() == b"jpg-demo-bytes"
        assert not (legacy_output / "assets/img/pexels-5233261.webp").exists()
        assert "assets/img/pexels-5233261.jpg" in legacy_html
        assert "assets/img/pexels-5233261.webp" not in legacy_html

        legacy_og = load_config()
        legacy_og["seo"]["canonical_url"] = "https://client.example/detailing/"
        legacy_og["seo"]["og_image"] = "assets/img/pexels-5233261.jpg"
        legacy_og["images"] = {
            "assets/img/pexels-5233261.jpg": "photos/real-hero.png",
        }
        legacy_og_path = write_config(temp_dir, legacy_og)
        legacy_og_output = temp_dir / "legacy-og"
        result = run_adapter(legacy_og_path, legacy_og_output)
        assert result.returncode == 0, result.stderr
        legacy_og_html = (legacy_og_output / "index.html").read_text(encoding="utf-8")
        assert '<meta property="og:image" content="https://client.example/detailing/assets/img/pexels-5233261.png">' in legacy_og_html
        assert (legacy_og_output / "assets/img/pexels-5233261.png").exists()

        (photo_dir / "real-polishing.webp").write_bytes(b"webp-demo-bytes")
        legacy_og_webp = load_config()
        legacy_og_webp["seo"]["canonical_url"] = "https://client.example/detailing/"
        legacy_og_webp["seo"]["og_image"] = "assets/img/pexels-5233261.jpg"
        legacy_og_webp["images"] = {
            "assets/img/pexels-5233261.webp": "photos/real-polishing.webp",
        }
        legacy_og_webp_path = write_config(temp_dir, legacy_og_webp)
        legacy_og_webp_output = temp_dir / "legacy-og-webp"
        result = run_adapter(legacy_og_webp_path, legacy_og_webp_output)
        assert result.returncode == 0, result.stderr
        legacy_og_webp_html = (legacy_og_webp_output / "index.html").read_text(encoding="utf-8")
        assert '<meta property="og:image" content="https://client.example/detailing/assets/img/pexels-5233261.webp">' in legacy_og_webp_html
        assert (legacy_og_webp_output / "assets/img/pexels-5233261.webp").read_bytes() == b"webp-demo-bytes"

        external_og = load_config()
        external_og["seo"]["canonical_url"] = "https://client.example/detailing/"
        external_og["seo"]["og_image"] = "https://cdn.example.com/assets/img/pexels-5233261.jpg"
        external_og["images"] = {
            "assets/img/pexels-5233261.jpg": "photos/real-hero.png",
        }
        external_og_path = write_config(temp_dir, external_og)
        external_og_output = temp_dir / "external-og"
        result = run_adapter(external_og_path, external_og_output)
        assert result.returncode == 0, result.stderr
        external_og_html = (external_og_output / "index.html").read_text(encoding="utf-8")
        assert '<meta property="og:image" content="https://cdn.example.com/assets/img/pexels-5233261.jpg">' in external_og_html
        assert 'src="assets/img/pexels-5233261.png"' in external_og_html

        locked_output = temp_dir / "locked-site"
        lock_path = temp_dir / ".locked-site.lock"
        lock_path.write_text("other process", encoding="utf-8")
        result = run_adapter(config_path, locked_output)
        assert result.returncode != 0, "generation unexpectedly succeeded with an existing lock"
        assert "уже выполняется другая генерация" in result.stderr
        assert not locked_output.exists()
        lock_path.unlink()

        invalid_cases = [
            ("phone_href", lambda item: item["business"].update(phone_href="+375-abc"), "phone_href"),
            ("price_key", lambda item: item["prices"].update(ppff=100), "неизвестные ключи prices"),
            ("color", lambda item: item["colors"].update(accent="red"), "HEX"),
            ("color_key", lambda item: item["colors"].update(accent2="#2878ff"), "неизвестные ключи colors"),
            ("color_type", lambda item: item.update(colors=[]), "colors должен быть объектом"),
            ("package_features", lambda item: item["packages"][0].update(features="мойка"), "features должен быть непустым списком строк"),
            ("image_path", lambda item: item.update(images={"../x.jpg": "x.jpg"}), "небезопасный путь"),
            ("image_scope", lambda item: item.update(images={"assets/app.js": "x.jpg"}), "assets/img/"),
            ("image_missing_target", lambda item: item.update(images={"assets/img/not-in-template.jpg": "x.jpg"}), "не найдено в шаблоне"),
            ("image_type", lambda item: item.update(images=[]), "config.images"),
            ("extra_key", lambda item: item.update(extras={"bad-key": {"label": "x", "price": 10}}), "валидным JS-идентификатором"),
            ("endpoint", lambda item: item["integrations"].update(lead_endpoint="http://example.com/worker"), "HTTPS URL"),
            ("canonical", lambda item: item["seo"].update(canonical_url="http://client.example/"), "seo.canonical_url"),
            ("canonical_slash", lambda item: item["seo"].update(canonical_url="https://client.example/detailing"), "заканчиваться на /"),
            ("og_image", lambda item: item["seo"].update(og_image="../secret.jpg"), "seo.og_image"),
            ("og_image_without_canonical", lambda item: item["seo"].update(og_image="assets/img/2-150337678035.webp"), "требует seo.canonical_url"),
        ]
        for name, mutate, expected_error in invalid_cases:
            invalid = load_config()
            mutate(invalid)
            invalid_path = write_config(temp_dir, invalid)
            invalid_output = temp_dir / f"invalid-{name}"
            result = run_adapter(invalid_path, invalid_output)
            assert result.returncode != 0, f"{name}: invalid config unexpectedly passed"
            assert expected_error in result.stderr, f"{name}: {expected_error!r} not found in {result.stderr}"

        preserved_output = temp_dir / "preserved-client-site"
        preserved_output.mkdir()
        sentinel = preserved_output / "manual-edit.txt"
        sentinel.write_text("do not lose me", encoding="utf-8")
        invalid_services = load_config()
        invalid_services["enabled_services"] = ["wash", "unknown-service"]
        invalid_path = write_config(temp_dir, invalid_services)
        result = run_adapter(invalid_path, preserved_output)
        assert result.returncode != 0, "invalid enabled_services unexpectedly passed"
        assert sentinel.read_text(encoding="utf-8") == "do not lose me", "failed regeneration deleted the existing client site"

    print("OK: adapter smoke tests passed")


if __name__ == "__main__":
    main()
