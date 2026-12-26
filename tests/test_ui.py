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


def _dashboard(browser, server, **options):
    context = browser.new_context(**{"viewport": {"width": 1280, "height": 900}, **options})
    page = context.new_page()
    problems = []
    page.on("console", lambda message: problems.append(message.text) if "Content Security" in message.text else None)
    page.on("pageerror", lambda error: problems.append(str(error)))
    page.goto(server.url + "/dashboard", wait_until="networkidle")
    return context, page, problems


def test_claim_review_updates_in_place(browser, review_server):
    context, page, problems = _dashboard(browser, review_server)
    assert page.locator("#windows-list table").count() == 1
    page.evaluate("() => { document.querySelector('audio').dataset.kept = 'yes'; }")
    page.fill("#reviewer", "Test Reviewer")

    page.click("button[aria-label='Reject claim c08']")
    page.wait_for_selector("#claim-message-c08")
    page.wait_for_function("() => document.activeElement.name === 'note-c08'")
    assert page.get_attribute("[name='note-c08']", "aria-invalid") == "true"

    page.fill("[name='note-c08']", "Overstated")
    page.focus("button[aria-label='Reject claim c08']")
    page.keyboard.press("Enter")
    page.wait_for_function("() => document.activeElement.id === 'claim-review-c08'")
    assert "human review: rejected (Test Reviewer)" in page.inner_text("#claim-review-c08")
    assert "3 need review" in page.inner_text("#episode-status")
    assert page.input_value("#reviewer") == "Test Reviewer"
    # The players are not replaced, so a review never interrupts playback.
    assert page.evaluate("() => document.querySelector('audio').dataset.kept") == "yes"
    assert problems == []
    context.close()


def test_episode_review_reports_errors_and_result(browser, review_server):
    context, page, problems = _dashboard(browser, review_server)
    page.click("text=Approve audio")
    page.wait_for_function("() => document.activeElement.id === 'confirm_audio'")
    assert "Confirm" in page.inner_text("#review-message")
    page.fill("#review-note", "Test block")
    page.click("text=Block production")
    page.wait_for_function("() => document.activeElement.id === 'review-message'")
    assert "Recorded: blocked" in page.inner_text("#review-message")
    assert "blocked" in page.inner_text("#summary")
    assert problems == []
    context.close()


def test_enter_in_a_text_field_never_records_a_decision(browser, review_server):
    context, page, _ = _dashboard(browser, review_server)
    before = (review_server.episode / "episode.json").read_bytes()
    page.check("#confirm_audio")
    for selector in ("#reviewer", "[name='note-c08']"):
        page.focus(selector)
        page.keyboard.press("Enter")
    page.wait_for_timeout(300)
    assert page.url.endswith("/dashboard")
    assert (review_server.episode / "episode.json").read_bytes() == before
    context.close()


def test_unreachable_server_is_announced(browser, review_server):
    context, page, _ = _dashboard(browser, review_server)
    context.set_offline(True)
    page.click("button[aria-label='Approve claim c08']")
    page.wait_for_function("() => document.querySelector('#dash-error').textContent.includes('Could not reach')")
    assert page.get_attribute("#dash-error", "role") == "alert"
    context.close()


def test_dashboard_works_without_javascript(browser, review_server):
    context, page, _ = _dashboard(browser, review_server, java_script_enabled=False)
    page.fill("#reviewer", "Test Reviewer")
    page.click("button[aria-label='Reject claim c08']")
    assert page.title().startswith("Error: ")
    page.fill("[name='note-c08']", "Overstated")
    page.click("button[aria-label='Reject claim c08']")
    assert "human review: rejected (Test Reviewer)" in page.inner_text("#claim-review-c08")
    page.click("text=Load reporting windows")
    assert "run-1" in page.inner_text("#windows-list")
    context.close()


@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_dashboard_states_have_no_axe_violations_or_overflow(browser, review_server, scheme):
    context, page, _ = _dashboard(
        browser, review_server, viewport={"width": 320, "height": 720}, color_scheme=scheme, bypass_csp=True
    )
    page.click("text=Block production")
    page.wait_for_selector("#review-note[aria-invalid]")
    page.click("button[aria-label='Approve claim c08']")
    page.wait_for_function("() => document.activeElement.id === 'claim-review-c08'")
    result = _axe(page)
    assert result["violations"] == [], [v["id"] for v in result["violations"]]
    overflow = page.evaluate("() => document.documentElement.scrollWidth - window.innerWidth")
    assert overflow <= 1, f"horizontal overflow at 320px: {overflow}px"
    context.close()
