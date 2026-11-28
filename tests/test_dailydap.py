import json
from pathlib import Path

import pytest

from dispatch.config import Runtime
from dispatch.data.dailydap import DailyDAPAdapter
from dispatch.util import DispatchError


@pytest.fixture
def adapter(tmp_path, mini_report):
    cache = tmp_path / "dailydap"
    folder = cache / "daily" / "2026-11-26"
    folder.mkdir(parents=True)
    (folder / "report.json").write_text(json.dumps(mini_report))
    (folder / "meta.json").write_text(json.dumps({"sha256": "test", "source_url": "https://example.test"}))
    return DailyDAPAdapter(runtime=Runtime(offline=True), cache_root=cache)


def test_offline_reads_cached_report(adapter):
    report = adapter.get_report("2026-11-26")
    assert report["run_date"] == "2026-11-26"
    assert report["url_counts"]["failed"] == 1


def test_validate_counts(adapter, mini_report):
    result = adapter.validate_cached()
    assert result["checked_reports"] == 1
    assert result["ok"] is True


def test_validate_catches_bad_counts(adapter):
    folder = adapter.daily_cache / "2026-11-26"
    report = json.loads((folder / "report.json").read_text())
    report["url_counts"]["processed"] = 99
    (folder / "report.json").write_text(json.dumps(report))
    result = adapter.validate_cached()
    assert result["ok"] is False
    assert any(problem["issue"] == "counts" for problem in result["problems"])


def test_mismatched_run_date_is_refused(tmp_path, mini_report):
    cache = tmp_path / "dailydap"
    folder = cache / "daily" / "2026-11-26"
    folder.mkdir(parents=True)
    report = dict(mini_report)
    report["run_date"] = "2026-11-25"
    (folder / "report.json").write_text(json.dumps(report))
    (folder / "meta.json").write_text("{}")
    adapter = DailyDAPAdapter(runtime=Runtime(offline=True), cache_root=cache)
    # Offline returns the cached file without a network check; validation flags it.
    result = adapter.validate_cached()
    assert any(problem["issue"] == "run_date" for problem in result["problems"])


def test_page_history_uses_cached_days(adapter):
    rows = adapter.page_history("https://example.gov/benefits", ["2026-11-26"])
    assert rows[0]["axe_findings_count"] == 2
    assert set(rows[0]["axe_rule_ids"]) == {"target-size", "link-name"}
    assert rows[0]["evidence_id"].startswith("dap-2026-11-26-url-")


def test_unknown_page_raises(adapter):
    with pytest.raises(DispatchError):
        adapter.evidence_bundle("2026-11-26", "https://example.gov/nope")
