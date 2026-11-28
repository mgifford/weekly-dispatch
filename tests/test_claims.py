from dispatch.data.aggregate import build_weekly_evidence
from dispatch.editorial.episode import verify_claims
from tests.test_aggregate import FakeAdapter


def _evidence(mini_report, mini_report_prev):
    return build_weekly_evidence(
        end="2026-11-26", days=2,
        adapter=FakeAdapter({"2026-11-25": mini_report_prev, "2026-11-26": mini_report}),
    )


def _claim(**overrides):
    claim = {
        "id": "c01", "turn_id": "t01", "claim_text": "x", "type": "measured",
        "metric": "coverage.urls_failed", "value": 1, "unit": "pages", "tolerance": 0.0,
        "evidence_ids": ["dap-2026-11-26-summary-coverage"],
        "verification": {"status": "pending", "method": "metric_match"},
    }
    claim.update(overrides)
    return claim


def test_verified_when_metric_matches(mini_report, mini_report_prev):
    evidence = _evidence(mini_report, mini_report_prev)
    claims, summary = verify_claims([_claim()], evidence)
    assert claims[0]["verification"]["status"] == "verified"
    assert summary["verified"] == 1
    assert summary["review_required"] == 0
    assert summary["failed"] == 0


def test_failed_when_value_does_not_match(mini_report, mini_report_prev):
    evidence = _evidence(mini_report, mini_report_prev)
    claims, summary = verify_claims([_claim(value=7)], evidence)
    assert claims[0]["verification"]["status"] == "failed"
    assert summary["failed"] == 1


def test_tolerance_allows_rounded_spoken_number(mini_report, mini_report_prev):
    evidence = _evidence(mini_report, mini_report_prev)
    claims, _ = verify_claims(
        [_claim(metric="coverage.latest_page_loads_unmeasured", value=950_000, tolerance=0.1)], evidence
    )
    assert claims[0]["verification"]["status"] == "verified"


def test_missing_evidence_fails(mini_report, mini_report_prev):
    evidence = _evidence(mini_report, mini_report_prev)
    claims, _ = verify_claims([_claim(evidence_ids=["does-not-exist"])], evidence)
    assert claims[0]["verification"]["status"] == "failed"


def test_interpretation_needs_human(mini_report, mini_report_prev):
    evidence = _evidence(mini_report, mini_report_prev)
    claims, _ = verify_claims([_claim(type="interpretation", metric=None)], evidence)
    assert claims[0]["verification"]["status"] == "review_required"
