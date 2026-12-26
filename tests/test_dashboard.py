"""Server-rendered dashboard: markup, form posts, HTMX fragments and refusals."""

import http.client
import json
from urllib.parse import urlencode

import pytest

from dispatch import dashboard

EPISODE = "2026-11-26"


def request(server, method, path, fields=None, headers=None):
    connection = http.client.HTTPConnection("127.0.0.1", server.port, timeout=10)
    body = urlencode({"episode_id": EPISODE, **fields}) if fields is not None else None
    base = {"Content-Type": "application/x-www-form-urlencoded"} if body else {}
    connection.request(method, path, body, {**base, **(headers or {})})
    response = connection.getresponse()
    text = response.read().decode("utf-8")
    connection.close()
    return response, text


def saved(server, name):
    return json.loads((server.episode / name).read_text(encoding="utf-8"))


HTMX = {"HX-Request": "true"}


def test_page_is_complete_without_javascript(review_server):
    response, page = request(review_server, "GET", "/dashboard")
    assert response.status == 200
    assert "One in five listed page loads could not be measured" in page
    assert 'id="claim-review-c08"' in page
    assert "Failed scans: missing data, not failures" in page
    assert 'href="/dashboard?windows=1#windows-heading"' in page
    assert "${" not in page
    assert "run-1" in request(review_server, "GET", "/dashboard?windows=1")[1]


def test_page_without_episodes(review_server, tmp_path, monkeypatch):
    monkeypatch.setattr("dispatch.server.EPISODES_DIR", tmp_path / "none")
    response, page = request(review_server, "GET", "/dashboard")
    assert response.status == 200
    assert "No episode yet." in page


def test_plain_form_post_records_and_redirects(review_server):
    response, _ = request(
        review_server, "POST", "/dashboard/claim", {"decision": "approved:c08", "reviewer": "Test Reviewer"}
    )
    assert response.status == 303
    assert response.getheader("Location") == "/dashboard?reviewer=Test+Reviewer#claim-review-c08"
    claim = next(c for c in saved(review_server, "claims.json")["claims"] if c["id"] == "c08")
    assert claim["review"]["status"] == "approved"
    assert claim["review"]["reviewer"] == "Test Reviewer"


def test_plain_form_error_returns_whole_page_with_typed_text(review_server):
    response, page = request(
        review_server, "POST", "/dashboard/review",
        {"status": "audio_approved", "note": 'Said "hi" <b>', "note-c09": "keep me", "reviewer": "Ana"},
    )
    assert response.status == 422
    assert "<title>Error: " in page
    assert "Said &quot;hi&quot; &lt;b&gt;</textarea>" in page
    assert 'value="keep me"' in page and 'value="Ana"' in page
    assert page.count("autofocus") == 1
    assert saved(review_server, "review.json")["approvals"] == []


def test_htmx_claim_returns_only_changed_fragments(review_server):
    response, fragment = request(
        review_server, "POST", "/dashboard/claim", {"decision": "approved:c08", "reviewer": "T"}, HTMX
    )
    assert response.status == 200
    assert fragment.startswith('<div id="claim-review-c08"')
    assert "human review: approved (T)" in fragment
    assert "3 need review" in fragment
    assert fragment.count('hx-swap-oob="true"') == 2
    assert "<audio" not in fragment and "<html" not in fragment


@pytest.mark.parametrize(
    "path, fields, message",
    [
        ("/dashboard/claim", {"decision": "rejected:c08", "note-c08": " "}, "Add a note"),
        ("/dashboard/review", {"status": "blocked"}, "Add a note"),
        ("/dashboard/review", {"status": "audio_approved"}, "Confirm “I listened"),
        ("/dashboard/review", {"status": "visual_ready", "confirm_visuals": "1"}, "Approve audio before"),
        ("/dashboard/review", {"status": "draft"}, "Choose one of"),
    ],
)
def test_htmx_problems_are_explained_and_not_saved(review_server, path, fields, message):
    before = [saved(review_server, name) for name in ("claims.json", "review.json", "episode.json")]
    response, fragment = request(review_server, "POST", path, fields, HTMX)
    assert response.status == 422
    assert message in fragment
    assert before == [saved(review_server, name) for name in ("claims.json", "review.json", "episode.json")]


def test_measured_claims_cannot_be_reviewed(review_server):
    response, _ = request(review_server, "POST", "/dashboard/claim", {"decision": "approved:c01"}, HTMX)
    assert response.status == 404


@pytest.mark.parametrize("path", ["/dashboard/claim", "/dashboard/review"])
def test_episode_id_cannot_leave_the_episodes_directory(review_server, path):
    fields = {"episode_id": "../..", "decision": "approved:c08", "status": "blocked", "note": "x"}
    assert request(review_server, "POST", path, fields)[0].status == 403


@pytest.mark.parametrize(
    "headers",
    [
        {"Sec-Fetch-Site": "cross-site"},
        {"Sec-Fetch-Site": "same-site"},
        {"Origin": "https://example.com"},
        {"Origin": "null"},
        {"Host": "attacker.example"},
    ],
)
@pytest.mark.parametrize("path", ["/dashboard/claim", "/api/episode/claim", "/api/approve"])
def test_posts_from_other_sites_are_refused(review_server, headers, path):
    response, _ = request(review_server, "POST", path, {"decision": "approved:c08"}, headers)
    assert response.status == 403
    assert saved(review_server, "claims.json")["summary"]["approved_interpretations"] == 0


def test_same_origin_posts_are_accepted(review_server):
    for number, headers in enumerate(({"Origin": review_server.url}, {"Sec-Fetch-Site": "same-origin"}), start=8):
        fields = {"decision": f"approved:c{number:02}"}
        assert request(review_server, "POST", "/dashboard/claim", fields, headers)[0].status == 303


def test_untrusted_text_is_escaped(review_server):
    attack = '"><script>alert(1)</script>'
    claims = saved(review_server, "claims.json")
    claims["claims"][7]["claim_text"] = attack
    (review_server.episode / "claims.json").write_text(json.dumps(claims), encoding="utf-8")
    evidence = saved(review_server, "evidence.json")
    evidence["evidence_index"][0].update(summary=attack, source_url="javascript:alert(1)")
    (review_server.episode / "evidence.json").write_text(json.dumps(evidence), encoding="utf-8")
    page = request(review_server, "GET", "/dashboard?" + urlencode({"reviewer": attack}))[1]
    assert "<script>alert" not in page
    assert 'href="javascript:' not in page
    assert page.count("&lt;script&gt;alert(1)") == 3


def test_seconds_rounding():
    assert dashboard._seconds(87.729) == "1m 27.7s"
    assert dashboard._seconds(59.96) == "1m 0.0s"
    assert dashboard._seconds(None) == "0.0s"
