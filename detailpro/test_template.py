#!/usr/bin/env python3
"""Быстрая проверка шаблона после адаптации под клиента.

Запуск:
  python3 test_template.py http://localhost:8080/detailpro/

Требуется Python-пакет playwright и локально установленный Chrome/Chromium.
"""

from glob import glob
from pathlib import Path
import json
import sys

from playwright.sync_api import sync_playwright

URL = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8080/detailpro/"
OUT = Path(__file__).parent / "test-shots"
OUT.mkdir(exist_ok=True)


def chrome_path():
    candidates = sorted(glob("/opt/.devin/chrome/chrome/linux-*/chrome-linux64/chrome"))
    candidates += [
        "/usr/bin/google-chrome-stable",
        "/usr/bin/google-chrome",
        "/opt/google/chrome/chrome",
        "/usr/bin/chromium-browser",
        "/usr/bin/chromium",
    ]
    for candidate in candidates:
        if Path(candidate).exists():
            return candidate
    raise SystemExit("Chrome/Chromium не найден")


def check_viewport(browser, name, width, height):
    page = browser.new_page(viewport={"width": width, "height": height})
    errors = []
    page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    response = page.goto(URL, wait_until="domcontentloaded")
    page.wait_for_timeout(900)

    page.evaluate(
        """async () => {
            const serviceGrid = document.querySelector('.service-grid');
            if (serviceGrid) {
                serviceGrid.scrollIntoView({ block: 'center' });
                await new Promise((resolve) => setTimeout(resolve, 150));
                for (let x = 0; x <= serviceGrid.scrollWidth; x += 250) {
                    serviceGrid.scrollTo(x, 0);
                    await new Promise((resolve) => setTimeout(resolve, 45));
                }
            }
            for (let y = 0; y < document.documentElement.scrollHeight; y += 420) {
                scrollTo(0, y);
                await new Promise((resolve) => setTimeout(resolve, 45));
            }
        }"""
    )
    page.wait_for_timeout(1500)

    initial_hidden_estimate = page.locator("#hidden-estimate").input_value()
    page.locator("#service").focus()
    page.keyboard.press("Tab")
    radio_focus = page.evaluate(
        """() => ({
            tag: document.activeElement && document.activeElement.type,
            outlineWidth: document.activeElement && document.activeElement.nextElementSibling
                ? getComputedStyle(document.activeElement.nextElementSibling).outlineWidth
                : "0px"
        })"""
    )
    page.locator('[data-package="Deep Reset"]').click()
    package_estimate = page.locator("#hidden-estimate").input_value()
    page.wait_for_timeout(2200)
    anchor_metrics = page.evaluate(
        """() => ({
            bookingTop: document.querySelector('#booking').getBoundingClientRect().top,
            headerBottom: document.querySelector('.site-header').getBoundingClientRect().bottom,
            bookingTitleTop: document.querySelector('#booking h3').getBoundingClientRect().top,
            inputFontSize: getComputedStyle(document.querySelector('#booking input[name="contact"]')).fontSize,
            textareaFontSize: getComputedStyle(document.querySelector('#booking textarea')).fontSize
        })"""
    )

    page.select_option("#service", "ppf")
    page.locator(".segmented label").nth(2).click()
    page.locator(".check-row").first.click()

    result = page.evaluate(
        """() => ({
            scrollWidth: document.documentElement.scrollWidth,
            clientWidth: document.documentElement.clientWidth,
            height: document.documentElement.scrollHeight,
            brokenImages: [...document.images]
                .filter((img) => !img.complete || !img.naturalWidth)
                .map((img) => img.getAttribute("src")),
            cards: document.querySelectorAll(".service-card").length,
            quickStripFocusable: document.querySelector(".quick-strip-inner").getAttribute("tabindex") === "0",
            decorativePackageNumbersHidden: [...document.querySelectorAll(".package-number")].every((node) => node.getAttribute("aria-hidden") === "true" && !node.textContent.trim()),
            mobileBarVisible: getComputedStyle(document.querySelector(".mobile-action-bar")).display !== "none",
            resources: performance.getEntriesByType("resource").length,
            encodedBytes: performance.getEntriesByType("resource")
                .reduce((sum, item) => sum + (item.encodedBodySize || 0), 0)
        })"""
    )
    result.update(
        estimate=page.text_content("#estimate").strip(),
        initialHiddenEstimate=initial_hidden_estimate,
        packageEstimate=package_estimate,
        hiddenEstimate=page.locator("#hidden-estimate").input_value(),
        selectedEstimateVisible=page.locator("#selected-estimate").is_visible(),
        consentVisible=page.locator(".form-consent").is_visible(),
        radioFocusType=radio_focus["tag"],
        radioFocusOutlineWidth=radio_focus["outlineWidth"],
        bookingTop=anchor_metrics["bookingTop"],
        headerBottom=anchor_metrics["headerBottom"],
        bookingTitleTop=anchor_metrics["bookingTitleTop"],
        inputFontSize=anchor_metrics["inputFontSize"],
        textareaFontSize=anchor_metrics["textareaFontSize"],
        consoleErrors=errors,
        httpStatus=response.status if response else None,
    )
    page.screenshot(path=str(OUT / f"{name}-checked.png"))
    page.close()
    return result


with sync_playwright() as playwright:
    browser = playwright.chromium.launch(
        headless=True,
        executable_path=chrome_path(),
        args=["--no-sandbox"],
    )
    report = {
        "desktop": check_viewport(browser, "desktop", 1440, 1000),
        "mobile": check_viewport(browser, "mobile", 390, 844),
    }
    browser.close()

print(json.dumps(report, ensure_ascii=False, indent=2))

failures = []
for viewport, result in report.items():
    if result["httpStatus"] != 200:
        failures.append(f"{viewport}: HTTP {result['httpStatus']}")
    if result["scrollWidth"] != result["clientWidth"]:
        failures.append(f"{viewport}: горизонтальное переполнение")
    if result["brokenImages"]:
        failures.append(f"{viewport}: не загрузились изображения {result['brokenImages']}")
    if result["consoleErrors"]:
        failures.append(f"{viewport}: ошибки консоли {result['consoleErrors']}")
    if result["estimate"] != "от 2380 BYN":
        failures.append(f"{viewport}: неожиданный расчёт {result['estimate']}")
    if result["initialHiddenEstimate"] != "":
        failures.append(f"{viewport}: скрытое поле заявки заполнено до выбора услуги")
    if result["packageEstimate"] != "Пакет: Deep Reset; ориентир: от 390 BYN.":
        failures.append(f"{viewport}: неожиданный пакет в заявке {result['packageEstimate']}")
    if not result["selectedEstimateVisible"]:
        failures.append(f"{viewport}: выбранный расчёт не показан в форме")
    if result["radioFocusType"] != "radio" or result["radioFocusOutlineWidth"] != "2px":
        failures.append(f"{viewport}: нет видимого keyboard focus у класса автомобиля")
    if not result["quickStripFocusable"]:
        failures.append(f"{viewport}: горизонтальная строка цен недоступна с клавиатуры")
    if not result["decorativePackageNumbersHidden"]:
        failures.append(f"{viewport}: декоративные номера пакетов не скрыты от screen readers")
    if not result["consentVisible"]:
        failures.append(f"{viewport}: не показано уведомление об обработке данных формы")
    if result["bookingTop"] < result["headerBottom"] + 8 or result["bookingTitleTop"] < result["headerBottom"] + 8:
        failures.append(f"{viewport}: форма записи уходит под sticky header")
    if result["bookingTop"] > 250:
        failures.append(f"{viewport}: переход к форме записи не доводит её до видимой области")
    if result["inputFontSize"] != "16px" or result["textareaFontSize"] != "16px":
        failures.append(f"{viewport}: поля формы используют слишком мелкий шрифт")

if failures:
    print("\nFAILURES:")
    print("\n".join(failures))
    raise SystemExit(1)

print("\nOK: базовые проверки пройдены")
