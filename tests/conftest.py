import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def mini_report():
    return json.loads((FIXTURES / "mini-report.json").read_text())


@pytest.fixture
def mini_report_prev(mini_report):
    report = json.loads(json.dumps(mini_report))
    report["run_date"] = "2026-11-25"
    report["run_id"] = "run-test-prev"
    # Previous day: 2 findings, same two successful pages; third page succeeds too.
    report["url_counts"] = {"processed": 3, "succeeded": 3, "failed": 0, "excluded": 0}
    report["top_urls"][2]["scan_status"] = "success"
    report["top_urls"][2]["failure_reason"] = None
    report["top_urls"][2]["axe_findings"] = []
    return report
