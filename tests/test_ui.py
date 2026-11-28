"""Browser accessibility tests. Run with: pytest -m browser"""

import threading
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

from dispatch.server import Handler

pytestmark = pytest.mark.browser
AXE = Path("tests/vendor/axe.min.js")


@pytest.fixture(scope="module")
def server_url():
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()


@pytest.fixture(scope="module")
def browser():
    pytest.importorskip("playwright")
    from playwright.sync_api import sync_playwright

    with sync_playwright() as pw:
        try:
            instance = pw.chromium.launch(channel="chrome", headless=True)
        except Exception:
            try:
                instance = pw.chromium.launch(headless=True)
            except Exception as exc:
                pytest.skip(f"No Chromium available: {exc}")
        yield instance
        instance.close()


def _axe(page):
    page.add_script_tag(content=AXE.read_text(encoding="utf-8"))
    return page.evaluate(
        "async () => await axe.run(document, {runOnly: {type: 'tag', values: ['wcag2a','wcag2aa','wcag21aa','wcag22aa']}})"
    )


def _page(browser, url):
    context = browser.new_context(viewport={"width": 1280, "height": 900}, bypass_csp=True)
    return context, context.new_page()


def test_audition_page_has_no_axe_violations(browser, server_url):
    context, page = _page(browser, server_url)
    page.goto(server_url + "/", wait_until="networkidle")
    result = _axe(page)
    assert result["violations"] == [], [v["id"] for v in result["violations"]]
    context.close()


def test_dashboard_has_no_axe_violations(browser, server_url):
    context, page = _page(browser, server_url)
    page.goto(server_url + "/dashboard", wait_until="networkidle")
    page.wait_for_function("() => document.querySelector('#summary .card') !== null", timeout=30_000)
    result = _axe(page)
    assert result["violations"] == [], [v["id"] for v in result["violations"]]
    context.close()


def test_skip_link_is_first_focus_target(browser, server_url):
    context, page = _page(browser, server_url)
    page.goto(server_url + "/", wait_until="networkidle")
    page.keyboard.press("Tab")
    text = page.evaluate("() => document.activeElement.textContent")
    assert "Skip to main content" in text
    context.close()


def test_dark_mode_has_no_axe_violations(browser, server_url):
    context = browser.new_context(viewport={"width": 1280, "height": 900}, color_scheme="dark", bypass_csp=True)
    page = context.new_page()
    page.goto(server_url + "/dashboard", wait_until="networkidle")
    page.wait_for_function("() => document.querySelector('#summary .card') !== null", timeout=30_000)
    result = _axe(page)
    assert result["violations"] == [], [v["id"] for v in result["violations"]]
    context.close()


def test_forced_colors_and_reflow(browser, server_url):
    context = browser.new_context(viewport={"width": 320, "height": 720}, forced_colors="active", bypass_csp=True)
    page = context.new_page()
    page.goto(server_url + "/", wait_until="networkidle")
    overflow = page.evaluate("() => document.documentElement.scrollWidth - window.innerWidth")
    assert overflow <= 1, f"horizontal overflow at 320px: {overflow}px"
    page.keyboard.press("Tab")
    assert "Skip to main content" in page.evaluate("() => document.activeElement.textContent")
    context.close()
