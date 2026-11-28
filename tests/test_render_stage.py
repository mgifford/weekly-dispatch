"""Rendered-stage behavioural checks (not pixel-perfect baselines).

Run with: pytest -m browser
"""

import json
from pathlib import Path

import pytest

from dispatch.render.video import build_stage_html

pytestmark = pytest.mark.browser
EPISODE = Path("episodes/2026-11-26")


def _data():
    if not (EPISODE / "scenes" / "animation.json").exists():
        pytest.skip("Pilot episode has not been storyboarded.")
    return {
        "episode": json.loads((EPISODE / "episode.json").read_text()),
        "timings": json.loads((EPISODE / "audio" / "timings.json").read_text()),
        "storyboard": json.loads((EPISODE / "scenes" / "storyboard.json").read_text()),
        "animation": json.loads((EPISODE / "scenes" / "animation.json").read_text()),
        "cues": json.loads((EPISODE / "captions" / "cues.json").read_text()),
    }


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
                pytest.skip(f"No Chromium: {exc}")
        yield instance
        instance.close()


def test_stage_has_both_hosts_and_animated_mouths(browser):
    data = _data()
    html = build_stage_html(**data, captions=True)
    page = browser.new_page(viewport={"width": 1280, "height": 720})
    page.set_content(html, wait_until="load")
    page.wait_for_function("() => window.__ready === true")
    assert page.locator(".host").count() == 2
    shapes = set()
    for ms in range(9000, 14000, 180):
        page.evaluate("(t) => window.renderAt(t)", ms)
        shapes.add(page.evaluate("() => document.querySelector(\".host[data-host='devon'] .mouth-shape\").getAttribute('d')"))
    assert len(shapes) > 1, "mouth shapes should change while Devon speaks"
    page.close()


def test_coverage_scene_shows_the_full_grid(browser):
    data = _data()
    html = build_stage_html(**data, captions=True)
    page = browser.new_page(viewport={"width": 1280, "height": 720})
    page.set_content(html, wait_until="load")
    page.wait_for_function("() => window.__ready === true")
    page.evaluate("() => window.renderAt(44000)")
    assert page.locator("#panel").is_visible()
    assert page.locator(".tile").count() == 99
    assert page.locator(".tile.failed").count() == 8
    assert "21.4" in page.locator("#panel").inner_text()
    assert page.locator("#caption-band .text").inner_text().strip() != ""
    page.close()


def test_reduced_motion_keeps_the_camera_still(browser):
    data = _data()
    html = build_stage_html(**data, captions=False, reduced_motion=True)
    page = browser.new_page(viewport={"width": 1280, "height": 720})
    page.set_content(html, wait_until="load")
    page.wait_for_function("() => window.__ready === true")
    transforms = set()
    for ms in (10000, 30000, 50000):
        page.evaluate("(t) => window.renderAt(t)", ms)
        transforms.add(page.evaluate("() => document.querySelector('.world').style.transform"))
    assert len(transforms) == 1
    assert transforms.pop().startswith("translate(0vw")
    assert page.locator(".caption-band").is_hidden()
    page.close()
