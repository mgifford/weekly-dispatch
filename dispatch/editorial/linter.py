"""Editorial linter for spoken dialogue.

It flags problems; it does not rewrite the script and it does not block on style.
Every issue can be overridden with a recorded reason. Numeric sentences are
checked against the claim registry rather than heuristically "fact-checked".
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field

WPS = 2.35  # planning estimate only; final runtime is measured from audio
TARGET_MIN_S = 80
TARGET_MAX_S = 100

ACRONYM_RE = re.compile(r"\b[A-Z][A-Z0-9]{1,5}\b")
SENTENCE_RE = re.compile(r"[^.!?]+[.!?]?")
NUMBER_WORDS = {
    "zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten",
    "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen",
    "nineteen", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety",
    "hundred", "thousand", "million", "billion", "percent", "half", "quarter", "double",
}
GLOSSARY = {
    "WCAG": "Web Content Accessibility Guidelines",
    "FOIA": "Freedom of Information Act",
    "DAP": "Digital Analytics Program",
    "HTTP": "Hypertext Transfer Protocol",
    "API": "application programming interface",
    "URL": "web address",
    "PDF": "PDF document",
    "CMS": "content management system",
    "USWDS": "U.S. Web Design System",
    "HTML": "HTML",
    "CSS": "CSS",
    "SEO": "search engine optimisation",
    "LCP": "largest contentful paint",
    "Lighthouse": "Lighthouse",
}
TRANSITIONS = ("Additionally", "Furthermore", "Moreover", "In conclusion", "In summary", "Thus,")
AGREEMENTS = ("Exactly.", "Right.", "Absolutely.", "Indeed.", "Correct.")


@dataclass
class Issue:
    code: str
    severity: str  # info | warning | error
    message: str
    turn_id: str | None = None
    suggestion: str = ""
    waivable: bool = True

    def as_dict(self) -> dict:
        return {
            "code": self.code,
            "severity": self.severity,
            "message": self.message,
            "turn_id": self.turn_id,
            "suggestion": self.suggestion,
            "waivable": self.waivable,
        }


def _syllables(word: str) -> int:
    word = re.sub(r"[^a-z]", "", word.lower())
    if not word:
        return 0
    groups = re.findall(r"[aeiouy]+", word)
    count = len(groups)
    if word.endswith("e") and count > 1 and not word.endswith(("le", "ee")):
        count -= 1
    return max(1, count)


def flesch_reading_ease(text: str) -> float:
    sentences = max(1, len(SENTENCE_RE.findall(text)))
    words = re.findall(r"[A-Za-z']+", text)
    if not words:
        return 100.0
    syllables = sum(_syllables(w) for w in words)
    return round(206.835 - 1.015 * (len(words) / sentences) - 84.6 * (syllables / len(words)), 1)


def estimate_duration_s(turns: list[dict], wps: float = WPS) -> float:
    words = sum(len(re.findall(r"[A-Za-z0-9][A-Za-z0-9'’.-]*", t.get("text", ""))) for t in turns)
    return round(words / wps, 1)


def _has_expansion(acronym: str, turn_text: str, all_text: str) -> bool:
    if acronym in GLOSSARY and GLOSSARY[acronym] != acronym:
        expansion = GLOSSARY[acronym]
        if expansion.lower() in (turn_text + " " + all_text).lower():
            return True
    # "WCAG, which stands for ..." or "WCAG (Web Content ...)"
    pattern = rf"{re.escape(acronym)}[^.]{{0,40}}(?:stands for|means|is short for|\()"
    return bool(re.search(pattern, turn_text, re.I))


def lint_script(
    turns: list[dict],
    claims: list[dict] | None = None,
    *,
    target_duration_s: float = 90,
) -> dict:
    claims = claims or []
    issues: list[Issue] = []
    claims_by_turn: dict[str, list[dict]] = {}
    for claim in claims:
        claims_by_turn.setdefault(claim.get("turn_id"), []).append(claim)
    full_text = " ".join(t.get("text", "") for t in turns)
    words = re.findall(r"[A-Za-z0-9][A-Za-z0-9'’.-]*", full_text)
    word_count = len(words)
    estimate = estimate_duration_s(turns)

    if not turns:
        issues.append(Issue("empty-script", "error", "The script has no dialogue turns.", waivable=False))
        return _result(issues, word_count, estimate, target_duration_s, turns, claims)

    if estimate > TARGET_MAX_S:
        issues.append(
            Issue(
                "runtime-long",
                "warning",
                f"Estimated runtime is {estimate:.0f}s, above the {TARGET_MAX_S}s target for a 90-second episode.",
                suggestion="Cut a turn or tighten two explanations; do not speed up the voice to fix structure.",
            )
        )
    if estimate < 65:
        issues.append(
            Issue(
                "runtime-short",
                "warning",
                f"Estimated runtime is {estimate:.0f}s, well below the target.",
                suggestion="Add a concrete example or a reaction; do not pad with statistics.",
            )
        )

    # Per-turn checks
    for turn in turns:
        text = turn.get("text", "").strip()
        turn_id = turn.get("id")
        turn_words = re.findall(r"[A-Za-z0-9][A-Za-z0-9'’.-]*", text)
        if len(turn_words) > 70:
            issues.append(
                Issue(
                    "turn-too-long",
                    "error",
                    f"Turn {turn_id} is {len(turn_words)} words. That is a monologue, not a conversation.",
                    turn_id,
                    "Split it; let the other host react or ask a question.",
                )
            )
        elif len(turn_words) > 45:
            issues.append(
                Issue(
                    "turn-long",
                    "warning",
                    f"Turn {turn_id} is {len(turn_words)} words.",
                    turn_id,
                    "Split it into two turns or cut to the essential clause.",
                )
            )
        for sentence in SENTENCE_RE.findall(text):
            sentence_words = re.findall(r"[A-Za-z0-9'’.-]+", sentence)
            if len(sentence_words) > 30:
                issues.append(
                    Issue(
                        "sentence-too-long",
                        "warning",
                        f"A sentence in {turn_id} runs to {len(sentence_words)} words.",
                        turn_id,
                        "Break it at the comma; spoken sentences need breathing room.",
                    )
                )
        if text.startswith(TRANSITIONS):
            issues.append(
                Issue(
                    "unnatural-transition",
                    "warning",
                    f"Turn {turn_id} starts with a written-essay transition.",
                    turn_id,
                    "Start with the point, or with a real reaction.",
                )
            )
        jargon = re.findall(r"\b[a-z]+_[a-z_]+\b", text)
        if jargon:
            issues.append(
                Issue(
                    "jargon-identifier",
                    "warning",
                    f"Turn {turn_id} contains a code identifier: {', '.join(sorted(set(jargon)))}.",
                    turn_id,
                    "Translate it into a human phrase; identifiers belong in evidence, not dialogue.",
                )
            )

    # Number / claim linkage
    number_turns = []
    for turn in turns:
        text = turn.get("text", "")
        has_digit = bool(re.search(r"\d", text))
        words_lower = set(re.findall(r"[a-z]+", text.lower()))
        has_number_word = bool(words_lower & NUMBER_WORDS)
        if (has_digit or has_number_word) and not claims_by_turn.get(turn.get("id")):
            number_turns.append(turn)
            issues.append(
                Issue(
                    "number-without-claim",
                    "error",
                    f"Turn {turn.get('id')} states a number or quantity with no linked claim.",
                    turn.get("id"),
                    "Link the statement to evidence, or remove the number.",
                )
            )
    if len(claims) > 8:
        issues.append(
            Issue(
                "too-many-statistics",
                "warning",
                f"{len(claims)} claims in one episode is a lot to absorb.",
                suggestion="Keep the three or four that carry the story; move the rest to the evidence page.",
            )
        )

    # Acronyms
    seen_acronyms = set()
    for turn in turns:
        text = turn.get("text", "")
        for acronym in ACRONYM_RE.findall(text):
            if acronym in {"I", "A", "US", "U.S"}:
                continue
            if acronym not in seen_acronyms:
                seen_acronyms.add(acronym)
                if not _has_expansion(acronym, text, full_text):
                    issues.append(
                        Issue(
                            "unexplained-acronym",
                            "warning",
                            f"{acronym} is used without an explanation.",
                            turn.get("id"),
                            f"Say what it means once: {GLOSSARY.get(acronym, 'a short expansion')}.",
                        )
                    )
    if len(seen_acronyms) > 6:
        issues.append(
            Issue(
                "acronym-density",
                "warning",
                f"{len(seen_acronyms)} distinct acronyms in one short episode.",
                suggestion="Pick the ones the story needs; leave the rest in the transcript.",
            )
        )

    # Repetition
    shingles = Counter()
    for turn in turns:
        tokens = re.findall(r"[a-z']+", turn.get("text", "").lower())
        for index in range(len(tokens) - 3):
            shingle = " ".join(tokens[index : index + 4])
            shingles[shingle] += 1
    repeated = [(s, n) for s, n in shingles.items() if n >= 2]
    if repeated:
        sample = ", ".join(f"'{s}'" for s, _ in repeated[:3])
        issues.append(
            Issue(
                "repeated-phrase",
                "warning",
                f"Repeated four-word phrases: {sample}.",
                suggestion="Vary the phrasing or cut the repetition.",
            )
        )

    # Names and agreement tics
    for name in ("Maya", "Devon"):
        count = len(re.findall(rf"\b{name}\b", full_text))
        if count > 2:
            issues.append(
                Issue(
                    "name-overuse",
                    "warning",
                    f"{name} is addressed {count} times by name.",
                    suggestion="People who know each other do not use names this often.",
                )
            )
    agreements = sum(
        1
        for turn in turns
        if any(turn.get("text", "").strip().startswith(word) for word in AGREEMENTS)
    )
    if agreements > 3:
        issues.append(
            Issue(
                "agreement-loop",
                "warning",
                f"{agreements} turns open with bare agreement.",
                suggestion="Replace some agreements with a qualification, a question or a new detail.",
            )
        )

    # Consecutive monologues
    streak = 1
    for previous, current in zip(turns, turns[1:]):
        if previous.get("speaker") == current.get("speaker"):
            streak += 1
            if streak > 2:
                issues.append(
                    Issue(
                        "monologue-streak",
                        "warning",
                        f"{current.get('speaker')} speaks for {streak} consecutive turns.",
                        current.get("id"),
                        "Let the other host react, challenge or ask.",
                    )
                )
        else:
            streak = 1

    # Readability
    ease = flesch_reading_ease(full_text)
    if ease < 50:
        issues.append(
            Issue(
                "reading-difficulty",
                "warning",
                f"Flesch reading ease is {ease}; this is harder than conversational speech should be.",
                suggestion="Shorten sentences and replace Latinate words with everyday ones.",
                waivable=True,
            )
        )

    result = _result(issues, word_count, estimate, target_duration_s, turns, claims)
    result["readability"]["flesch_reading_ease"] = ease
    result["statistics"]["acronyms"] = sorted(seen_acronyms)
    result["statistics"]["agreements"] = agreements
    return result


def _result(
    issues: list[Issue],
    word_count: int,
    estimate: float,
    target: float,
    turns: list[dict],
    claims: list[dict],
) -> dict:
    severity_counts = Counter(issue.severity for issue in issues)
    return {
        "schema_version": 1,
        "ok": severity_counts.get("error", 0) == 0,
        "issues": [issue.as_dict() for issue in issues],
        "counts": {
            "error": severity_counts.get("error", 0),
            "warning": severity_counts.get("warning", 0),
            "info": severity_counts.get("info", 0),
        },
        "statistics": {
            "words": word_count,
            "turns": len(turns),
            "claims": len(claims),
            "target_duration_s": target,
            "estimated_duration_s": estimate,
            "estimated_wps": round(word_count / estimate, 2) if estimate else None,
        },
        "readability": {"flesch_reading_ease": None},
        "note": (
            "Lint flags are editorial prompts, not publication gates. Errors require an explicit override."
        ),
    }


def apply_overrides(lint_result: dict, overrides: list[dict]) -> dict:
    """Record human overrides without deleting the original issues."""
    by_code = {}
    for override in overrides:
        key = (override.get("code"), override.get("turn_id"))
        by_code[key] = override
    resolved = []
    for issue in lint_result.get("issues", []):
        override = by_code.get((issue["code"], issue.get("turn_id")))
        if override:
            issue = {**issue, "overridden": True, "override_reason": override.get("reason", ""),
                     "override_by": override.get("reviewer", "local"), "overridden_at": override.get("at")}
        resolved.append(issue)
    remaining = [i for i in resolved if not i.get("overridden") and i["severity"] == "error"]
    return {
        **lint_result,
        "issues": resolved,
        "ok": not remaining,
        "overrides": overrides,
    }
