"""Server-rendered HTML for the episode dashboard.

Every function returns markup built from already-loaded state; nothing here
reads or writes files apart from the page shell in ``web/dashboard.html``. The
same functions produce the full page and the fragments HTMX swaps in, so the
page works with JavaScript disabled.

All episode, evidence and reviewer text is untrusted: it goes through ``h()``.
"""

from __future__ import annotations

from datetime import date
from html import escape
from string import Template
from urllib.parse import quote, urlsplit

from .config import WEB_DIR

DASH = "—"

# status value -> (button label, checkbox field, checkbox label, button class)
DECISIONS: dict[str, tuple[str, str | None, str, str]] = {
    "audio_approved": ("Approve audio", "confirm_audio", "I listened to the complete audio", ""),
    "visual_ready": ("Approve visuals", "confirm_visuals", "I watched the complete video", ""),
    "published": (
        "Mark publication-ready",
        "confirm_publication",
        "I checked claims, captions, disclosure and licences",
        "secondary",
    ),
    "blocked": ("Block production", None, "", "secondary"),
}


class FieldError(Exception):
    """A review form problem, tied to the field that should receive focus."""

    def __init__(self, message: str, field: str | None = None) -> None:
        super().__init__(message)
        self.field = field


# -- formatting --------------------------------------------------------
def h(value) -> str:
    return escape(str(value), quote=True)


def _words(value) -> str:
    return str(value or "").replace("_", " ")


def _short_date(value) -> str:
    try:
        day = date.fromisoformat(str(value))
    except ValueError:
        return DASH
    return f"{day.day} {day:%b}"


def _seconds(value) -> str:
    minutes, seconds = divmod(round(float(value or 0), 1), 60)
    return f"{int(minutes)}m {seconds:.1f}s" if minutes else f"{seconds:.1f}s"


def _badge(text: str, kind: str = "") -> str:
    return f'<span class="{h(f"badge {kind}".strip())}">{h(text)}</span>'


def _card(kicker: str, value, sub: str = "") -> str:
    tail = f'<p class="sub">{h(sub)}</p>' if sub else ""
    return f'<div class="card"><p class="kicker">{h(kicker)}</p><p class="value">{h(value)}</p>{tail}</div>'


def _web_link(url) -> str:
    """Link http(s) URLs only; anything else from the data is shown as text."""
    if urlsplit(str(url)).scheme not in {"http", "https"}:
        return h(url)
    return f'<a href="{h(url)}">{h(url)}</a>'


def _empty(text: str) -> str:
    return f'<p class="empty">{h(text)}</p>'


def _table(caption: str, columns: list[str], rows: list[str]) -> str:
    head = "".join(f'<th scope="col">{h(column)}</th>' for column in columns)
    return (
        f'<div class="table-wrap" role="group" aria-label="{h(caption)}" tabindex="0">'
        f'<table class="data"><caption>{h(caption)}</caption>'
        f"<thead><tr>{head}</tr></thead><tbody>{''.join(rows)}</tbody></table></div>"
    )


def _oob(out_of_band: bool) -> str:
    return ' hx-swap-oob="true"' if out_of_band else ""


# -- summary and episode -----------------------------------------------
def render_summary(detail: dict | None, *, oob: bool = False) -> str:
    if not detail or not detail.get("episode") or not detail.get("evidence"):
        body = _empty("No episode yet. Draft one with `dispatch episode draft`.")
    else:
        episode, evidence = detail["episode"], detail["evidence"]
        period = evidence.get("period") or {}
        coverage = evidence.get("coverage") or {}
        claims = episode.get("claims") or {}
        duration = (episode.get("audio") or {}).get("duration_s")
        body = (
            _card(
                "Reporting window",
                f"{_short_date(period.get('start'))} → {_short_date(period.get('end'))}",
                f"{period.get('available_days', DASH)} of {period.get('requested_days', DASH)} days available",
            )
            + _card(
                "Pages measured",
                f"{coverage.get('urls_succeeded', DASH)} / {coverage.get('urls_processed', DASH)}",
                f"{coverage.get('urls_failed', DASH)} failed · {coverage.get('report_status', DASH)}",
            )
            + _card(
                "Claims verified",
                f"{claims.get('verified', DASH)} / {claims.get('count', DASH)}",
                f"{claims['failed']} failed" if claims.get("failed") else "No failed claims",
            )
            + _card(
                "Review status",
                _words((episode.get("review") or {}).get("status") or "draft"),
                f"{_seconds(duration)} of audio" if duration else "No audio yet",
            )
        )
    return f'<div class="cards" id="summary"{_oob(oob)}>{body}</div>'


def render_status_line(episode: dict, *, oob: bool = False) -> str:
    status = (episode.get("review") or {}).get("status") or "draft"
    claims = episode.get("claims") or {}
    # review_required never changes after drafting; pending_review tracks decisions.
    pending = claims.get("pending_review", claims.get("review_required", 0))
    return (
        f'<div class="status-line" id="episode-status"{_oob(oob)}>'
        + _badge(_words(status), "good" if status == "audio_approved" else "")
        + _badge(f"{claims.get('verified', 0)} claims verified", "good")
        + _badge(f"{pending} need review", "" if pending else "good")
        + _badge(f"confidence: {(episode.get('editorial') or {}).get('confidence', DASH)}")
        + "</div>"
    )


def _render_media(episode: dict, directory: str, videos: list[dict]) -> str:
    audio = episode.get("audio") or {}
    base = f"/episode-media/{quote(directory)}"
    loudness = audio.get("loudness")
    if loudness:
        peak = loudness.get("true_peak_dbtp")
        level = f"{loudness.get('integrated_lufs', DASH)} LUFS / {DASH if peak is None else peak} dBTP"
    else:
        level = "no loudness data"
    parts = [audio.get("provider") or "not generated", audio.get("model"), _seconds(audio.get("duration_s")), level]
    meta = " · ".join(str(part) for part in parts if part)
    if audio.get("status") and audio["status"] != "pending":
        player = (
            f'<audio controls preload="metadata" src="{h(base)}/audio/dialogue.mp3" '
            'aria-label="Episode audio, stereo master"></audio>'
        )
    else:
        player = '<p class="muted">Audio has not been generated.</p>'

    video = next((v for v in videos if v["name"] == "preview.mp4"), videos[0] if videos else None)
    if video:
        poster = f"{base}/video/{quote(video['name'].removesuffix('.mp4'))}-poster.jpg"
        screen = (
            f'<video controls preload="metadata" src="{h(video["url"])}" poster="{h(poster)}" '
            'aria-label="Rendered episode preview"></video>'
            f'<p class="meta">{h(video["name"])} · {video["bytes"] / 1e6:.1f} MB</p>'
        )
    else:
        screen = '<p class="muted">No video rendered yet.</p>'
    return (
        '<div class="grid-2">'
        f'<div class="panel-block"><h3>Audio</h3><p class="meta">{h(meta)}</p>{player}</div>'
        f'<div class="panel-block"><h3>Video</h3>{screen}</div></div>'
    )


def _render_script(episode: dict) -> str:
    dialogue = episode.get("dialogue") or {}
    turns = dialogue.get("turns") or []
    rows = []
    for turn in turns:
        notes = ""
        if turn.get("hypothetical"):
            notes += '<p class="small muted">Hypothetical scenario, not observed experience.</p>'
        if turn.get("claim_ids"):
            notes += f'<p class="small muted">Claims: {h(", ".join(turn["claim_ids"]))}</p>'
        rows.append(
            f'<div class="script-turn"><div><div class="who">{h(str(turn.get("speaker", "")).capitalize())}</div>'
            f'<div class="beat">{h(_words(turn.get("beat")))}</div></div>'
            f'<div><p>{h(turn.get("text", ""))}</p>{notes}</div></div>'
        )
    return (
        '<div class="panel-block"><h3>Script</h3>'
        f'<p class="meta">{h(dialogue.get("word_count", 0))} words · {len(turns)} turns · '
        f'target {h(dialogue.get("target_duration_s", DASH))}s</p>{"".join(rows)}</div>'
    )


def _render_episode(detail: dict | None, summary: dict | None, review_block: str) -> str:
    episode = (detail or {}).get("episode")
    if not episode or not summary:
        return _empty("Nothing to review yet.")
    directory = summary["directory"]
    period = episode.get("reporting_period") or {}
    editorial = episode.get("editorial") or {}
    publication = episode.get("publication") or {}
    links = "".join(
        f'<a href="{h(f"/episode-media/{quote(directory)}/{path}")}"{" download" if path.endswith(".json") else ""}>'
        f"{h(label)}</a>"
        for path, label in (
            ("script.md", "Script (Markdown)"),
            ("claims.json", "Claims (JSON)"),
            ("evidence.json", "Evidence (JSON)"),
            ("transcript/index.html", "Transcript"),
            ("captions/episode.vtt", "Captions (VTT)"),
            ("captions/episode.srt", "Captions (SRT)"),
            ("scenes/storyboard.json", "Storyboard"),
        )
    )
    header = (
        '<div class="panel-block">'
        f'<p class="muted small">{h(period.get("start", DASH))} → {h(period.get("end", DASH))} · '
        f'{h(editorial.get("theme", ""))}</p>'
        f'<h3 id="ep-title">{h(editorial.get("focus_title") or publication.get("title") or directory)}</h3>'
        f'<p>{h(publication.get("description", ""))}</p>'
        f'{render_status_line(episode)}<div class="artifact-links">{links}</div></div>'
    )
    return header + _render_media(episode, directory, summary["videos"]) + review_block + _render_script(episode)


# -- review forms ------------------------------------------------------
# One <form id="decisions"> in the page shell owns every control through the
# form="decisions" attribute, so the reviewer name is entered once and the
# buttons still post when JavaScript is off.
def _submit(label: str, *, name: str, value: str, action: str, target: str, css: str = "", aria: str = "") -> str:
    css_attr = f' class="{h(css)}"' if css else ""
    aria_attr = f' aria-label="{h(aria)}"' if aria else ""
    return (
        f'<button type="submit" form="decisions" name="{h(name)}" value="{h(value)}" formaction="{h(action)}"'
        f' hx-post="{h(action)}" hx-target="#{h(target)}" hx-swap="outerHTML" hx-sync="#decisions:drop"'
        f"{css_attr}{aria_attr}>{h(label)}</button>"
    )


def _invalid(error: FieldError | None, field: str, message_id: str) -> str:
    if error is None or error.field != field:
        return ""
    return f' aria-invalid="true" aria-describedby="{h(message_id)}" autofocus'


def _message(error: FieldError, message_id: str) -> str:
    # Focus goes to the field when there is one, otherwise to the message.
    focus = "" if error.field else " autofocus"
    return f'<p class="error-message" id="{h(message_id)}" tabindex="-1"{focus}>{h(error)}</p>'


def render_review(
    episode: dict, *, form: dict | None = None, error: FieldError | None = None, saved: bool = False
) -> str:
    """The human review block. ``form`` repopulates it after an error."""
    form = form or {}
    approvals = (episode.get("review") or {}).get("approvals") or []
    checks = "".join(
        f'<div class="check"><input type="checkbox" form="decisions" id="{field}" name="{field}" value="1"'
        f'{" checked" if error and form.get(field) else ""}{_invalid(error, field, "review-message")}>'
        f'<label for="{field}">{h(label)}</label></div>'
        for _, field, label, _ in DECISIONS.values()
        if field
    )
    buttons = "".join(
        _submit(label, name="status", value=status, action="/dashboard/review", target="review-block", css=css)
        for status, (label, _, _, css) in DECISIONS.items()
    )
    message = ""
    if error:
        message = _message(error, "review-message")
    elif saved and approvals:
        latest = approvals[-1]
        message = (
            '<p class="status" id="review-message" tabindex="-1" autofocus>'
            f'Recorded: {h(_words(latest.get("status")))} — {h(latest.get("reviewer", ""))}.</p>'
        )
    history = ""
    if approvals:
        items = "".join(
            f'<li>{h(_words(a.get("status")))} — {h(a.get("reviewer", ""))} at {h(a.get("at", ""))}'
            f'{h(": " + a["note"]) if a.get("note") else ""}</li>'
            for a in approvals
        )
        history = f'<h4>Recorded decisions</h4><ul class="small">{items}</ul>'
    return (
        '<div class="panel-block" id="review-block"><h3>Human review</h3>'
        '<p class="small muted">Recording an approval here does not publish anything. It records who decided what, '
        "and when. Listening is still required.</p>"
        '<div class="field"><label for="reviewer">Reviewer</label>'
        '<input type="text" form="decisions" id="reviewer" name="reviewer" autocomplete="nickname" '
        f'value="{h(form.get("reviewer") or "local")}" aria-describedby="reviewer-hint">'
        '<p class="hint" id="reviewer-hint">Also recorded for decisions in the claim registry.</p></div>'
        '<div class="field"><label for="review-note">Review note (required when blocking)</label>'
        f'<textarea form="decisions" id="review-note" name="note" rows="3"{_invalid(error, "note", "review-message")}>'
        # The parser drops one newline after <textarea>, so emit one to keep the text intact.
        f'\n{h(form.get("note", "")) if error else ""}</textarea></div>'
        f'<div class="review-grid">{checks}</div>'
        f'<div class="button-row">{buttons}</div>{message}{history}</div>'
    )


def render_claim_review(claim: dict, *, form: dict | None = None, error: FieldError | None = None, focus: bool = False) -> str:
    """Status and, while undecided, the decision controls for one claim."""
    claim_id = str(claim.get("id", ""))
    status = (claim.get("verification") or {}).get("status") or "pending"
    css = {"verified": "status-verified", "failed": "status-failed"}.get(status, "status-review")
    label = f'<span class="{css}">{h(_words(status))}</span>'
    if claim.get("type") == "measured":
        return label
    review = claim.get("review") or {}
    target = f"claim-review-{claim_id}"
    if review.get("status") in {"approved", "rejected"} and not error:
        reviewer = f" ({review['reviewer']})" if review.get("reviewer") else ""
        body = f'<div class="small muted">human review: {h(review["status"])}{h(reviewer)}</div>'
    else:
        field = f"note-{claim_id}"
        message_id = f"claim-message-{claim_id}"
        buttons = "".join(
            _submit(
                text, name="decision", value=f"{decision}:{claim_id}", action="/dashboard/claim",
                target=target, css=button_css, aria=f"{text} claim {claim_id}",
            )
            for text, decision, button_css in (
                ("Approve", "approved", "small"),
                ("Reject", "rejected", "small secondary"),
            )
        )
        body = (
            f'<div class="button-row"><input type="text" form="decisions" name="{h(field)}" placeholder="Review note" '
            f'aria-label="Review note for claim {h(claim_id)}" value="{h((form or {}).get(field, ""))}"'
            f"{_invalid(error, field, message_id)}>{buttons}</div>"
            + (_message(error, message_id) if error else "")
        )
    return f'<div id="{h(target)}" tabindex="-1"{" autofocus" if focus else ""}>{label}{body}</div>'


def _render_claims(detail: dict | None, form: dict | None, error: FieldError | None, error_claim: str | None) -> str:
    registry = (detail or {}).get("claims") or {}
    claims = registry.get("claims") or []
    if not claims:
        return _empty("No claims recorded.")
    rows = []
    for claim in claims:
        value = claim.get("value")
        shown = DASH if value is None else f"{value} {claim.get('unit') or ''}".strip()
        evidence = "".join(
            f'<div class="small"><a href="#ev-{h(quote(str(eid)))}">{h(eid)}</a></div>'
            for eid in claim.get("evidence_ids") or []
        )
        review = render_claim_review(claim, form=form, error=error if claim.get("id") == error_claim else None)
        rows.append(
            f'<tr><td class="num">{h(claim.get("id", ""))}</td><td>{h(claim.get("claim_text", ""))}</td>'
            f'<td class="num">{h(shown)}</td><td>{evidence}</td><td>{review}</td></tr>'
        )
    return (
        _table("Claims, values and evidence", ["ID", "Claim", "Value", "Evidence", "Status"], rows)
        + f'<p class="small muted">{h(registry.get("note", ""))}</p>'
    )


# -- evidence, resources, windows --------------------------------------
def _render_evidence(detail: dict | None) -> str:
    evidence = (detail or {}).get("evidence")
    if not evidence:
        return _empty("No evidence package.")
    coverage = evidence.get("coverage") or {}
    cards = (
        _card(
            "Pages processed",
            coverage.get("urls_processed", DASH),
            f"{coverage.get('urls_succeeded', DASH)} measured · {coverage.get('urls_failed', DASH)} failed",
        )
        + _card(
            "Listed page loads",
            f"{(coverage.get('page_loads_all_listed') or 0) / 1e6:.1f}M",
            "sum of per-URL DAP page loads",
        )
        + _card(
            "Unmeasured share",
            f"{coverage.get('unmeasured_share_of_listed_loads_percent', DASH)}%",
            "of listed page loads were on failed scans",
        )
        + _card(
            "Partial days",
            f"{len(coverage.get('partial_dates') or [])} / {len(coverage.get('dates') or [])}",
            "marked partial by the source",
        )
    )
    failed = [
        f'<tr><td><a href="#ev-{h(quote(str(row.get("evidence_id"))))}">{h(row.get("url", ""))}</a></td>'
        f'<td class="num">{int(row.get("page_load_count") or 0):,}</td>'
        f'<td>{h(row.get("failure_reason") or "unknown")}</td></tr>'
        for row in coverage.get("failed_scans") or []
    ]
    limitations = "".join(f"<li>{h(item)}</li>" for item in evidence.get("limitations") or [])
    index = evidence.get("evidence_index") or []
    records = "".join(
        f'<div class="evidence-record" id="ev-{h(record.get("evidence_id"))}">'
        f'<div class="id">{h(record.get("evidence_id"))}</div>'
        f'<div>{h(record.get("summary") or record.get("kind") or "")}</div>'
        + "".join(f"<div>{_web_link(record[key])}</div>" for key in ("source_url", "url") if record.get(key))
        + "</div>"
        for record in index
    )
    return (
        f'<div class="cards">{cards}</div>'
        + _table("Failed scans: missing data, not failures", ["URL", "Page loads", "Reason"], failed)
        + f'<h3>Limitations</h3><ul class="limitations">{limitations}</ul>'
        f"<details><summary>Evidence records ({len(index)})</summary>{records}</details>"
    )


def _render_resources(resources: dict) -> str:
    totals = resources.get("totals") or {}
    cards = (
        _card("Measured wall time", _seconds(totals.get("wall_clock_s")), f"{resources.get('entries', 0)} logged stages")
        + _card("Audio generated", f"{totals.get('audio_generated_min', 0)} min", "across all logged runs")
        + _card("API cost", f"${totals.get('api_cost_usd') or 0:.2f}", "estimated provider cost")
        + _card("Energy", "not measured", "no invented kWh")
    )
    rows = [
        f'<tr><td>{h(stage)}</td><td class="num">{h(row.get("count", 0))}</td>'
        f'<td class="num">{_seconds(row.get("wall_s"))}</td>'
        f'<td class="num">{_seconds(row["audio_s"]) if row.get("audio_s") else DASH}</td>'
        f'<td class="num">${row.get("cost_usd") or 0:.2f}</td></tr>'
        for stage, row in (resources.get("by_stage") or {}).items()
    ]
    return (
        f'<div class="cards">{cards}</div>'
        + _table("Resources by stage", ["Stage", "Runs", "Wall time", "Audio", "Cost"], rows)
        + f'<p class="small muted">{h(totals.get("energy_note", ""))}</p>'
    )


def render_windows(windows: list[dict] | None) -> str:
    """``None`` means "not loaded yet": listing windows may need the network."""
    if windows is None:
        return (
            '<div id="windows-list" hx-get="/dashboard/windows" hx-trigger="load" hx-swap="outerHTML">'
            '<p><a href="/dashboard?windows=1#windows-heading">Load reporting windows</a></p></div>'
        )
    if not windows:
        body = _empty("No reporting windows cached. Run `dispatch data fetch`.")
    else:
        body = _table(
            "Recent reporting windows",
            ["Date", "Status", "Run ID", "Source"],
            [
                f'<tr><td class="num">{h(row.get("date", ""))}</td>'
                f'<td>{"available" if row.get("available") else "missing"}</td>'
                f'<td class="small">{h(row.get("run_id") or DASH)}</td>'
                f'<td class="small">{h(row.get("source") or row.get("reason") or DASH)}</td></tr>'
                for row in windows
            ],
        )
    return f'<div id="windows-list">{body}</div>'


# -- page --------------------------------------------------------------
def render_page(
    *,
    episodes: list[dict],
    detail: dict | None,
    resources: dict,
    windows: list[dict] | None = None,
    form: dict | None = None,
    error: FieldError | None = None,
    error_claim: str | None = None,
    saved: bool = False,
) -> str:
    summary = episodes[0] if episodes else None
    review_block = ""
    if detail and detail.get("episode"):
        review_block = render_review(
            detail["episode"], form=form, error=None if error_claim else error, saved=saved
        )
    shell = Template((WEB_DIR / "dashboard.html").read_text(encoding="utf-8"))
    return shell.substitute(
        title_prefix="Error: " if error else "",
        episode_id=h(summary["directory"]) if summary else "",
        summary=render_summary(detail),
        episode=_render_episode(detail, summary, review_block),
        claims=_render_claims(detail, form, error, error_claim),
        evidence=_render_evidence(detail),
        resources=_render_resources(resources),
        windows=render_windows(windows),
    )
