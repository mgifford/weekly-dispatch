/* Episode dashboard. Vanilla JS, semantic output, no framework. */

"use strict";

const $ = (selector, root = document) => root.querySelector(selector);
const state = { data: null, busy: false };

function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs || {})) {
    if (value === null || value === undefined || value === false) continue;
    if (key === "class") node.className = value;
    else if (key === "text") node.textContent = value;
    else node.setAttribute(key, value === true ? "" : String(value));
  }
  for (const child of children.flat()) {
    if (child === null || child === undefined) continue;
    node.append(typeof child === "string" ? document.createTextNode(child) : child);
  }
  return node;
}

function setStatus(message, kind = "info") {
  const status = $("#dash-status");
  const error = $("#dash-error");
  if (kind === "error") {
    error.textContent = message;
    error.hidden = false;
    status.textContent = "";
  } else {
    error.hidden = true;
    status.textContent = message;
  }
}

function shortDate(iso) {
  if (!iso) return "—";
  const date = new Date(`${iso}T00:00:00`);
  return date.toLocaleDateString(undefined, { day: "numeric", month: "short" });
}

function formatSeconds(value) {
  const seconds = Number(value || 0);
  const m = Math.floor(seconds / 60);
  const s = Math.round((seconds % 60) * 10) / 10;
  return m > 0 ? `${m}m ${s.toFixed(1)}s` : `${s.toFixed(1)}s`;
}

function badge(text, kind) {
  return el("span", { class: `badge ${kind || ""}`.trim() }, text);
}

function card(kicker, value, sub) {
  return el("div", { class: "card" },
    el("p", { class: "kicker" }, kicker),
    el("p", { class: "value" }, String(value)),
    sub ? el("p", { class: "sub" }, sub) : null,
  );
}

function link(href, label) {
  return el("a", { href, download: href.endsWith(".json") ? "" : null }, label);
}

/* ------------------------------------------------------------------ */
/* Summary                                                            */
/* ------------------------------------------------------------------ */
function renderSummary() {
  const detail = state.data.latest;
  const episode = detail?.episode;
  const evidence = detail?.evidence;
  const container = $("#summary");
  container.replaceChildren();
  if (!episode || !evidence) {
    container.append(el("p", { class: "empty" }, "No episode yet. Draft one with `dispatch episode draft`."));
    return;
  }
  const coverage = evidence.coverage || {};
  const claims = episode.claims || {};
  container.append(
    card("Reporting window", `${shortDate(evidence.period.start)} → ${shortDate(evidence.period.end)}`,
      `${evidence.period.available_days} of ${evidence.period.requested_days} days available`),
    card("Pages measured", `${coverage.urls_succeeded} / ${coverage.urls_processed}`,
      `${coverage.urls_failed} failed · ${coverage.report_status}`),
    card("Claims verified", `${claims.verified} / ${claims.count}`,
      claims.failed ? `${claims.failed} failed` : "No failed claims"),
    card("Review status", (episode.review.status || "draft").replace(/_/g, " "),
      episode.audio?.duration_s ? `${formatSeconds(episode.audio.duration_s)} of audio` : "No audio yet"),
  );
}

/* ------------------------------------------------------------------ */
/* Episode                                                            */
/* ------------------------------------------------------------------ */
function renderEpisode() {
  const container = $("#episode-detail");
  container.replaceChildren();
  const detail = state.data.latest;
  const episode = detail?.episode;
  if (!episode) {
    container.append(el("p", { class: "empty" }, "Nothing to review yet."));
    return;
  }
  const episodeDir = state.data.episodes[0].directory;
  const media = (path) => `/episode-media/${episodeDir}/${path}`;
  const review = episode.review || { status: "draft", approvals: [] };
  const audio = episode.audio || {};
  const video = state.data.episodes[0].videos.find((v) => v.name === "preview.mp4")
    || state.data.episodes[0].videos[0];

  const header = el("div", { class: "panel-block" },
    el("p", { class: "muted small" }, `${episode.reporting_period.start} → ${episode.reporting_period.end} · ${episode.editorial.theme}`),
    el("h3", { id: "ep-title" }, episode.editorial.focus_title || episode.publication.title),
    el("p", {}, episode.publication.description),
    el("div", { class: "status-line" },
      badge((review.status || "draft").replace(/_/g, " "), review.status === "audio_approved" ? "good" : ""),
      badge(`${episode.claims.verified} claims verified`, "good"),
      badge(`${episode.claims.review_required} need review`, episode.claims.review_required ? "" : "good"),
      badge(`confidence: ${episode.editorial.confidence}`, ""),
    ),
    el("div", { class: "artifact-links" },
      link(media("script.md"), "Script (Markdown)"),
      link(media("claims.json"), "Claims (JSON)"),
      link(media("evidence.json"), "Evidence (JSON)"),
      link(media("transcript/index.html"), "Transcript"),
      link(media("captions/episode.vtt"), "Captions (VTT)"),
      link(media("captions/episode.srt"), "Captions (SRT)"),
      link(media("scenes/storyboard.json"), "Storyboard"),
    ),
  );

  const audioBlock = el("div", { class: "panel-block" },
    el("h3", {}, "Audio"),
    el("p", { class: "meta" },
      `${audio.provider || "not generated"} · ${audio.model || ""} · ${formatSeconds(audio.duration_s)} · `,
      audio.loudness ? `${audio.loudness.integrated_lufs} LUFS / ${audio.loudness.true_peak_dbtp ?? "—"} dBTP` : "no loudness data",
    ),
  );
  if (audio.status && audio.status !== "pending") {
    audioBlock.append(el("audio", {
      controls: true,
      preload: "metadata",
      src: media("audio/dialogue.mp3"),
      "aria-label": "Episode audio, stereo master",
    }));
  } else {
    audioBlock.append(el("p", { class: "muted" }, "Audio has not been generated."));
  }

  const videoBlock = el("div", { class: "panel-block" }, el("h3", {}, "Video"));
  if (video) {
    videoBlock.append(
      el("video", {
        controls: true,
        preload: "metadata",
        src: video.url,
        poster: `/episode-media/${episodeDir}/video/${video.name.replace(/\.mp4$/, "-poster.jpg")}`,
        "aria-label": "Rendered episode preview",
      }),
      el("p", { class: "meta" }, `${video.name} · ${(video.bytes / 1e6).toFixed(1)} MB`),
    );
  } else {
    videoBlock.append(el("p", { class: "muted" }, "No video rendered yet."));
  }

  const reviewBlock = buildReview(episodeDir, episode, review);

  container.append(header, el("div", { class: "grid-2" }, audioBlock, videoBlock), reviewBlock, buildScript(episode));
}

function buildReview(episodeDir, episode, review) {
  const block = el("div", { class: "panel-block" }, el("h3", {}, "Human review"));
  block.append(el("p", { class: "small muted" },
    "Recording an approval here does not publish anything. It records who decided what, and when. Listening is still required."));

  const reviewer = el("input", { type: "text", id: "reviewer", value: "local", autocomplete: "nickname" });
  const note = el("textarea", { id: "review-note", rows: "3" });
  const confirmAudio = el("input", { type: "checkbox", id: "confirm-audio" });
  const confirmVisuals = el("input", { type: "checkbox", id: "confirm-visuals" });
  const confirmPublication = el("input", { type: "checkbox", id: "confirm-publication" });
  const status = el("p", { class: "status", role: "status", "aria-live": "polite" });

  const approveAudio = el("button", { type: "button" }, "Approve audio");
  approveAudio.addEventListener("click", () => submitReview(episodeDir, "audio_approved", {
    reviewer, note, status, ready: confirmAudio, readyLabel: "I listened to the complete audio",
  }, { confirm_audio: confirmAudio.checked }, approveAudio));
  const approveVisuals = el("button", { type: "button" }, "Approve visuals");
  approveVisuals.addEventListener("click", () => submitReview(episodeDir, "visual_ready", {
    reviewer, note, status, ready: confirmVisuals, readyLabel: "I watched the complete video",
  }, { confirm_visuals: confirmVisuals.checked }, approveVisuals));
  const publication = el("button", { type: "button", class: "secondary" }, "Mark publication-ready");
  publication.addEventListener("click", () => submitReview(episodeDir, "published", {
    reviewer, note, status, ready: confirmPublication, readyLabel: "I checked the evidence, captions and disclosure",
  }, { confirm_publication: confirmPublication.checked }, publication));
  const blockButton = el("button", { type: "button", class: "secondary" }, "Block production");
  blockButton.addEventListener("click", () => submitReview(episodeDir, "blocked", {
    reviewer, note, status, ready: { checked: true }, readyLabel: "",
  }, {}, blockButton));

  block.append(
    el("div", { class: "field" }, el("label", { for: "reviewer" }, "Reviewer"), reviewer),
    el("div", { class: "field" }, el("label", { for: "review-note" }, "Review note (required when blocking)"), note),
    el("div", { class: "review-grid" },
      el("div", { class: "check" }, confirmAudio, el("label", { for: "confirm-audio" }, "I listened to the complete audio")),
      el("div", { class: "check" }, confirmVisuals, el("label", { for: "confirm-visuals" }, "I watched the complete video")),
      el("div", { class: "check" }, confirmPublication, el("label", { for: "confirm-publication" }, "I checked claims, captions, disclosure and licences")),
    ),
    el("div", { class: "button-row" }, approveAudio, approveVisuals, publication, blockButton),
    status,
  );

  if ((review.approvals || []).length) {
    const list = el("ul", { class: "small" });
    for (const approval of review.approvals) {
      list.append(el("li", {}, `${approval.status.replace(/_/g, " ")} — ${approval.reviewer} at ${approval.at}${approval.note ? `: ${approval.note}` : ""}`));
    }
    block.append(el("h4", {}, "Recorded decisions"), list);
  }
  return block;
}

async function submitReview(episodeDir, statusValue, controls, extra, button) {
  if (controls.note.value.trim() === "" && statusValue === "blocked") {
    controls.status.textContent = "Add a note explaining why production is blocked.";
    controls.status.setAttribute("role", "alert");
    return;
  }
  if (controls.ready && !controls.ready.checked) {
    controls.status.textContent = `Confirm “${controls.readyLabel}” before recording this decision.`;
    controls.status.setAttribute("role", "alert");
    return;
  }
  button.disabled = true;
  controls.status.removeAttribute("role");
  controls.status.textContent = "Recording decision…";
  try {
    const response = await fetch("/api/episode/review", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        episode_id: episodeDir,
        status: statusValue,
        reviewer: controls.reviewer.value || "local",
        note: controls.note.value,
        ...extra,
      }),
    });
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.error || "Could not record decision");
    setStatus(`Review updated: ${statusValue.replace(/_/g, " ")}.`);
    await load();
  } catch (error) {
    controls.status.textContent = String(error.message || error);
    controls.status.setAttribute("role", "alert");
    button.disabled = false;
  }
}

function buildScript(episode) {
  const block = el("div", { class: "panel-block" }, el("h3", {}, "Script"));
  block.append(el("p", { class: "meta" },
    `${episode.dialogue.word_count} words · ${episode.dialogue.turns.length} turns · target ${episode.dialogue.target_duration_s}s`));
  for (const turn of episode.dialogue.turns) {
    block.append(el("div", { class: "script-turn" },
      el("div", {},
        el("div", { class: "who" }, turn.speaker.replace(/^./, (c) => c.toUpperCase())),
        el("div", { class: "beat" }, turn.beat.replace("_", " ")),
      ),
      el("div", {},
        el("p", {}, turn.text),
        turn.hypothetical ? el("p", { class: "small muted" }, "Hypothetical scenario, not observed experience.") : null,
        turn.claim_ids?.length ? el("p", { class: "small muted" }, `Claims: ${turn.claim_ids.join(", ")}`) : null,
      ),
    ));
  }
  return block;
}

/* ------------------------------------------------------------------ */
/* Claims                                                             */
/* ------------------------------------------------------------------ */
function renderClaims() {
  const container = $("#claims-list");
  container.replaceChildren();
  const claimsFile = state.data.latest?.claims;
  if (!claimsFile || !(claimsFile.claims || []).length) {
    container.append(el("p", { class: "empty" }, "No claims recorded."));
    return;
  }
  const table = el("table", { class: "data" },
    el("caption", {}, "Claims, values and evidence"),
    el("thead", {}, el("tr", {},
      el("th", { scope: "col" }, "ID"),
      el("th", { scope: "col" }, "Claim"),
      el("th", { scope: "col" }, "Value"),
      el("th", { scope: "col" }, "Evidence"),
      el("th", { scope: "col" }, "Status"),
    )),
  );
  const body = el("tbody");
  const episodeDir = state.data.episodes[0]?.directory;
  for (const claim of claimsFile.claims) {
    const status = claim.verification?.status || "pending";
    const statusClass = status === "verified" ? "status-verified" : status === "failed" ? "status-failed" : "status-review";
    const review = claim.review || {};
    const reviewCell = el("td", {});
    if (claim.type === "measured") {
      reviewCell.append(span(status.replace(/_/g, " "), statusClass));
    } else {
      reviewCell.append(span(status.replace(/_/g, " "), statusClass));
      if (review.status === "approved" || review.status === "rejected") {
        reviewCell.append(el("div", { class: "small muted" }, `human review: ${review.status}${review.reviewer ? ` (${review.reviewer})` : ""}`));
      } else {
        const note = el("input", { type: "text", placeholder: "Review note", "aria-label": `Review note for claim ${claim.id}` });
        const approve = el("button", { type: "button", class: "small" }, "Approve");
        const reject = el("button", { type: "button", class: "small secondary" }, "Reject");
        approve.addEventListener("click", () => reviewClaim(episodeDir, claim.id, "approved", note.value));
        reject.addEventListener("click", () => {
          if (!note.value.trim()) { note.focus(); note.setAttribute("aria-invalid", "true"); return; }
          reviewClaim(episodeDir, claim.id, "rejected", note.value);
        });
        reviewCell.append(el("div", { class: "button-row", style: "margin-top:0.35rem" }, note, approve, reject));
      }
    }
    body.append(el("tr", {},
      el("td", { class: "num" }, claim.id),
      el("td", {}, claim.claim_text),
      el("td", { class: "num" }, claim.value !== null && claim.value !== undefined ? `${claim.value}${claim.unit ? ` ${claim.unit}` : ""}` : "—"),
      el("td", {}, ...(claim.evidence_ids || []).map((id) => el("div", { class: "small" }, el("a", { href: `#ev-${id}` }, id)))),
      reviewCell,
    ));
  }
  table.append(body);
  container.append(el("div", { class: "table-wrap" }, table));
  container.append(el("p", { class: "small muted" }, claimsFile.note || ""));
}

/* ------------------------------------------------------------------ */
/* Evidence                                                           */
/* ------------------------------------------------------------------ */
function span(text, className) {
  return el("span", { class: className }, text);
}

async function reviewClaim(episodeDir, claimId, decision, note) {
  try {
    const response = await fetch("/api/episode/claim", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        episode_id: episodeDir, claim_id: claimId, decision,
        note, reviewer: $("#reviewer")?.value || "local",
      }),
    });
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.error || "Could not review claim");
    setStatus(`Claim ${claimId}: ${decision}.`);
    await load();
  } catch (error) {
    setStatus(String(error.message || error), "error");
  }
}

function renderEvidence() {
  const container = $("#evidence-detail");
  container.replaceChildren();
  const evidence = state.data.latest?.evidence;
  if (!evidence) {
    container.append(el("p", { class: "empty" }, "No evidence package."));
    return;
  }
  const coverage = evidence.coverage;
  const cards = el("div", { class: "cards" },
    card("Pages processed", coverage.urls_processed, `${coverage.urls_succeeded} measured · ${coverage.urls_failed} failed`),
    card("Listed page loads", (coverage.page_loads_all_listed / 1e6).toFixed(1) + "M", "sum of per-URL DAP page loads"),
    card("Unmeasured share", `${coverage.unmeasured_share_of_listed_loads_percent}%`, "of listed page loads were on failed scans"),
    card("Partial days", `${coverage.partial_dates.length} / ${coverage.dates.length}`, "marked partial by the source"),
  );
  container.append(cards);

  const failedTable = el("table", { class: "data" },
    el("caption", {}, "Failed scans: missing data, not failures"),
    el("thead", {}, el("tr", {},
      el("th", { scope: "col" }, "URL"),
      el("th", { scope: "col" }, "Page loads"),
      el("th", { scope: "col" }, "Reason"),
    )),
  );
  const failedBody = el("tbody");
  for (const row of coverage.failed_scans) {
    failedBody.append(el("tr", {},
      el("td", {}, el("a", { href: `#ev-${row.evidence_id}` }, row.url)),
      el("td", { class: "num" }, Number(row.page_load_count || 0).toLocaleString()),
      el("td", {}, row.failure_reason || "unknown"),
    ));
  }
  failedTable.append(failedBody);
  container.append(el("div", { class: "table-wrap" }, failedTable));

  const limitations = el("ul", { class: "limitations" });
  for (const limitation of evidence.limitations || []) limitations.append(el("li", {}, limitation));
  container.append(el("h3", {}, "Limitations"), limitations);

  const details = el("details", {}, el("summary", {}, `Evidence records (${(evidence.evidence_index || []).length})`));
  for (const record of (evidence.evidence_index || []).slice(0, 40)) {
    details.append(el("div", { class: "evidence-record", id: `ev-${record.evidence_id}` },
      el("div", { class: "id" }, record.evidence_id),
      el("div", {}, record.summary || record.kind),
      record.source_url ? el("div", {}, el("a", { href: record.source_url }, record.source_url)) : null,
      record.url ? el("div", {}, el("a", { href: record.url }, record.url)) : null,
    ));
  }
  container.append(details);
}

/* ------------------------------------------------------------------ */
/* Resources and windows                                              */
/* ------------------------------------------------------------------ */
function renderResources() {
  const container = $("#resources-detail");
  container.replaceChildren();
  const resources = state.data.resources;
  const totals = resources.totals || {};
  container.append(el("div", { class: "cards" },
    card("Measured wall time", formatSeconds(totals.wall_clock_s), `${resources.entries} logged stages`),
    card("Audio generated", `${totals.audio_generated_min} min`, "across all logged runs"),
    card("API cost", `$${(totals.api_cost_usd || 0).toFixed(2)}`, "estimated provider cost"),
    card("Energy", "not measured", "no invented kWh"),
  ));
  const table = el("table", { class: "data" },
    el("caption", {}, "Resources by stage"),
    el("thead", {}, el("tr", {},
      el("th", { scope: "col" }, "Stage"),
      el("th", { scope: "col" }, "Runs"),
      el("th", { scope: "col" }, "Wall time"),
      el("th", { scope: "col" }, "Audio"),
      el("th", { scope: "col" }, "Cost"),
    )),
  );
  const body = el("tbody");
  for (const [stage, row] of Object.entries(resources.by_stage || {})) {
    body.append(el("tr", {},
      el("td", {}, stage),
      el("td", { class: "num" }, row.count),
      el("td", { class: "num" }, formatSeconds(row.wall_s)),
      el("td", { class: "num" }, row.audio_s ? formatSeconds(row.audio_s) : "—"),
      el("td", { class: "num" }, `$${(row.cost_usd || 0).toFixed(2)}`),
    ));
  }
  table.append(body);
  container.append(el("div", { class: "table-wrap" }, table));
  container.append(el("p", { class: "small muted" }, totals.energy_note || ""));
}

function renderWindows() {
  const container = $("#windows-list");
  container.replaceChildren();
  const windows = state.data.windows || [];
  if (!windows.length) {
    container.append(el("p", { class: "empty" }, "No reporting windows cached. Run `dispatch data fetch`."));
    return;
  }
  const table = el("table", { class: "data" },
    el("caption", {}, "Recent reporting windows"),
    el("thead", {}, el("tr", {},
      el("th", { scope: "col" }, "Date"),
      el("th", { scope: "col" }, "Status"),
      el("th", { scope: "col" }, "Run ID"),
      el("th", { scope: "col" }, "Source"),
    )),
  );
  const body = el("tbody");
  for (const row of windows) {
    body.append(el("tr", {},
      el("td", { class: "num" }, row.date),
      el("td", {}, row.available ? "available" : "missing"),
      el("td", { class: "small" }, row.run_id || "—"),
      el("td", { class: "small" }, row.source || row.reason || "—"),
    ));
  }
  table.append(body);
  container.append(el("div", { class: "table-wrap" }, table));
}

/* ------------------------------------------------------------------ */
async function load() {
  const response = await fetch("/api/dashboard");
  if (!response.ok) throw new Error(`Dashboard request failed: ${response.status}`);
  state.data = await response.json();
  renderSummary();
  renderEpisode();
  renderClaims();
  renderEvidence();
  renderResources();
  renderWindows();
  setStatus(`Loaded ${state.data.episodes.length} episode(s). Human approval is still required.`);
}

document.addEventListener("DOMContentLoaded", () => {
  load().catch((error) => setStatus(String(error.message || error), "error"));
});
