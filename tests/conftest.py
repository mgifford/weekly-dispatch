import json
import shutil
import sys
import threading
from http.server import ThreadingHTTPServer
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


@pytest.fixture
def review_server(tmp_path, monkeypatch):
    """The real server over a throwaway copy of the pilot, so tests can record
    decisions without ever writing to the canonical episode."""
    from types import SimpleNamespace

    from dispatch import server

    episodes = tmp_path / "episodes"
    shutil.copytree(ROOT / "episodes" / "2026-11-26", episodes / "2026-11-26")
    monkeypatch.setattr(server, "EPISODES_DIR", episodes)
    monkeypatch.setattr(
        server, "_windows", lambda limit=14: [{"date": "2026-11-26", "available": True, "run_id": "run-1"}]
    )
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    port = httpd.server_address[1]
    yield SimpleNamespace(url=f"http://127.0.0.1:{port}", port=port, episode=episodes / "2026-11-26")
    httpd.shutdown()
    httpd.server_close()
