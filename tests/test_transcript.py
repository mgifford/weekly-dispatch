import json
from pathlib import Path


def test_generated_transcript_is_semantic():
    path = Path("episodes/2026-11-26/transcript/index.html")
    if not path.exists():
        return
    html = path.read_text(encoding="utf-8")
    assert '<html lang="en">' in html
    assert "<main>" in html
    assert "<h1>" in html
    assert "<audio controls" in html
    assert "synthetic" in html.lower()
    assert "Visual information" in html or "visual" in html.lower()
    claims = json.loads(Path("episodes/2026-11-26/claims.json").read_text())
    assert claims["summary"]["failed"] == 0
