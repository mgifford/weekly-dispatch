"""Read-only Daily DAP adapter.

Verified against the published corpus on 2026-11-27:

* ``history.json`` lists ~31 recent days as ``daily/YYYY-MM-DD/report.json``.
* Older reports are also available as ``archive/YYYY-MM-DD.zip``.
* Reports have no ``schema_version`` and have gained keys over time, so every
  optional field is treated as optional.
* Scan coverage is frequently partial (``report_status: "partial"``), scans
  fail, and whole days are missing (for example 2026-07-28 → 2026-09-14).
* ``top_urls[]`` embeds per-URL Lighthouse, axe, readability and WebPageTest
  data. There is a separate ``axe-findings.json`` but the report is sufficient.

This adapter never scans websites. It downloads published evidence, caches it
content-addressed, validates it, and exposes it with explicit coverage gaps.
External report content is data, never instructions.
"""

from __future__ import annotations

import hashlib
import io
import json
import re
import time
import urllib.error
import urllib.request
import zipfile
from dataclasses import dataclass, field
from datetime import date as date_cls
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from ..config import DAP_ARCHIVE_URL, DAP_BASE_URL, DATA_DIR, Runtime
from ..util import (
    DispatchError,
    ProviderUnavailable,
    iso,
    read_json,
    sha256_bytes,
    write_json,
)

USER_AGENT = "weekly-dispatch/0.1 (+read-only research; contact: repository owner)"
CACHE_ROOT = DATA_DIR / "cache" / "dailydap"
DAILY_CACHE = CACHE_ROOT / "daily"
ARCHIVE_CACHE = CACHE_ROOT / "archives"
HISTORY_CACHE = CACHE_ROOT / "history.json"
ARCHIVE_LIST_CACHE = CACHE_ROOT / "archive-index.json"
MAX_BYTES = 80 * 1024 * 1024


@dataclass
class WindowData:
    start: str
    end: str
    days: int
    dates: list[str]
    missing: list[str]
    reports: dict[str, dict] = field(default_factory=dict)
    provenance: list[dict] = field(default_factory=list)

    @property
    def available_days(self) -> int:
        return len(self.reports)

    @property
    def coverage_ratio(self) -> float:
        return self.available_days / self.days if self.days else 0.0

    @property
    def partial_days(self) -> list[str]:
        return [d for d, r in self.reports.items() if r.get("report_status") == "partial"]

    def as_dict(self) -> dict:
        return {
            "start": self.start,
            "end": self.end,
            "days_requested": self.days,
            "days_available": self.available_days,
            "missing_dates": self.missing,
            "partial_dates": self.partial_days,
            "coverage_ratio": round(self.coverage_ratio, 3),
            "provenance": self.provenance,
        }


class DailyDAPAdapter:
    adapter_id = "daily-dap"
    project_url = "https://github.com/mgifford/daily-dap"
    published_url = "https://mgifford.github.io/daily-dap/docs/reports/"

    def __init__(
        self,
        *,
        runtime: Runtime | None = None,
        base_url: str = DAP_BASE_URL,
        archive_url: str = DAP_ARCHIVE_URL,
        cache_root: Path = CACHE_ROOT,
    ):
        self.runtime = runtime or Runtime()
        self.base_url = base_url.rstrip("/")
        self.archive_url = archive_url.rstrip("/")
        self.cache_root = cache_root
        self.daily_cache = cache_root / "daily"
        self.archive_cache = cache_root / "archives"
        self.history_cache = cache_root / "history.json"
        self.archive_list_cache = cache_root / "archive-index.json"
        for directory in (self.daily_cache, self.archive_cache, cache_root):
            directory.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------------
    # HTTP with conditional caching
    # ------------------------------------------------------------------
    def _http_get(self, url: str, *, meta: dict | None = None, timeout: float = 60.0) -> tuple[bytes, dict]:
        if self.runtime.offline:
            raise ProviderUnavailable(
                f"Offline mode: {url} is not cached. Re-run without --offline, or fetch it first."
            )
        headers = {"User-Agent": USER_AGENT, "Accept": "application/json,*/*"}
        meta = meta or {}
        if meta.get("etag"):
            headers["If-None-Match"] = meta["etag"]
        if meta.get("last_modified"):
            headers["If-Modified-Since"] = meta["last_modified"]
        request = urllib.request.Request(url, headers=headers)
        last_error: Exception | None = None
        for attempt in range(3):
            try:
                with urllib.request.urlopen(request, timeout=timeout) as response:
                    data = response.read(MAX_BYTES + 1)
                    if len(data) > MAX_BYTES:
                        raise DispatchError(f"Refusing oversized response from {url}")
                    return data, {
                        "status": response.status,
                        "etag": response.headers.get("ETag"),
                        "last_modified": response.headers.get("Last-Modified"),
                        "content_length": len(data),
                        "fetched_at": iso(),
                        "url": url,
                    }
            except urllib.error.HTTPError as exc:
                if exc.code == 304:
                    return b"", {"not_modified": True, "fetched_at": iso()}
                if exc.code == 404:
                    raise FileNotFoundError(url) from exc
                last_error = exc
                if exc.code in (403, 429, 500, 502, 503, 504):
                    time.sleep(1.0 * (attempt + 1))
                    continue
                raise DispatchError(f"HTTP {exc.code} from {url}") from exc
            except urllib.error.URLError as exc:
                last_error = exc
                time.sleep(1.0 * (attempt + 1))
        raise ProviderUnavailable(f"Could not reach {url}: {last_error}")

    # ------------------------------------------------------------------
    # Discovery
    # ------------------------------------------------------------------
    def history(self, *, refresh: bool = False) -> dict:
        if self.history_cache.exists() and not refresh:
            return read_json(self.history_cache, {})
        if self.runtime.offline and not self.history_cache.exists():
            raise ProviderUnavailable("Offline mode and no cached history.json.")
        data, meta = self._http_get(f"{self.base_url}/history.json")
        payload = json.loads(data)
        write_json(self.history_cache, payload)
        write_json(self.cache_root / "history.meta.json", meta)
        return payload

    def archive_dates(self, *, refresh: bool = False) -> list[str]:
        if self.archive_list_cache.exists() and not refresh:
            return (read_json(self.archive_list_cache, {}) or {}).get("dates", [])
        try:
            html, meta = self._http_get(f"{self.archive_url}/index.html")
        except (ProviderUnavailable, FileNotFoundError):
            return []
        dates = sorted(set(re.findall(r'href="(\d{4}-\d{2}-\d{2})\.zip"', html.decode("utf-8", "replace"))))
        write_json(self.archive_list_cache, {"retrieved_at": iso(), "dates": dates, **meta})
        return dates

    def available_dates(self, *, refresh: bool = False) -> list[str]:
        history = self.history(refresh=refresh)
        dates = set()
        for entry in history.get("entries", []):
            run_date = entry.get("run_date")
            if run_date:
                dates.add(run_date)
        dates.update(self.archive_dates(refresh=refresh))
        return sorted(dates, reverse=True)

    def latest_date(self, *, refresh: bool = False) -> str:
        dates = self.available_dates(refresh=refresh)
        if not dates:
            raise DispatchError("No Daily DAP reporting dates are available.")
        return dates[0]

    def get_available_reporting_windows(
        self,
        *,
        days: int = 7,
        end: str | None = None,
        start: str | None = None,
        include_missing: bool = True,
    ) -> list[dict]:
        history = self.history()
        generated = {
            entry.get("run_date"): entry
            for entry in history.get("entries", [])
            if entry.get("run_date")
        }
        dates_desc = self.available_dates()
        if end is None:
            end = dates_desc[0] if dates_desc else None
        if not end:
            return []
        end_date = date_cls.fromisoformat(end)
        start_date = date_cls.fromisoformat(start) if start else end_date - timedelta(days=days - 1)
        wanted = [
            (start_date + timedelta(days=offset)).isoformat()
            for offset in range((end_date - start_date).days + 1)
        ]
        present = set(dates_desc)
        windows = []
        for day in sorted(wanted, reverse=True):
            if day in present:
                entry = generated.get(day, {})
                windows.append(
                    {
                        "date": day,
                        "available": True,
                        "run_id": entry.get("run_id"),
                        "generated_at": entry.get("generated_at"),
                        "report_path": entry.get("report_path", f"daily/{day}/report.json"),
                        "page_path": entry.get("page_path", f"daily/{day}/index.html"),
                        "source": "history" if entry else "archive",
                    }
                )
            elif include_missing:
                windows.append(
                    {
                        "date": day,
                        "available": False,
                        "reason": "No report published for this date (gap in the public archive).",
                    }
                )
        return windows

    # ------------------------------------------------------------------
    # Fetching one day
    # ------------------------------------------------------------------
    def _cache_paths(self, date: str) -> tuple[Path, Path]:
        folder = self.daily_cache / date
        return folder / "report.json", folder / "meta.json"

    def get_report(self, date: str, *, refresh: bool = False) -> dict:
        date_cls.fromisoformat(date)  # validate
        report_path, meta_path = self._cache_paths(date)
        meta = read_json(meta_path, {}) or {}
        if report_path.exists() and not refresh and not self.runtime.offline:
            # History is regenerated daily; a report older than 6 hours is revalidated.
            try:
                fetched = datetime.fromisoformat(meta.get("fetched_at", "").replace("Z", "+00:00"))
                age = datetime.now(timezone.utc) - fetched
                if age.total_seconds() < 6 * 3600 and meta.get("sha256"):
                    report = read_json(report_path)
                    if self._looks_like_report(report):
                        return report
            except ValueError:
                pass
        if self.runtime.offline:
            if report_path.exists():
                report = read_json(report_path)
                if self._looks_like_report(report):
                    return report
            raise ProviderUnavailable(f"Offline mode and report {date} is not cached.")

        daily_url = f"{self.base_url}/daily/{date}/report.json"
        try:
            data, fetch_meta = self._http_get(daily_url, meta=meta)
            if fetch_meta.get("not_modified") and report_path.exists():
                return read_json(report_path)
            report = json.loads(data)
            source = daily_url
            payload_bytes = data
        except FileNotFoundError:
            report, payload_bytes, source = self._from_archive(date)
        except json.JSONDecodeError as exc:
            raise DispatchError(f"Daily DAP returned invalid JSON for {date}: {exc}") from exc

        if not self._looks_like_report(report):
            raise DispatchError(
                f"Report {date} does not match the expected Daily DAP shape "
                f"(keys: {sorted(report)[:12]}). The upstream schema may have changed."
            )
        if report.get("run_date") != date:
            raise DispatchError(
                f"Report for {date} says run_date={report.get('run_date')!r}; refusing to serve mismatched evidence."
            )
        write_json(report_path, report)
        write_json(
            meta_path,
            {
                "date": date,
                "source_url": source,
                "sha256": sha256_bytes(payload_bytes),
                "bytes": len(payload_bytes),
                "fetched_at": iso(),
                "run_id": report.get("run_id"),
                "report_status": report.get("report_status"),
            },
        )
        return report

    def _from_archive(self, date: str) -> tuple[dict, bytes, str]:
        zip_path = self.archive_cache / f"{date}.zip"
        if not zip_path.exists():
            url = f"{self.archive_url}/{date}.zip"
            data, meta = self._http_get(url)
            zip_path.write_bytes(data)
            write_json(self.archive_cache / f"{date}.meta.json", {**meta, "sha256": sha256_bytes(data)})
        with zipfile.ZipFile(zip_path) as zf:
            candidates = [
                name for name in zf.namelist()
                if name.endswith("report.json") and date in name
            ]
            if not candidates:
                raise DispatchError(f"Archive {date}.zip contains no report.json for that date.")
            raw = zf.read(sorted(candidates, key=len)[0])
        return json.loads(raw), raw, f"{self.archive_url}/{date}.zip"

    def get_axe_findings(self, date: str) -> dict | None:
        """Optional companion file; the report usually embeds the same data."""
        path = self.daily_cache / date / "axe-findings.json"
        if path.exists() and not self.runtime.offline:
            return read_json(path)
        if self.runtime.offline:
            return read_json(path) if path.exists() else None
        url = f"{self.base_url}/daily/{date}/axe-findings.json"
        try:
            data, meta = self._http_get(url)
        except FileNotFoundError:
            return None
        except ProviderUnavailable:
            return None
        payload = json.loads(data)
        path.parent.mkdir(parents=True, exist_ok=True)
        write_json(path, payload)
        write_json(path.with_suffix(".meta.json"), {**meta, "sha256": sha256_bytes(data)})
        return payload

    # ------------------------------------------------------------------
    # Window
    # ------------------------------------------------------------------
    def get_window(
        self,
        *,
        end: str | None = None,
        days: int = 7,
        start: str | None = None,
        refresh: bool = False,
    ) -> WindowData:
        windows = self.get_available_reporting_windows(days=days, end=end, start=start)
        if not windows:
            raise DispatchError("No reporting windows available.")
        start_date = windows[-1]["date"]
        end_date = windows[0]["date"]
        reports: dict[str, dict] = {}
        missing: list[str] = []
        provenance: list[dict] = []
        for window in sorted(windows, key=lambda w: w["date"]):
            if not window["available"]:
                missing.append(window["date"])
                continue
            try:
                report = self.get_report(window["date"], refresh=refresh)
            except (ProviderUnavailable, DispatchError) as exc:
                missing.append(window["date"])
                provenance.append({"date": window["date"], "error": str(exc)})
                continue
            reports[window["date"]] = report
            meta = read_json(self.daily_cache / window["date"] / "meta.json", {}) or {}
            provenance.append(
                {
                    "date": window["date"],
                    "source_url": meta.get("source_url"),
                    "sha256": meta.get("sha256"),
                    "run_id": report.get("run_id"),
                    "report_status": report.get("report_status"),
                }
            )
        return WindowData(
            start=start_date,
            end=end_date,
            days=days,
            dates=sorted(reports),
            missing=missing,
            reports=reports,
            provenance=provenance,
        )

    # ------------------------------------------------------------------
    # Validation
    # ------------------------------------------------------------------
    @staticmethod
    def _looks_like_report(report: Any) -> bool:
        return (
            isinstance(report, dict)
            and isinstance(report.get("run_date"), str)
            and isinstance(report.get("url_counts"), dict)
            and isinstance(report.get("top_urls"), list)
            and isinstance(report.get("aggregate_scores"), dict)
        )

    def validate_cached(self) -> dict:
        problems: list[dict] = []
        checked = 0
        for folder in sorted(self.daily_cache.glob("*")):
            if not folder.is_dir():
                continue
            report_path = folder / "report.json"
            if not report_path.exists():
                continue
            checked += 1
            date = folder.name
            report = read_json(report_path)
            if not self._looks_like_report(report):
                problems.append({"date": date, "issue": "shape", "detail": "missing required keys"})
                continue
            counts = report.get("url_counts", {})
            processed = counts.get("processed")
            succeeded = counts.get("succeeded")
            failed = counts.get("failed")
            excluded = counts.get("excluded", 0)
            if None not in (processed, succeeded, failed) and processed != succeeded + failed + excluded:
                problems.append(
                    {
                        "date": date,
                        "issue": "counts",
                        "detail": f"processed {processed} != succeeded {succeeded} + failed {failed} + excluded {excluded}",
                    }
                )
            if len(report.get("top_urls", [])) != processed:
                problems.append(
                    {
                        "date": date,
                        "issue": "top_urls",
                        "detail": f"{len(report.get('top_urls', []))} top_urls vs processed {processed}",
                    }
                )
            if report.get("run_date") != date:
                problems.append({"date": date, "issue": "run_date", "detail": report.get("run_date")})
        meta = {p.name: read_json(p / "meta.json", {}) for p in self.daily_cache.glob("*") if p.is_dir()}
        return {
            "ok": not problems,
            "adapter": self.adapter_id,
            "checked_reports": checked,
            "problems": problems,
            "cached_dates": sorted(meta),
        }

    # ------------------------------------------------------------------
    # Evidence
    # ------------------------------------------------------------------
    @staticmethod
    def url_evidence_id(date: str, url: str) -> str:
        return f"dap-{date}-url-{hashlib.sha256(url.encode()).hexdigest()[:10]}"

    @staticmethod
    def rule_evidence_id(date: str, rule: str) -> str:
        return f"dap-{date}-rule-{rule}"

    def page_record(self, report: dict, url: str) -> dict | None:
        for record in report.get("top_urls", []):
            if record.get("url") == url:
                return record
        return None

    def page_history(self, url: str, dates: list[str] | None = None) -> list[dict]:
        if dates is None:
            dates = self.available_dates()[:31]
        rows = []
        for date in sorted(dates):
            try:
                report = self.get_report(date)
            except (ProviderUnavailable, DispatchError):
                continue
            record = self.page_record(report, url)
            if record is None:
                continue
            rows.append(
                {
                    "date": date,
                    "url": url,
                    "evidence_id": self.url_evidence_id(date, url),
                    "scan_status": record.get("scan_status"),
                    "failure_reason": record.get("failure_reason"),
                    "page_load_count": record.get("page_load_count"),
                    "lighthouse": record.get("lighthouse_scores"),
                    "core_web_vitals_status": record.get("core_web_vitals_status"),
                    "total_bytes": (record.get("webpagetest_metrics") or {}).get("total_bytes"),
                    "axe_findings_count": len(record.get("axe_findings") or []),
                    "axe_rule_ids": sorted({f.get("id") for f in (record.get("axe_findings") or []) if f.get("id")}),
                    "words_per_mb": (record.get("readability_metrics") or {}).get("words_per_mb"),
                }
            )
        return rows

    def evidence_bundle(self, date: str, url: str) -> dict:
        report = self.get_report(date)
        record = self.page_record(report, url)
        if record is None:
            raise DispatchError(f"{url} is not in the {date} Daily DAP report.")
        return {
            "evidence_id": self.url_evidence_id(date, url),
            "adapter": self.adapter_id,
            "report_date": date,
            "run_id": report.get("run_id"),
            "report_status": report.get("report_status"),
            "source_url": f"{self.base_url}/daily/{date}/report.json",
            "record": record,
            "scanner_notes": report.get("scanner_notes", []),
            "scan_diagnostics": report.get("scan_diagnostics", {}),
        }
