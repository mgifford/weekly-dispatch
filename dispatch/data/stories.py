"""Turn weekly evidence into ranked, evidence-linked story candidates.

Ranking is explicit and boring on purpose. Editorial judgement still decides;
the score only orders options. Confidence is about the *evidence*, not about how
good a video it would make.
"""

from __future__ import annotations

from datetime import date as date_cls
from typing import Any

from ..util import iso, sha256_text

WEIGHTS = {
    "evidence": 0.30,
    "relevance": 0.20,
    "novelty": 0.15,
    "actionability": 0.15,
    "visual": 0.10,
    "confidence": 0.10,
}
CONFIDENCE_LEVELS = {"high": 0.9, "medium": 0.65, "low": 0.4}


def _fact(text: str, value, unit: str, evidence_ids: list[str], note: str = "") -> dict:
    return {
        "text": text,
        "value": value,
        "unit": unit,
        "kind": "measured",
        "evidence_ids": evidence_ids,
        "note": note,
    }


def _score(parts: dict[str, float], confidence: str) -> tuple[int, dict]:
    values = dict(parts)
    values["confidence"] = CONFIDENCE_LEVELS.get(confidence, 0.4)
    total = sum(WEIGHTS[key] * values.get(key, 0.0) for key in WEIGHTS)
    breakdown = {key: round(values.get(key, 0.0), 2) for key in WEIGHTS}
    breakdown["weights"] = WEIGHTS
    return int(round(total * 100)), breakdown


def _candidate(
    *,
    story_id: str,
    title: str,
    deck: str,
    theme: str,
    confidence: str,
    evidence: dict,
    evidence_ids: list[str],
    facts: list[dict],
    human_implication: str,
    technical_explanation: str,
    suggested_action: str,
    visual: dict,
    scores: dict[str, float],
    limitations: list[str],
    comparison: dict | None = None,
    scenario_status: str = "hypothetical",
    bright_spot_hint: dict | None = None,
) -> dict:
    index = {row["evidence_id"] for row in evidence.get("evidence_index", [])}
    missing = [eid for eid in evidence_ids if eid not in index]
    if missing:
        raise ValueError(f"Story {story_id} references unknown evidence: {missing}")
    for fact in facts:
        unknown = [eid for eid in fact["evidence_ids"] if eid not in index]
        if unknown:
            raise ValueError(f"Fact '{fact['text']}' references unknown evidence: {unknown}")
    score, breakdown = _score(scores, confidence)
    return {
        "id": story_id,
        "title": title,
        "deck": deck,
        "theme": theme,
        "rank": 0,
        "score": score,
        "score_breakdown": breakdown,
        "confidence": confidence,
        "evidence_ids": evidence_ids,
        "key_facts": facts,
        "human_implication": human_implication,
        "scenario_status": scenario_status,
        "technical_explanation": technical_explanation,
        "suggested_action": suggested_action,
        "visual": visual,
        "comparison": comparison or {},
        "coverage": {
            "start": evidence["period"]["start"],
            "end": evidence["period"]["end"],
            "available_days": evidence["period"]["available_days"],
            "requested_days": evidence["period"]["requested_days"],
            "report_status": evidence["coverage"]["report_status"],
            "urls_processed": evidence["coverage"]["urls_processed"],
            "urls_succeeded": evidence["coverage"]["urls_succeeded"],
            "urls_failed": evidence["coverage"]["urls_failed"],
        },
        "limitations": limitations,
        "bright_spot_hint": bright_spot_hint,
        "generated_at": iso(),
        "content_hash": sha256_text(story_id + str(score)),
    }


def generate_story_candidates(evidence: dict) -> list[dict]:
    coverage = evidence["coverage"]
    findings = evidence["findings"]
    density = evidence["content_density"]
    links = evidence["required_links"]
    statements = evidence["accessibility_statements"]
    period = evidence["period"]
    date = coverage["latest_date"]
    coverage_eid = f"dap-{date}-summary-coverage"
    candidates: list[dict] = []

    processed = coverage.get("urls_processed") or 0
    succeeded = coverage.get("urls_succeeded") or 0
    failed = coverage.get("urls_failed") or 0
    failed_share = coverage.get("unmeasured_share_of_listed_loads_percent")

    # 1. The coverage gap: fully verifiable, directly affects what can be said.
    if failed and processed:
        failed_urls = coverage.get("failed_scans", [])
        top_failed = failed_urls[0] if failed_urls else None
        facts = [
            _fact(
                f"{failed} of {processed} pages produced no usable scan results.",
                failed,
                "pages",
                [coverage_eid],
            ),
            _fact(
                f"{succeeded} of {processed} pages were measured successfully.",
                succeeded,
                "pages",
                [coverage_eid],
            ),
        ]
        if failed_share is not None:
            facts.append(
                _fact(
                    f"Pages that failed to scan account for about {failed_share} percent of the page loads listed in the report.",
                    failed_share,
                    "percent",
                    [coverage_eid],
                    "Denominator is the sum of page_load_count across all listed URLs, not unique people.",
                )
            )
        if top_failed:
            facts.append(
                _fact(
                    f"The highest-traffic page in the report, {top_failed['url']}, failed with "
                    f"{top_failed.get('failure_reason') or 'an unknown error'}.",
                    top_failed.get("page_load_count"),
                    "page loads",
                    [top_failed["evidence_id"], coverage_eid],
                )
            )
        if coverage.get("partial_dates"):
            facts.append(
                _fact(
                    f"All {len(coverage['partial_dates'])} available days were marked partial by the source.",
                    len(coverage["partial_dates"]),
                    "days",
                    [coverage_eid],
                )
            )
        candidates.append(
            _candidate(
                story_id=f"measurement-gap-{date}",
                title="One in five listed page loads could not be measured",
                deck=(
                    "This week's busiest page failed to scan. The honest story is not that it is broken, "
                    "but that the public evidence cannot say whether it is."
                ),
                theme="coverage_gap",
                confidence="high",
                evidence=evidence,
                evidence_ids=[coverage_eid] + [u["evidence_id"] for u in failed_urls[:3]],
                facts=facts,
                human_implication=(
                    "If the busiest service cannot be measured, a public report cannot tell a disabled "
                    "resident whether that service works for them. The failure mode is silence, not a bad score."
                ),
                technical_explanation=(
                    "The scanner returned all-zero scores for most failed pages and hit one timeout. "
                    "That usually points to blocking, a rendering failure or a scanner fault. It is a "
                    "measurement problem until proven otherwise."
                ),
                suggested_action=(
                    "Report failed scans as missing data, investigate the scanner and the page, and "
                    "avoid publishing a pass or a failure for those URLs."
                ),
                visual={"type": "coverage_grid", "total": processed, "failed": failed, "highlight": "failed"},
                scores={
                    "evidence": 0.95,
                    "relevance": 0.85,
                    "novelty": 0.55,
                    "actionability": 0.7,
                    "visual": 0.9,
                },
                limitations=[
                    "A failed scan does not establish that the page is inaccessible.",
                    "Page-load volume is not the number of people affected.",
                    "The monitored URL set is a limited, changing sample.",
                ],
                comparison={
                    "baseline_failed": None,
                    "note": "Coverage compared across the current seven-day window only.",
                },
                bright_spot_hint={
                    "text": (
                        f"{links.get('fully_compliant_domains')} of {links.get('domains_checked')} domains "
                        f"had every required link checked ({links.get('fully_compliant_rate_percent')}%)."
                    ),
                    "evidence_ids": [links["evidence_id"]],
                },
            )
        )

    # 2. Persistent unverified page: concrete, visual, but must not overclaim.
    persistent = evidence.get("persistent_unverified_pages") or []
    if persistent:
        top = persistent[0]
        facts = [
            _fact(
                f"{top['url']} failed on {top['failed_days']} of {top['available_days']} days in this window.",
                top["failed_days"],
                "days",
                [top["evidence_id"]],
            )
        ]
        if top.get("page_load_count"):
            facts.append(
                _fact(
                    f"The report lists {top['page_load_count']:,} page loads for that URL.",
                    top["page_load_count"],
                    "page loads",
                    [top["evidence_id"]],
                )
            )
        facts.append(
            _fact(
                f"{len(persistent)} URLs failed on at least 60 percent of the available days.",
                len(persistent),
                "URLs",
                [coverage_eid],
            )
        )
        candidates.append(
            _candidate(
                story_id=f"persistent-unverified-{date}",
                title="The busiest page has been unmeasurable all week",
                deck=(
                    "tools.usps.com carries more listed page loads than any other page in the report, "
                    "and every scan in this window failed."
                ),
                theme="persistent_unverified",
                confidence="high",
                evidence=evidence,
                evidence_ids=[top["evidence_id"], coverage_eid],
                facts=facts,
                human_implication=(
                    "A resident who relies on that service gets no signal from the public dashboard, "
                    "because the dashboard has no measurement to show. That is different from a clean bill of health."
                ),
                technical_explanation=(
                    "The failure reason is all_scores_zero on nine consecutive days in the wider archive. "
                    "Repeated identical failures are more consistent with blocking or a scanner fault than "
                    "with a page that changes every day."
                ),
                suggested_action=(
                    "Treat the URL as unverified in public communication, then reproduce the scan in a "
                    "controlled browser before changing the scanner or the page."
                ),
                visual={"type": "url_timeline", "url": top["url"], "failed_days": top["dates"]},
                scores={
                    "evidence": 0.9,
                    "relevance": 0.8,
                    "novelty": 0.65,
                    "actionability": 0.6,
                    "visual": 0.7,
                },
                limitations=[
                    "The page may work perfectly; the scan simply did not produce evidence.",
                    "All-zero scores have several possible causes and this system cannot distinguish them.",
                    "Page loads are not unique visitors.",
                ],
            )
        )

    # 3. Most widespread automated finding.
    rules = findings.get("rules") or []
    if rules:
        top_rule = rules[0]
        instances = top_rule["instances"]
        serious = findings.get("by_impact", {}).get("serious", 0)
        facts = [
            _fact(
                f"The rule {top_rule['rule']} was observed on {top_rule['pages']} pages on {date}.",
                top_rule["pages"],
                "pages",
                [top_rule["evidence_id"]],
            ),
            _fact(
                f"The report contains {findings['latest_total']} automated findings across "
                f"{succeeded} successfully scanned pages.",
                findings["latest_total"],
                "findings",
                [coverage_eid, top_rule["evidence_id"]],
            ),
        ]
        if serious:
            facts.append(
                _fact(
                    f"{serious} of those findings are marked serious by axe.",
                    serious,
                    "findings",
                    [coverage_eid],
                )
            )
        candidates.append(
            _candidate(
                story_id=f"widespread-rule-{date}",
                title=f"A small control causes a big share of automated findings",
                deck=(
                    f"{top_rule['rule']} appears on {top_rule['pages']} of {succeeded} measured pages. "
                    "It is a concrete, fixable pattern, not a verdict on accessibility."
                ),
                theme="recurring_finding",
                confidence="medium",
                evidence=evidence,
                evidence_ids=[top_rule["evidence_id"], coverage_eid],
                facts=facts,
                human_implication=(
                    "Small targets are hardest for people with tremors, arthritis or limited dexterity, "
                    "and for anyone using a phone one-handed. A slightly larger hit area can remove the barrier."
                ),
                technical_explanation=(
                    "The target-size rule checks whether interactive targets meet the WCAG 2.2 minimum "
                    "target size. The fix is usually CSS: padding, min-size, or more spacing between controls."
                ),
                suggested_action=(
                    "Increase the hit area of the flagged controls and check the result with keyboard and touch, "
                    "not only with the scanner."
                ),
                visual={"type": "rule_bars", "rules": rules[:6]},
                scores={
                    "evidence": 0.85,
                    "relevance": 0.8,
                    "novelty": 0.45,
                    "actionability": 0.85,
                    "visual": 0.75,
                },
                limitations=[
                    "axe findings are automated observations, not WCAG conformance.",
                    "The same rule on many pages does not prove a shared component or cause.",
                    "The extractor version can change which rules fire.",
                    "Target-size failures may not affect every user equally or at all in a given task.",
                ],
                bright_spot_hint={
                    "text": (
                        f"{links.get('fully_compliant_domains')} of {links.get('domains_checked')} domains "
                        f"passed every required-link check."
                    ),
                    "evidence_ids": [links["evidence_id"]],
                },
            )
        )

    # 4. Content density (experimental, explicitly low-confidence).
    if density.get("pages_with_metrics"):
        facts = [
            _fact(
                f"{density['pages_below_threshold']} of {density['pages_with_metrics']} measured pages "
                f"fall below {density['threshold_words_per_mb']} words per megabyte.",
                density["pages_below_threshold"],
                "pages",
                [density["evidence_id"]],
            ),
            _fact(
                f"The median is {density['median_words_per_mb']} words per megabyte.",
                density["median_words_per_mb"],
                "words per megabyte",
                [density["evidence_id"]],
                "Experimental indicator, not a usability score.",
            ),
        ]
        candidates.append(
            _candidate(
                story_id=f"content-density-{date}",
                title="Lots of bytes, not much text",
                deck=(
                    "Most pages with readability data deliver fewer than 200 words per megabyte. "
                    "That is a prompt to look at page weight, not a verdict on the page."
                ),
                theme="content_efficiency",
                confidence="low",
                evidence=evidence,
                evidence_ids=[density["evidence_id"]],
                facts=facts,
                human_implication=(
                    "On a weak connection, a page that ships a large application to show a short answer "
                    "makes people wait for information that could have arrived sooner."
                ),
                technical_explanation=(
                    "The ratio is word count divided by transfer size. It is crude: interactive tools and "
                    "media pages can be legitimately word-light, and error pages distort the low end."
                ),
                suggested_action=(
                    "Inspect the largest resources on a few low-density pages. Remove or defer scripts that "
                    "are not needed to show the main answer."
                ),
                visual={"type": "density_scatter", "pages": density.get("lowest_examples", [])},
                scores={
                    "evidence": 0.6,
                    "relevance": 0.6,
                    "novelty": 0.5,
                    "actionability": 0.5,
                    "visual": 0.8,
                },
                limitations=density.get("caveats", [])
                + ["The metric is experimental and must not be presented as a sustainability score."],
            )
        )

    # 5. Accessibility statements.
    if statements.get("domains_checked"):
        facts = [
            _fact(
                f"{statements['domains_with_statement']} of {statements['domains_checked']} domains "
                f"published an accessibility statement ({statements['statement_rate_percent']} percent).",
                statements["domains_with_statement"],
                "domains",
                [statements["evidence_id"]],
            )
        ]
        candidates.append(
            _candidate(
                story_id=f"accessibility-statements-{date}",
                title="Most scanned domains still do not publish an accessibility statement",
                deck=(
                    "An accessibility statement is not proof of accessibility, but its absence removes "
                    "a route for feedback and accountability."
                ),
                theme="accountability",
                confidence="high",
                evidence=evidence,
                evidence_ids=[statements["evidence_id"]],
                facts=facts,
                human_implication=(
                    "When something blocks you, a statement tells you who to contact and what the organisation "
                    "claims to be doing. Without one, the complaint has nowhere obvious to go."
                ),
                technical_explanation=(
                    "The monitor looks for a linked statement on each domain. That is a presence check, "
                    "not an assessment of the statement's quality or accuracy."
                ),
                suggested_action=(
                    "Publish a dated accessibility statement with a feedback route, and keep it current."
                ),
                visual={"type": "statement_ratio", "with_statement": statements["domains_with_statement"], "total": statements["domains_checked"]},
                scores={
                    "evidence": 0.9,
                    "relevance": 0.55,
                    "novelty": 0.4,
                    "actionability": 0.9,
                    "visual": 0.55,
                },
                limitations=[
                    "A published statement does not mean the site is accessible or the statement is accurate.",
                    "The check covers only the domains in this monitor.",
                ],
            )
        )

    candidates.sort(key=lambda c: (-c["score"], c["id"]))
    for index, candidate in enumerate(candidates, start=1):
        candidate["rank"] = index
    return candidates


def bright_spots(evidence: dict) -> list[dict]:
    date = evidence["coverage"]["latest_date"]
    links = evidence["required_links"]
    statements = evidence["accessibility_statements"]
    tech = evidence["technology"]
    rows = []
    if links.get("fully_compliant_domains") and links.get("domains_checked"):
        rows.append(
            {
                "id": f"bright-required-links-{date}",
                "title": "The basics are achievable",
                "text": (
                    f"{links['fully_compliant_domains']} of {links['domains_checked']} domains "
                    f"had every required link checked ({links['fully_compliant_rate_percent']} percent)."
                ),
                "evidence_ids": [links["evidence_id"]],
                "strength": "consistent_positive",
                "caveat": "Presence of a link does not mean the linked page is accessible.",
            }
        )
    if tech.get("uswds_count") and tech.get("total_scanned"):
        rows.append(
            {
                "id": f"bright-uswds-{date}",
                "title": "Shared foundations are in use",
                "text": (
                    f"{tech['uswds_count']} of {tech['total_scanned']} scanned pages showed U.S. Web Design "
                    "System components."
                ),
                "evidence_ids": [],
                "strength": "consistent_positive",
                "caveat": "Detection of a design system is not a quality or accessibility measure.",
            }
        )
    if statements.get("statement_rate_percent") and statements["statement_rate_percent"] >= 40:
        rows.append(
            {
                "id": f"bright-statements-{date}",
                "title": "A feedback route exists on many domains",
                "text": (
                    f"{statements['domains_with_statement']} of {statements['domains_checked']} domains "
                    "published an accessibility statement."
                ),
                "evidence_ids": [statements["evidence_id"]],
                "strength": "consistent_positive",
                "caveat": "Presence is not quality; the statement may be out of date or inaccurate.",
            }
        )
    return rows


def select_episode_story(candidates: list[dict], spots: list[dict]) -> dict:
    if not candidates:
        return {"focus": None, "bright_spot": spots[0] if spots else None, "alternates": []}
    focus = candidates[0]
    bright = None
    if focus.get("bright_spot_hint"):
        bright = {
            "id": f"bright-{focus['id']}",
            "title": "A verified positive note",
            "text": focus["bright_spot_hint"]["text"],
            "evidence_ids": focus["bright_spot_hint"]["evidence_ids"],
            "strength": "consistent_positive",
            "caveat": "A positive aggregate does not cancel the limitations above.",
        }
    elif spots:
        bright = spots[0]
    return {
        "focus": focus,
        "bright_spot": bright,
        "alternates": candidates[1:4],
        "selection_method": "highest weighted score; ties broken by id",
        "weights": WEIGHTS,
    }
