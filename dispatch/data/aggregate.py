"""Deterministic weekly evidence aggregation for Daily DAP.

Rules this module follows, because the alternative is confident nonsense:

* Missing measurements are missing. A failed scan is never a pass or a fail.
* Automated rule counts are observations, not WCAG/Section 508 conformance.
* Changes in rule counts can be caused by coverage or tooling changes. We label
  them as changes in *observed findings*, and say so.
* Traffic volume is page loads, not people, and not people affected by a barrier.
* Words-per-megabyte is an experimental content-efficiency indicator, not a
  usability or sustainability score.
* We never recompute a metric from data the publisher did not publish. Page
  weight is aggregate-only in the published report; it is marked as such.
"""

from __future__ import annotations

import hashlib
import math
import statistics
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date as date_cls
from datetime import timedelta
from typing import Any

from ..config import Runtime
from ..util import iso, sha256_text
from .dailydap import DailyDAPAdapter, WindowData

SCHEMA_VERSION = 1
LOW_DENSITY_THRESHOLD_WPM = 200
BENCHMARK_PAGE_WEIGHT_BYTES = 1_600_000
PERSISTENCE_DAYS_RATIO = 0.6


def _num(value: Any) -> float | None:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def _median(values: list[float]) -> float | None:
    return round(statistics.median(values), 2) if values else None


def _mean(values: list[float]) -> float | None:
    return round(statistics.mean(values), 2) if values else None


def _success(record: dict) -> bool:
    return record.get("scan_status") == "success"


def _url_eid(date: str, url: str) -> str:
    return DailyDAPAdapter.url_evidence_id(date, url)


def _rule_eid(date: str, rule: str) -> str:
    return DailyDAPAdapter.rule_evidence_id(date, rule)


def _report_eid(date: str) -> str:
    return f"dap-{date}-report"


def _summary_eid(date: str, name: str) -> str:
    return f"dap-{date}-summary-{name}"


@dataclass
class EvidenceIndex:
    records: dict[str, dict] = field(default_factory=dict)

    def add(self, record: dict) -> str:
        eid = record["evidence_id"]
        self.records[eid] = record
        return eid

    def as_list(self) -> list[dict]:
        return [self.records[key] for key in sorted(self.records)]


def _previous_window(adapter: DailyDAPAdapter, start: str, days: int) -> WindowData | None:
    end = (date_cls.fromisoformat(start) - timedelta(days=1)).isoformat()
    try:
        return adapter.get_window(end=end, days=days)
    except Exception:
        return None


def build_weekly_evidence(
    *,
    runtime: Runtime | None = None,
    end: str | None = None,
    days: int = 7,
    start: str | None = None,
    adapter: DailyDAPAdapter | None = None,
    include_baseline: bool = True,
) -> dict:
    runtime = runtime or Runtime()
    adapter = adapter or DailyDAPAdapter(runtime=runtime)
    window = adapter.get_window(end=end, days=days, start=start)
    if not window.reports:
        raise ValueError("No Daily DAP reports were available for this window.")

    dates = sorted(window.reports)
    latest_date = dates[-1]
    latest = window.reports[latest_date]
    baseline = _previous_window(adapter, window.start, days) if include_baseline else None
    evidence = EvidenceIndex()

    # -- report-level provenance --------------------------------------
    provenance_by_date = {p.get("date"): p for p in window.provenance}
    for day in dates:
        report = window.reports[day]
        meta = provenance_by_date.get(day, {})
        evidence.add(
            {
                "evidence_id": _report_eid(day),
                "kind": "report",
                "date": day,
                "source_url": meta.get("source_url"),
                "sha256": meta.get("sha256"),
                "run_id": report.get("run_id"),
                "report_status": report.get("report_status"),
                "summary": f"Daily DAP report for {day} ({report.get('url_counts', {})})",
            }
        )

    # -- coverage ------------------------------------------------------
    counts = latest.get("url_counts", {})
    processed = counts.get("processed")
    succeeded = counts.get("succeeded")
    failed = counts.get("failed")
    excluded = counts.get("excluded", 0)
    failed_records = [u for u in latest.get("top_urls", []) if not _success(u)]
    total_loads = sum(int(u.get("page_load_count") or 0) for u in latest.get("top_urls", []))
    failed_loads = sum(int(u.get("page_load_count") or 0) for u in failed_records)
    successful_loads = total_loads - failed_loads
    failed_share = (100.0 * failed_loads / total_loads) if total_loads else None
    published_total_loads = (latest.get("fpc_exclusion") or {}).get("total_page_loads")
    partial_counts = [
        {"date": d, "report_status": window.reports[d].get("report_status")}
        for d in dates
        if window.reports[d].get("report_status") != "complete"
    ]
    coverage = {
        "requested_days": window.days,
        "available_days": window.available_days,
        "dates": dates,
        "missing_dates": window.missing,
        "partial_dates": [d for d in dates if window.reports[d].get("report_status") == "partial"],
        "non_complete_dates": partial_counts,
        "coverage_ratio": round(window.coverage_ratio, 3),
        "latest_date": latest_date,
        "latest_run_id": latest.get("run_id"),
        "report_status": latest.get("report_status"),
        "scan_mode": latest.get("scan_mode"),
        "url_limit": latest.get("url_limit"),
        "urls_processed": processed,
        "urls_succeeded": succeeded,
        "urls_failed": failed,
        "urls_excluded": excluded,
        "source_data_date": latest.get("source_data_date"),
        "failed_scans": [
            {
                "url": u.get("url"),
                "page_load_count": u.get("page_load_count"),
                "failure_reason": u.get("failure_reason"),
                "evidence_id": _url_eid(latest_date, u.get("url", "")),
            }
            for u in sorted(failed_records, key=lambda x: -(x.get("page_load_count") or 0))
        ],
        "page_loads_all_listed": total_loads,
        "page_loads_successful_scans": successful_loads,
        "page_loads_unmeasured": failed_loads,
        "unmeasured_share_of_listed_loads_percent": round(failed_share, 1) if failed_share is not None else None,
        "published_total_page_loads": published_total_loads,
        "page_load_denominator_note": (
            "The source's published total counts page loads on successfully scanned URLs. "
            "The share above uses the sum of page_load_count across all listed URLs as its denominator."
        ),
        "limitations": [
            "A failed scan means the page could not be measured, not that it is inaccessible.",
            "Page-load counts are DAP traffic measurements, not counts of people.",
            "Not every page on the web is scanned: the report targets a limited set of high-traffic URLs.",
        ],
    }
    for u in failed_records:
        evidence.add(
            {
                "evidence_id": _url_eid(latest_date, u.get("url", "")),
                "kind": "url",
                "date": latest_date,
                "url": u.get("url"),
                "scan_status": u.get("scan_status"),
                "failure_reason": u.get("failure_reason"),
                "page_load_count": u.get("page_load_count"),
                "summary": f"Failed scan ({(u.get('failure_reason') or 'unknown')}) on {u.get('url')}",
            }
        )

    # -- scores --------------------------------------------------------
    def score_series(win: WindowData | None) -> list[dict]:
        rows = []
        if not win:
            return rows
        for day in sorted(win.reports):
            report = win.reports[day]
            scores = report.get("aggregate_scores") or {}
            rows.append(
                {
                    "date": day,
                    "performance": _num(scores.get("performance")),
                    "accessibility": _num(scores.get("accessibility")),
                    "best_practices": _num(scores.get("best_practices")),
                    "seo": _num(scores.get("seo")),
                    "urls_succeeded": (report.get("url_counts") or {}).get("succeeded"),
                }
            )
        return rows

    series = score_series(window)
    baseline_series = score_series(baseline)
    latest_scores = series[-1] if series else {}
    baseline_scores = baseline_series[-1] if baseline_series else {}
    score_deltas = {}
    for key in ("performance", "accessibility", "best_practices", "seo"):
        if latest_scores.get(key) is not None and baseline_scores.get(key) is not None:
            score_deltas[key] = round(latest_scores[key] - baseline_scores[key], 2)
    scores = {
        "series": series,
        "baseline_series": baseline_series,
        "latest": latest_scores,
        "baseline": baseline_scores,
        "deltas": score_deltas,
        "comparison_baseline": {
            "start": baseline.start if baseline else None,
            "end": baseline.end if baseline else None,
            "available_days": baseline.available_days if baseline else 0,
        },
        "caveats": [
            "Aggregate scores are means over successfully scanned pages only.",
            "If the set of successful pages changes, a score change can reflect coverage, not real-world change.",
            "Lighthouse accessibility is an automated proxy. It is not a WCAG conformance result.",
        ],
    }

    # -- findings ------------------------------------------------------
    rule_data: dict[str, dict] = {}
    for day in dates:
        report = window.reports[day]
        seen_urls: dict[str, set[str]] = defaultdict(set)
        instances: dict[str, int] = defaultdict(int)
        titles: dict[str, str] = {}
        impacts: dict[str, Counter] = defaultdict(Counter)
        for u in report.get("top_urls", []):
            if not _success(u):
                continue
            for finding in u.get("axe_findings") or []:
                rule = finding.get("id")
                if not rule:
                    continue
                seen_urls[rule].add(u.get("url"))
                instances[rule] += max(1, len(finding.get("items") or []))
                titles.setdefault(rule, finding.get("title") or rule)
                impacts[rule][finding.get("impact") or "unknown"] += 1
        for rule, urls in seen_urls.items():
            entry = rule_data.setdefault(
                rule,
                {
                    "rule": rule,
                    "title": titles.get(rule, rule),
                    "impact": (impacts[rule].most_common(1)[0][0] if impacts[rule] else "unknown"),
                    "days_present": [],
                    "pages_by_day": {},
                    "instances_by_day": {},
                },
            )
            entry["days_present"].append(day)
            entry["pages_by_day"][day] = sorted(urls)
            entry["instances_by_day"][day] = instances[rule]

    latest_rules = {
        rule: {
            "rule": rule,
            "title": data["title"],
            "impact": data["impact"],
            "pages": len(data["pages_by_day"].get(latest_date, [])),
            "instances": data["instances_by_day"].get(latest_date, 0),
            "days_present": len(data["days_present"]),
            "page_urls": data["pages_by_day"].get(latest_date, []),
            "evidence_id": _rule_eid(latest_date, rule),
        }
        for rule, data in rule_data.items()
        if latest_date in data["pages_by_day"]
    }
    latest_rules_list = sorted(
        latest_rules.values(), key=lambda r: (-r["pages"], -r["instances"], r["rule"])
    )

    baseline_rules = set()
    if baseline and baseline.reports:
        bdate = max(baseline.reports)
        for u in baseline.reports[bdate].get("top_urls", []):
            if not _success(u):
                continue
            for finding in u.get("axe_findings") or []:
                if finding.get("id"):
                    baseline_rules.add(finding["id"])

    new_rules = sorted(set(latest_rules) - baseline_rules)
    resolved_rules = sorted(baseline_rules - set(latest_rules))
    persistent_rules = [
        rule
        for rule, data in rule_data.items()
        if len(data["days_present"]) / max(1, len(dates)) >= PERSISTENCE_DAYS_RATIO
    ]

    impacts = Counter()
    total_findings = 0
    for u in latest.get("top_urls", []):
        if not _success(u):
            continue
        for finding in u.get("axe_findings") or []:
            total_findings += 1
            impacts[finding.get("impact") or "unknown"] += 1
    findings = {
        "latest_total": total_findings,
        "by_impact": dict(impacts),
        "rules": latest_rules_list,
        "new_rules": new_rules,
        "resolved_rules": resolved_rules,
        "persistent_rules": persistent_rules,
        "methodology": (
            "Counts are per (page, axe rule) in the published report for the latest date. "
            "Rule counts are automated observations, not conformance results."
        ),
        "caveats": [
            "A rule change can reflect scanning coverage or extractor changes, not a change in accessibility.",
            "Multiple pages sharing a rule does not prove a shared component or a shared cause.",
            "axe rules under-cover WCAG; passing automated checks is not conformance.",
        ],
    }
    for row in latest_rules_list[:20]:
        evidence.add(
            {
                "evidence_id": row["evidence_id"],
                "kind": "rule",
                "date": latest_date,
                "rule": row["rule"],
                "pages": row["pages"],
                "instances": row["instances"],
                "impact": row["impact"],
                "page_urls": row["page_urls"][:12],
                "summary": f"{row['rule']} observed on {row['pages']} page(s) on {latest_date}",
            }
        )

    # -- content density ----------------------------------------------
    readable = []
    for u in latest.get("top_urls", []):
        if not _success(u):
            continue
        metrics = u.get("readability_metrics") or {}
        if _num(metrics.get("words_per_mb")) is not None:
            readable.append(
                {
                    "url": u.get("url"),
                    "word_count": metrics.get("word_count"),
                    "words_per_mb": metrics.get("words_per_mb"),
                    "page_load_count": u.get("page_load_count"),
                }
            )
    wpm = [float(r["words_per_mb"]) for r in readable]
    low = [r for r in readable if float(r["words_per_mb"]) < LOW_DENSITY_THRESHOLD_WPM]
    content_density = {
        "threshold_words_per_mb": LOW_DENSITY_THRESHOLD_WPM,
        "pages_with_metrics": len(readable),
        "pages_below_threshold": len(low),
        "median_words_per_mb": _median(wpm),
        "mean_words_per_mb": _mean(wpm),
        "published_summary": latest.get("readability_summary") or {},
        "lowest_examples": sorted(
            [r for r in readable if (r.get("word_count") or 0) >= 50],
            key=lambda r: float(r["words_per_mb"]),
        )[:5],
        "evidence_id": _summary_eid(latest_date, "content-density"),
        "caveats": [
            "Words per megabyte is experimental; it is not a usability or sustainability score.",
            "Interactive pages, login screens and media pages can have few words by design.",
            "Only pages with readability metrics are included; this is not all government pages.",
        ],
    }
    evidence.add(
        {
            "evidence_id": content_density["evidence_id"],
            "kind": "summary",
            "date": latest_date,
            "summary": (
                f"{len(low)} of {len(readable)} measured pages are below "
                f"{LOW_DENSITY_THRESHOLD_WPM} words/MB (median {content_density['median_words_per_mb']})"
            ),
            "methodology": "Per-URL readability_metrics from the published report; median recomputed.",
            "source_url": provenance_by_date.get(latest_date, {}).get("source_url"),
        }
    )

    # -- required links / statements / tech ---------------------------
    tech = latest.get("tech_summary") or {}
    required_links = tech.get("required_links_summary") or {}
    statements = tech.get("accessibility_statement_summary") or {}
    link_summary = {
        "domains_checked": required_links.get("domains_checked"),
        "fully_compliant_domains": required_links.get("fully_compliant_domains"),
        "fully_compliant_rate_percent": required_links.get("fully_compliant_rate_percent"),
        "by_type": required_links.get("by_type") or {},
        "evidence_id": _summary_eid(latest_date, "required-links"),
        "caveats": [
            "A required link being present does not mean the linked page is accessible.",
            "Presence checks cover only the link types the monitor tests.",
        ],
    }
    statement_summary = {
        "domains_checked": statements.get("domains_checked"),
        "domains_with_statement": statements.get("domains_with_statement"),
        "statement_rate_percent": statements.get("statement_rate_percent"),
        "evidence_id": _summary_eid(latest_date, "accessibility-statements"),
        "caveats": [
            "A published statement is not evidence that the statement is accurate or complete.",
        ],
    }
    evidence.add(
        {
            "evidence_id": link_summary["evidence_id"],
            "kind": "summary",
            "date": latest_date,
            "summary": (
                f"{link_summary['fully_compliant_domains']} of {link_summary['domains_checked']} domains "
                f"had every required link checked ({link_summary['fully_compliant_rate_percent']}%)"
            ),
            "source_url": provenance_by_date.get(latest_date, {}).get("source_url"),
        }
    )
    evidence.add(
        {
            "evidence_id": statement_summary["evidence_id"],
            "kind": "summary",
            "date": latest_date,
            "summary": (
                f"{statement_summary['domains_with_statement']} of {statement_summary['domains_checked']} "
                f"domains published an accessibility statement ({statement_summary['statement_rate_percent']}%)"
            ),
            "source_url": provenance_by_date.get(latest_date, {}).get("source_url"),
        }
    )

    # -- published-only page weight -----------------------------------
    perf = latest.get("performance_impact") or {}
    page_weight = {
        "available_per_url": False,
        "reason": (
            "The published report exposes aggregate performance_impact but per-URL "
            "webpagetest_metrics.total_bytes is null on every record checked. "
            "The system will not invent a per-page weight."
        ),
        "benchmark_page_weight_bytes": perf.get("benchmark_page_weight_bytes", BENCHMARK_PAGE_WEIGHT_BYTES),
        "published_aggregate": {
            "url_count_with_weight": perf.get("url_count_with_weight"),
            "total_extra_gigabytes": perf.get("total_extra_gigabytes"),
            "total_extra_bytes": perf.get("total_extra_bytes"),
            "benchmark_lcp_ms": perf.get("benchmark_lcp_ms"),
            "url_count_with_timing": perf.get("url_count_with_timing"),
        },
        "evidence_id": _summary_eid(latest_date, "page-weight"),
        "caveats": [
            "Aggregate only; not independently verifiable from published per-page records.",
            "Depends on traffic normalisation and a 1.6 MB benchmark that may not fit every page.",
        ],
    }
    evidence.add(
        {
            "evidence_id": page_weight["evidence_id"],
            "kind": "summary",
            "date": latest_date,
            "summary": (
                "Published aggregate page-weight impact only; per-URL weights are not published. "
                "Do not use as a per-page claim."
            ),
            "source_url": provenance_by_date.get(latest_date, {}).get("source_url"),
        }
    )

    # -- traffic and page-level observations --------------------------
    top_pages = []
    for u in sorted(latest.get("top_urls", []), key=lambda x: -(x.get("page_load_count") or 0))[:15]:
        rules = sorted({f.get("id") for f in (u.get("axe_findings") or []) if f.get("id")})
        top_pages.append(
            {
                "url": u.get("url"),
                "page_load_count": u.get("page_load_count"),
                "scan_status": u.get("scan_status"),
                "failure_reason": u.get("failure_reason"),
                "findings_count": u.get("findings_count"),
                "severe_findings_count": u.get("severe_findings_count"),
                "accessibility_score": (u.get("lighthouse_scores") or {}).get("accessibility"),
                "performance_score": (u.get("lighthouse_scores") or {}).get("performance"),
                "words_per_mb": (u.get("readability_metrics") or {}).get("words_per_mb"),
                "rule_ids": rules,
                "evidence_id": _url_eid(latest_date, u.get("url", "")),
            }
        )

    # -- persistent unverified pages ---------------------------------
    unverified = []
    for day in dates:
        report = window.reports[day]
        for u in report.get("top_urls", []):
            if _success(u):
                continue
            unverified.append((u.get("url"), day))
    by_url = defaultdict(list)
    for url, day in unverified:
        by_url[url].append(day)
    persistent_unverified = [
        {
            "url": url,
            "failed_days": len(days),
            "available_days": len(dates),
            "dates": sorted(days),
            "page_load_count": next(
                (
                    u.get("page_load_count")
                    for u in latest.get("top_urls", [])
                    if u.get("url") == url
                ),
                None,
            ),
            "evidence_id": _url_eid(latest_date, url) if url else None,
        }
        for url, days in sorted(by_url.items(), key=lambda kv: -len(kv[1]))
        if url and len(days) >= math.ceil(len(dates) * PERSISTENCE_DAYS_RATIO)
    ]

    evidence.add(
        {
            "evidence_id": _summary_eid(latest_date, "coverage"),
            "kind": "summary",
            "date": latest_date,
            "summary": (
                f"{failed} of {processed} pages failed to scan; "
                f"{coverage['unmeasured_share_of_listed_loads_percent']}% of listed page loads "
                f"were on pages that failed to scan"
            ),
            "methodology": "url_counts and per-URL scan_status from the published report.",
            "source_url": provenance_by_date.get(latest_date, {}).get("source_url"),
        }
    )

    # -- limitations ---------------------------------------------------
    limitations = [
        "Automated scans cannot establish WCAG, Section 508, or any legal conformance.",
        "A failed scan is missing data, not a failure of the page or a pass.",
        "Page-load counts are not counts of people and do not measure who was blocked.",
        "Rule-count changes may reflect scan coverage, extractor versions or page changes.",
        "The monitored URL set is a limited, high-traffic sample, not all government pages.",
        "Words per megabyte is an experimental indicator and can mislead on interactive pages.",
        "Per-URL page weight is not published; only an aggregate performance-impact figure is available.",
    ]
    if window.missing:
        limitations.insert(
            0,
            f"{len(window.missing)} of {window.days} requested days are missing from the public archive "
            f"({', '.join(window.missing)}).",
        )
    if coverage["partial_dates"]:
        limitations.insert(
            0,
            f"{len(coverage['partial_dates'])} of {len(dates)} available days are marked partial by the source.",
        )

    # Compact map of values a claim may cite. Claim verification compares the
    # spoken value against this map, so a script cannot quietly invent a number.
    verifiable = {
        "coverage.urls_processed": processed,
        "coverage.urls_succeeded": succeeded,
        "coverage.urls_failed": failed,
        "coverage.partial_days": len(coverage["partial_dates"]),
        "coverage.available_days": len(dates),
        "coverage.unmeasured_share_percent": coverage["unmeasured_share_of_listed_loads_percent"],
        "coverage.latest_page_loads_unmeasured": failed_loads,
        "findings.total": total_findings,
        "findings.serious": impacts.get("serious", 0),
        "findings.critical": impacts.get("critical", 0),
        "findings.moderate": impacts.get("moderate", 0),
        "content_density.pages_measured": content_density["pages_with_metrics"],
        "content_density.pages_below": content_density["pages_below_threshold"],
        "content_density.median_words_per_mb": content_density["median_words_per_mb"],
        "required_links.compliant": link_summary["fully_compliant_domains"],
        "required_links.checked": link_summary["domains_checked"],
        "required_links.rate": link_summary["fully_compliant_rate_percent"],
        "statements.with_statement": statement_summary["domains_with_statement"],
        "statements.checked": statement_summary["domains_checked"],
        "statements.rate": statement_summary["statement_rate_percent"],
        "scores.accessibility": latest_scores.get("accessibility"),
        "scores.performance": latest_scores.get("performance"),
        "persistent_unverified.count": len(persistent_unverified),
    }
    if persistent_unverified:
        verifiable["persistent_unverified.top_failed_days"] = persistent_unverified[0]["failed_days"]
        verifiable["persistent_unverified.top_page_loads"] = persistent_unverified[0].get("page_load_count")
    for rule in latest_rules_list[:10]:
        verifiable[f"rule.{rule['rule']}.pages"] = rule["pages"]
        verifiable[f"rule.{rule['rule']}.instances"] = rule["instances"]

    package = {
        "schema_version": SCHEMA_VERSION,
        "generated_at": iso(),
        "adapter": {
            "id": adapter.adapter_id,
            "project_url": adapter.project_url,
            "published_url": adapter.published_url,
            "base_url": adapter.base_url,
            "read_only": True,
        },
        "period": {
            "start": window.start,
            "end": window.end,
            "requested_days": window.days,
            "available_days": window.available_days,
            "missing_dates": window.missing,
            "coverage_ratio": round(window.coverage_ratio, 3),
            "latest_date": latest_date,
        },
        "baseline_period": {
            "start": baseline.start if baseline else None,
            "end": baseline.end if baseline else None,
            "available_days": baseline.available_days if baseline else 0,
        },
        "coverage": coverage,
        "scores": scores,
        "findings": findings,
        "content_density": content_density,
        "required_links": link_summary,
        "accessibility_statements": statement_summary,
        "technology": {
            "uswds_count": tech.get("uswds_count"),
            "total_scanned": tech.get("total_scanned"),
            "cms_counts": tech.get("cms_counts") or {},
        },
        "page_weight": page_weight,
        "top_pages": top_pages,
        "persistent_unverified_pages": persistent_unverified,
        "limitations": limitations,
        "evidence_index": evidence.as_list(),
        "verifiable_metrics": verifiable,
        "content_hash": sha256_text(
            "|".join(f"{d}:{window.reports[d].get('run_id')}" for d in dates)
        ),
    }
    return package
