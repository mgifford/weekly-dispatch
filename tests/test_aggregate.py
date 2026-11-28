from dispatch.data.aggregate import build_weekly_evidence
from dispatch.data.dailydap import WindowData


class FakeAdapter:
    adapter_id = "fake"
    project_url = "https://example.test"
    published_url = "https://example.test/reports"
    base_url = "https://example.test/reports"

    def __init__(self, reports):
        self.reports = reports

    def get_window(self, *, end=None, days=7, start=None, refresh=False):
        dates = sorted(self.reports)
        return WindowData(
            start=dates[0], end=dates[-1], days=days,
            dates=dates, missing=[], reports=self.reports,
            provenance=[{"date": d, "run_id": self.reports[d]["run_id"],
                         "report_status": self.reports[d]["report_status"],
                         "source_url": "https://example.test/report.json", "sha256": "abc"}
                        for d in dates],
        )


def test_coverage_keeps_failed_scan_out_of_findings(mini_report, mini_report_prev):
    evidence = build_weekly_evidence(
        end="2026-11-26", days=2,
        adapter=FakeAdapter({"2026-11-25": mini_report_prev, "2026-11-26": mini_report}),
    )
    coverage = evidence["coverage"]
    assert coverage["urls_processed"] == 3
    assert coverage["urls_failed"] == 1
    assert coverage["urls_succeeded"] == 2
    # 1,000,000 of 1,900,000 listed loads were on the failed scan.
    assert coverage["page_loads_unmeasured"] == 1_000_000
    assert coverage["unmeasured_share_of_listed_loads_percent"] == 52.6
    # The failed URL contributes no findings: 2 + 1 = 3.
    assert evidence["findings"]["latest_total"] == 3
    assert evidence["findings"]["by_impact"]["serious"] == 3


def test_rule_counts_and_metrics(mini_report, mini_report_prev):
    evidence = build_weekly_evidence(
        end="2026-11-26", days=2,
        adapter=FakeAdapter({"2026-11-25": mini_report_prev, "2026-11-26": mini_report}),
    )
    rules = {row["rule"]: row for row in evidence["findings"]["rules"]}
    assert rules["target-size"]["pages"] == 2
    assert rules["target-size"]["instances"] == 3
    assert evidence["verifiable_metrics"]["coverage.urls_failed"] == 1
    assert evidence["verifiable_metrics"]["required_links.compliant"] == 1
    assert evidence["page_weight"]["available_per_url"] is False


def test_missing_day_is_reported_not_zeroed():
    class GapAdapter(FakeAdapter):
        def get_window(self, *, end=None, days=7, start=None, refresh=False):
            window = super().get_window(end=end, days=days)
            window.missing = ["2026-11-24"]
            window.days = 3
            return window

    reports = {"2026-11-25": __import__("json").loads(open("tests/fixtures/mini-report.json").read()),
               "2026-11-26": __import__("json").loads(open("tests/fixtures/mini-report.json").read())}
    reports["2026-11-26"]["run_date"] = "2026-11-26"
    evidence = build_weekly_evidence(end="2026-11-26", days=3, adapter=GapAdapter(reports))
    assert evidence["period"]["missing_dates"] == ["2026-11-24"]
    assert evidence["period"]["available_days"] == 2
    assert any("missing" in item for item in evidence["limitations"])
