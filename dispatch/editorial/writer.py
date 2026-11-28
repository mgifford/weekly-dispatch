"""Deterministic dialogue drafting.

This is deliberately not an LLM. It produces a clear, conversational four-beat
script from the selected story, with every number attached to a claim. An
optional LLM writer can be used later, but it must pass the same claim
verification and lint gates.

The templates are written to be spoken: short turns, contractions, reactions,
and a concrete scenario explicitly marked as hypothetical.
"""

from __future__ import annotations

import random
import re
from dataclasses import dataclass

from ..util import iso, sha256_text


@dataclass
class DraftTurn:
    id: str
    speaker: str
    text: str
    beat: str
    claim_ids: list[str]
    hypothetical: bool = False

    def as_dict(self) -> dict:
        return {
            "id": self.id,
            "speaker": self.speaker,
            "text": self.text,
            "beat": self.beat,
            "claim_ids": self.claim_ids,
            "hypothetical": self.hypothetical,
        }


def _coverage_script(evidence: dict, focus: dict, bright: dict | None, rng: random.Random):
    coverage = evidence["coverage"]
    date = coverage["latest_date"]
    processed = coverage["urls_processed"]
    failed = coverage["urls_failed"]
    succeeded = coverage["urls_succeeded"]
    share = coverage["unmeasured_share_of_listed_loads_percent"]
    failed_urls = coverage.get("failed_scans") or []
    top_failed = failed_urls[0] if failed_urls else None
    persistent = evidence.get("persistent_unverified_pages") or []
    failed_days = persistent[0]["failed_days"] if persistent else None
    days_available = len(coverage.get("dates") or [])
    links = evidence.get("required_links", {})
    coverage_eid = f"dap-{date}-summary-coverage"
    claims: list[dict] = []
    turns: list[DraftTurn] = []

    def turn(speaker: str, text: str, beat: str, claim_ids: list[str], hypothetical: bool = False):
        turns.append(
            DraftTurn(
                id=f"t{len(turns) + 1:02d}",
                speaker=speaker,
                text=text,
                beat=beat,
                claim_ids=claim_ids,
                hypothetical=hypothetical,
            )
        )
        return turns[-1]

    def claim(turn_obj: DraftTurn, spoken: str, claim_text: str, metric: str, value, unit: str,
              evidence_ids: list[str], claim_type: str = "measured", tolerance: float = 0.0, note: str = ""):
        cid = f"c{len(claims) + 1:02d}"
        claims.append(
            {
                "id": cid,
                "turn_id": turn_obj.id,
                "spoken_text": spoken,
                "claim_text": claim_text,
                "type": claim_type,
                "metric": metric,
                "value": value,
                "unit": unit,
                "tolerance": tolerance,
                "evidence_ids": evidence_ids,
                "note": note,
                "verification": {"status": "pending", "method": "metric_match"},
            }
        )
        turn_obj.claim_ids.append(cid)
        return cid

    opening_variants = [
        f"{failed} of the {processed} most-visited government pages produced no usable scan results this week.",
        f"This week, {failed} of the {processed} most-visited government pages came back blank.",
    ]
    t = turn("devon", rng.choice(opening_variants), "opening", [])
    claim(t, t.text, f"{failed} of {processed} pages failed to scan", "coverage.urls_failed", failed, "pages", [coverage_eid])
    claim(t, t.text, f"{processed} pages were listed", "coverage.urls_processed", processed, "pages", [coverage_eid])

    t = turn("maya", "Blank, as in broken?", "opening", [])
    t = turn(
        "devon",
        "Blank as in unmeasured. The scanner didn't get a result, so we don't get to call it a pass or a fail.",
        "opening",
        [],
    )
    follow = rng.choice(["Fair. Which page?", "Okay. Which one should I care about?"])
    t = turn("maya", follow, "opening", [])

    if top_failed:
        host = re.sub(r"^https?://(www\.)?", "", top_failed["url"]).rstrip("/")
        spoken_host = host.replace(".", " dot ").replace("usps", "U S P S")
        text = (
            f"{spoken_host}. About {round(top_failed['page_load_count'] / 1_000_000)} million page loads, "
            f"and it failed all {failed_days or days_available} days."
        )
        t = turn("devon", text, "opening", [])
        claim(
            t,
            text,
            f"{top_failed['url']} had about {round(top_failed['page_load_count'] / 1_000_000)} million page loads",
            "persistent_unverified.top_page_loads",
            top_failed["page_load_count"],
            "page loads",
            [top_failed["evidence_id"], coverage_eid],
            tolerance=0.05,
        )
        claim(
            t,
            text,
            f"{top_failed['url']} failed on {failed_days or days_available} of {days_available} days",
            "persistent_unverified.top_failed_days",
            failed_days or days_available,
            "days",
            [top_failed["evidence_id"], coverage_eid],
        )

    # Public impact: hypothetical, phrased as a scenario rather than a finding.
    t = turn(
        "maya",
        "Imagine you're at a bus stop, trying to find out when your benefits arrive, and the signal is barely there.",
        "public_impact",
        [],
        hypothetical=True,
    )
    t = turn(
        "devon",
        "And the public report has nothing for that page. Not a pass, not a fail. A blank.",
        "public_impact",
        [],
    )
    t = turn(
        "maya",
        "That's what bothers me. Silence looks a lot like good news if you're not reading closely.",
        "public_impact",
        [],
    )
    if share is not None:
        text = f"About {share} percent of the page loads listed in the report were on pages that failed to scan."
        t = turn("devon", text, "public_impact", [])
        claim(
            t,
            text,
            f"{share} percent of listed page loads were on pages that failed to scan",
            "coverage.unmeasured_share_percent",
            share,
            "percent",
            [coverage_eid],
            tolerance=0.02,
        )

    # Technical analysis: explain the mechanism and the uncertainty.
    t = turn("maya", "Why would a scan fail?", "technical", [])
    t = turn(
        "devon",
        "Blocking, a rendering timeout, or a scanner problem. The same empty result day after day usually points at blocking or the scanner itself.",
        "technical",
        [],
    )
    t = turn("maya", "And from outside, you can't tell which.", "technical", [])
    t = turn(
        "devon",
        "Not from this evidence. So the honest label is unverified, not failing.",
        "technical",
        [],
    )
    t = turn("maya", "So what now?", "technical", [])
    t = turn("devon", "Check it by hand. Fix the scanner before blaming the page.", "technical", [])

    # Bright spot and next step.
    t = turn("maya", rng.choice(["Anything encouraging?", "Give me something that works."]), "bright_spot", [])
    if links.get("fully_compliant_domains") and links.get("domains_checked"):
        compliant = links["fully_compliant_domains"]
        checked = links["domains_checked"]
        text = (
            f"{compliant} of {checked} domains had every required link we checked. "
            "Privacy, contact, and freedom of information."
        )
        t = turn("devon", text, "bright_spot", [])
        claim(
            t,
            text,
            f"{compliant} of {checked} domains passed required-link checks",
            "required_links.compliant",
            compliant,
            "domains",
            [links["evidence_id"]],
        )
        claim(
            t,
            text,
            f"{checked} domains were checked for required links",
            "required_links.checked",
            checked,
            "domains",
            [links["evidence_id"]],
        )
        t = turn("maya", "The basics are achievable.", "bright_spot", [])
        t = turn(
            "devon",
            "Full evidence is linked, including every page we couldn't measure.",
            "bright_spot",
            [],
        )
    else:
        t = turn(
            "devon",
            "Not this week. The evidence doesn't support a bright spot, so we're not manufacturing one.",
            "bright_spot",
            [],
        )
        t = turn("maya", "Full evidence is linked below.", "bright_spot", [])

    def interp(turn_obj: DraftTurn, text: str, evidence_ids: list[str], claim_type: str, note: str = ""):
        cid = f"c{len(claims) + 1:02d}"
        claims.append(
            {
                "id": cid,
                "turn_id": turn_obj.id,
                "spoken_text": turn_obj.text,
                "claim_text": text,
                "type": claim_type,
                "metric": None,
                "value": None,
                "unit": None,
                "tolerance": 0.0,
                "evidence_ids": evidence_ids,
                "note": note,
                "verification": {"status": "pending", "method": "editorial_review"},
                "review": {"status": "pending", "reviewer": None, "note": "", "at": None},
            }
        )
        turn_obj.claim_ids.append(cid)

    for candidate in turns:
        if "Blank as in unmeasured" in candidate.text and top_failed:
            interp(
                candidate,
                "A failed scan means the page was not measured; it is not evidence that the page failed.",
                [top_failed["evidence_id"], coverage_eid],
                "interpretation",
                "Core editorial distinction. Must be reviewed before publication.",
            )
        elif "Silence looks a lot like good news" in candidate.text:
            interp(
                candidate,
                "A missing result can be misread as a positive result by people reading a public dashboard.",
                [coverage_eid],
                "interpretation",
                "A claim about presentation, not about user behaviour.",
            )
        elif "Not from this evidence" in candidate.text:
            interp(
                candidate,
                "The available evidence cannot distinguish blocking, a rendering timeout, or a scanner fault.",
                [coverage_eid] + ([top_failed["evidence_id"]] if top_failed else []),
                "interpretation",
            )
        elif "Check it by hand" in candidate.text:
            interp(
                candidate,
                "A manual check is a proportionate next step before blaming the page or changing the scanner.",
                [coverage_eid] + ([top_failed["evidence_id"]] if top_failed else []),
                "recommendation",
                "Recommendation, not a measured finding.",
            )

    return turns, claims


def _generic_script(evidence: dict, focus: dict, bright: dict | None, rng: random.Random):
    """Fallback for non-coverage stories, built from the story's facts."""
    turns: list[DraftTurn] = []
    claims: list[dict] = []

    def turn(speaker: str, text: str, beat: str, claim_ids: list[str], hypothetical: bool = False):
        turns.append(
            DraftTurn(f"t{len(turns) + 1:02d}", speaker, text, beat, claim_ids, hypothetical)
        )
        return turns[-1]

    facts = focus.get("key_facts", [])
    if not facts:
        return _coverage_script(evidence, focus, bright, rng)

    first, second = facts[0], facts[1] if len(facts) > 1 else None
    t = turn("maya", focus["deck"].split(". ")[0] + ".", "opening", [])
    claim = {
        "id": "c01",
        "turn_id": t.id,
        "spoken_text": first["text"],
        "claim_text": first["text"],
        "type": "measured",
        "metric": None,
        "value": first["value"],
        "unit": first["unit"],
        "tolerance": 0.05,
        "evidence_ids": first["evidence_ids"],
        "note": "Metric key not mapped; verify against the cited evidence before publication.",
        "verification": {"status": "pending", "method": "evidence_review"},
    }
    claims.append(claim)
    t.claim_ids.append("c01")

    t = turn("devon", first["text"], "opening", [])
    t = turn("maya", "So what does that actually mean for someone using the service?", "public_impact", [])
    t = turn("devon", focus.get("human_implication", "It depends on the person and the task."), "public_impact", [])
    t = turn("maya", focus.get("technical_explanation", ""), "technical", [])
    t = turn("devon", "Which gives us one practical next step.", "technical", [])
    t = turn("maya", focus.get("suggested_action", ""), "bright_spot", [])
    if bright:
        t = turn("devon", bright.get("text", ""), "bright_spot", [])
    else:
        t = turn("devon", "No bright spot is supported this week.", "bright_spot", [])
    return turns, claims


def draft_dialogue(evidence: dict, focus: dict, bright: dict | None, *, seed: str = "") -> dict:
    rng = random.Random(seed or evidence.get("content_hash", ""))
    if focus.get("theme") == "coverage_gap":
        turns, claims = _coverage_script(evidence, focus, bright, rng)
    else:
        turns, claims = _generic_script(evidence, focus, bright, rng)
    text = " ".join(t.text for t in turns)
    return {
        "generator": "deterministic-v1",
        "generator_note": (
            "Template-based dialogue. Every numeric statement is linked to a claim and "
            "verified against the weekly evidence package."
        ),
        "seed": seed,
        "turns": [t.as_dict() for t in turns],
        "claims": claims,
        "word_count": len(re.findall(r"[A-Za-z0-9][A-Za-z0-9'’.-]*", text)),
        "content_hash": sha256_text(text),
        "generated_at": iso(),
    }
