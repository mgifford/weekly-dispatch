/* The Weekly Dispatch — audition lab.
   Vanilla JS on purpose: no React, no build step, no framework runtime.
   All user/provider-supplied text is inserted with textContent. */

"use strict";

const state = {
  data: null,
  busy: false,
};

const $ = (selector, root = document) => root.querySelector(selector);
const $$ = (selector, root = document) => Array.from(root.querySelectorAll(selector));

function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs || {})) {
    if (value === null || value === undefined || value === false) continue;
    if (key === "class") node.className = value;
    else if (key === "text") node.textContent = value;
    else if (key === "dataset") Object.assign(node.dataset, value);
    else node.setAttribute(key, value === true ? "" : String(value));
  }
  for (const child of children.flat()) {
    if (child === null || child === undefined) continue;
    node.append(typeof child === "string" ? document.createTextNode(child) : child);
  }
  return node;
}

function setStatus(message, kind = "info") {
  const status = $("#status");
  const error = $("#error");
  if (kind === "error") {
    error.textContent = message;
    error.hidden = false;
    status.textContent = "";
  } else {
    error.hidden = true;
    status.textContent = message;
  }
}

function announce(message) {
  const region = $("#card-status");
  if (region) region.textContent = message;
}

function formatSeconds(value) {
  const seconds = Number(value || 0);
  const m = Math.floor(seconds / 60);
  const s = Math.round((seconds % 60) * 10) / 10;
  return m > 0 ? `${m}m ${s.toFixed(1)}s` : `${s.toFixed(1)}s`;
}

function providerById(id) {
  return (state.data?.providers || []).find((p) => p.id === id) || null;
}

function scriptById(id) {
  return (state.data?.scripts || []).find((s) => s.id === id) || null;
}

function hostById(id) {
  return (state.data?.hosts || []).find((h) => h.id === id) || null;
}

/* ------------------------------------------------------------------ */
/* Form                                                                */
/* ------------------------------------------------------------------ */
function fillScripts() {
  const select = $("#script");
  select.replaceChildren();
  for (const script of state.data.scripts) {
    const option = el("option", { value: script.id }, script.title);
    if (script.demo) option.textContent = `${script.title} (demonstration)`;
    select.append(option);
  }
  const url = new URL(window.location.href);
  const wanted = url.searchParams.get("script") || "short";
  if (state.data.scripts.some((s) => s.id === wanted)) select.value = wanted;
  updateScriptHelp();
}

function updateScriptHelp() {
  const script = scriptById($("#script").value);
  const help = $("#script-help");
  if (!script) {
    help.textContent = "";
    return;
  }
  const demo = script.demo ? " Demonstration material — not evidence for a reporting window." : "";
  help.textContent =
    `${script.description} ${script.turn_count} exchanges, target ${script.target_duration_s || "?"}s.${demo}`;
}

function fillProviders() {
  const select = $("#provider");
  select.replaceChildren();
  const providers = state.data.providers.filter((p) => p.implemented);
  for (const provider of providers) {
    const option = el(
      "option",
      { value: provider.id, disabled: provider.available ? null : true },
      provider.available ? provider.name : `${provider.name} — unavailable`,
    );
    select.append(option);
  }
  const available = providers.find((p) => p.available);
  if (available) select.value = available.id;
  updateVoices();
}

function updateVoices() {
  const provider = providerById($("#provider").value);
  const note = $("#generate-note");
  const help = $("#provider-help");
  if (!provider) {
    note.textContent = "";
    help.textContent = "";
    return;
  }
  const voices = (provider.voices || []).filter((v) => (v.locale || "").toLowerCase().startsWith("en"));
  const all = voices.length ? voices : provider.voices || [];
  for (const speaker of ["maya", "devon"]) {
    const select = $(`#voice-${speaker}`);
    select.replaceChildren();
    if (!all.length) {
      select.append(el("option", { value: "" }, "No catalog available"));
      select.disabled = true;
      continue;
    }
    select.disabled = false;
    for (const voice of all) {
      const label = `${voice.name || voice.id} — ${voice.locale}${voice.grade ? ` · grade ${voice.grade}` : ""}`;
      select.append(el("option", { value: voice.id }, label));
    }
    const host = hostById(speaker);
    const preferred =
      host?.voice_mappings?.[provider.id]?.voice ||
      host?.kokoro_alternates?.find((id) => all.some((v) => v.id === id));
    if (preferred && all.some((v) => v.id === preferred)) {
      select.value = preferred;
    } else if (speaker === "devon") {
      select.selectedIndex = Math.min(1, all.length - 1);
    }
  }
  help.textContent = provider.status || "";
  if (provider.cost_usd_per_1k_chars) {
    note.textContent = `Estimated cost: $${provider.cost_usd_per_1k_chars}/1k characters. You will be asked before exceeding the guard.`;
  } else if (provider.kind === "local") {
    note.textContent = "Runs locally on this machine. No audio leaves the device.";
  } else {
    note.textContent = provider.notes || "";
  }
}

async function generateAudition(event) {
  event.preventDefault();
  if (state.busy) return;
  const provider = $("#provider").value;
  const script = $("#script").value;
  const voices = {
    maya: $("#voice-maya").value,
    devon: $("#voice-devon").value,
  };
  if (!voices.maya || !voices.devon) {
    setStatus("Choose a voice for both hosts first.", "error");
    return;
  }
  state.busy = true;
  const button = $("#generate-button");
  button.disabled = true;
  button.textContent = "Generating…";
  setStatus("Generating audio. A local Kokoro run takes a few seconds; the first run loads the model.");
  try {
    const response = await fetch("/api/audition", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        script,
        provider,
        voices,
        speed: Number($("#speed").value),
        blind: $("#blind").checked,
      }),
    });
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.error || `HTTP ${response.status}`);
    const audition = payload.audition;
    const label = payload.label ? ` (blind label ${payload.label})` : "";
    setStatus(`Generated ${formatSeconds(audition.duration_s)} of audio${label}. Listen before rating.`);
    await loadState({ focusId: audition.id });
  } catch (error) {
    setStatus(String(error.message || error), "error");
  } finally {
    state.busy = false;
    button.disabled = false;
    button.textContent = "Generate audition";
  }
}

/* ------------------------------------------------------------------ */
/* Audition cards                                                      */
/* ------------------------------------------------------------------ */
function badge(text, kind) {
  return el("span", { class: `badge ${kind || ""}`.trim() }, text);
}

function buildCard(audition) {
  const card = el("article", { class: "audition", "aria-labelledby": `h-${audition.id}` });
  const script = scriptById(audition.script.id);
  const hidden = audition.blind && !audition.revealed;

  const title = hidden && audition.label
    ? `Blind read ${audition.label}`
    : `${script?.title || audition.script.title} — ${audition.provider_name || audition.provider}`;

  const header = el("header", {},
    el("h3", { id: `h-${audition.id}`, tabindex: "-1" }, title),
    el("div", { class: "button-row" },
      audition.blind ? badge(hidden ? "Blind" : "Revealed", "blind") : null,
      audition.script.demo ? badge("Demonstration script", "demo") : null,
      hidden ? null : (audition.publishable ? null : badge("Not publishable", "fail")),
      hidden ? null : (audition.timing_source === "provider" ? badge("Provider timings", "good") : badge("Estimated word timings", "")),
    ),
  );
  card.append(header);

  const meta = el("p", { class: "meta" },
    el("span", {}, `Duration ${formatSeconds(audition.duration_s)}`),
    el("span", {}, `${audition.word_count || "?"} words`),
    hidden ? null : el("span", {}, `${audition.provider_name || audition.provider}`),
    hidden ? null : el("span", {}, `Voices ${Object.entries(audition.voices || {}).map(([k, v]) => `${k}: ${v}`).join(", ")}`),
    hidden ? null : el("span", {}, `Generation ${formatSeconds(audition.generation_s)}`),
    hidden || !audition.cache ? null : el("span", {}, `Cache ${audition.cache.hits} hit / ${audition.cache.misses} miss`),
  );
  card.append(meta);

  if (hidden) {
    const banner = el("div", { class: "blind-banner" },
      el("p", {}, "Engine and voice names are hidden. Rate what you hear first; reveal afterwards."),
    );
    const revealButton = el("button", { type: "button", class: "secondary small" }, "Reveal this read");
    revealButton.addEventListener("click", async () => {
      revealButton.disabled = true;
      try {
        const response = await fetch("/api/reveal", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ audition_id: audition.id }),
        });
        const payload = await response.json();
        if (!response.ok) throw new Error(payload.error || "Could not reveal");
        setStatus(`Revealed: ${payload.provider_name || payload.provider}.`);
        await loadState();
      } catch (error) {
        revealButton.disabled = false;
        setStatus(String(error.message || error), "error");
      }
    });
    banner.append(revealButton);
    card.append(banner);
  }

  if (audition.script.demo) {
    card.append(el("p", { class: "small" },
      "This is demonstration material. Numbers in it are illustrative unless a real reporting window is linked."));
  }

  const audio = el("audio", {
    controls: true,
    preload: "metadata",
    src: audition.audio.wav,
    "aria-label": `Complete audition: ${title}`,
  });
  card.append(audio);

  const downloads = el("p", { class: "button-row small" },
    el("a", { class: "button secondary small", href: audition.audio.wav, download: "" }, "Download WAV"),
    el("a", { class: "button secondary small", href: audition.audio.mp3, download: "" }, "Download MP3"),
    el("a", { class: "button secondary small", href: audition.audio.captions, download: "" }, "Captions (VTT)"),
    el("a", { class: "button secondary small", href: audition.audio.timings, download: "" }, "Timings (JSON)"),
  );
  card.append(downloads);

  // Exchanges: seek inside the single player so the audio context is shared.
  const exchanges = Object.entries(audition.audio.turns || {});
  if (exchanges.length) {
    const list = el("ol", { class: "exchange-list" });
    for (const [turnId, turn] of exchanges) {
      const play = el("button", { type: "button", class: "secondary small" }, "Play");
      play.setAttribute("aria-label", `Play exchange: ${turn.text.slice(0, 90)}`);
      play.addEventListener("click", () => {
        audio.currentTime = Math.max(0, Number(turn.start_s));
        audio.play();
        const stopAt = Number(turn.end_s);
        const onTime = () => {
          if (audio.currentTime >= stopAt) {
            audio.pause();
            audio.removeEventListener("timeupdate", onTime);
          }
        };
        audio.addEventListener("timeupdate", onTime);
      });
      list.append(el("li", {},
        el("span", { class: "speaker" }, (turn.speaker || "").replace(/^./, (c) => c.toUpperCase())),
        el("p", { class: "line" }, turn.text),
        play,
      ));
    }
    card.append(el("details", {},
      el("summary", {}, `Exchanges (${exchanges.length})`),
      list,
    ));
  }

  // Automated measurements, kept visually separate from human ratings.
  const resources = audition.resources || {};
  const loudness = audition.loudness || {};
  card.append(el("details", {},
    el("summary", {}, "Automated measurements (not a quality score)"),
    el("table", {},
      el("caption", { class: "visually-hidden" }, "Automated generation measurements"),
      el("tbody", {},
        el("tr", {}, el("th", { scope: "row" }, "Synthesis wall time"), el("td", {}, formatSeconds(audition.generation_s))),
        el("tr", {}, el("th", { scope: "row" }, "Real-time factor"), el("td", {}, resources.rtf ? `${resources.rtf}×` : "—")),
        el("tr", {}, el("th", { scope: "row" }, "Peak memory"), el("td", {}, resources.peak_memory_mb ? `${resources.peak_memory_mb} MB` : "not measured")),
        el("tr", {}, el("th", { scope: "row" }, "Integrated loudness"), el("td", {}, loudness.integrated_lufs != null ? `${loudness.integrated_lufs} LUFS` : "—")),
        el("tr", {}, el("th", { scope: "row" }, "True peak"), el("td", {}, loudness.true_peak_dbtp != null ? `${loudness.true_peak_dbtp} dBTP` : "—")),
        el("tr", {}, el("th", { scope: "row" }, "Word timing"), el("td", {}, audition.timing_source === "provider" ? "provider" : "estimated")),
        el("tr", {}, el("th", { scope: "row" }, "Cost"), el("td", {}, audition.cost_usd ? `$${audition.cost_usd}` : "$0")),
      ),
    ),
  ));

  if (!hidden && audition.warnings?.length) {
    card.append(el("p", { class: "small muted" }, `Warnings: ${audition.warnings.join(" ")}`));
  }

  card.append(buildRating(audition));
  card.append(buildApproval(audition));
  if ((audition.ratings || []).length) {
    card.append(el("p", { class: "small muted" },
      `Human ratings so far: ${audition.ratings.map((r) => `${r.mean}/5`).join(", ")}`));
  }
  return card;
}

function buildRating(audition) {
  const form = el("form", { class: "rating-form" });
  const details = el("details", {},
    el("summary", {}, "Rate this audition (human listening)"),
    form,
  );
  form.append(el("p", { class: "small muted" },
    "Rate 1–5 on each dimension. For listening fatigue, 5 means most comfortable. Ratings are subjective and stored separately from measurements."));

  const groups = el("div", {});
  for (const dimension of state.data.rating_dimensions) {
    const fieldset = el("fieldset", { class: "rating-group" });
    fieldset.append(el("legend", {}, dimension.label));
    fieldset.append(el("p", { class: "scale" }, dimension.scale));
    const options = el("div", { class: "rating-options", role: "radiogroup", "aria-label": dimension.label });
    for (let value = 1; value <= 5; value += 1) {
      const id = `${audition.id}-${dimension.key}-${value}`;
      const input = el("input", {
        type: "radio",
        name: `rating-${audition.id}-${dimension.key}`,
        id,
        value: String(value),
        required: value === 1,
      });
      const label = el("label", { for: id },
        el("span", { class: "visually-hidden" }, `${dimension.label}: ${value} of 5`),
        el("span", { "aria-hidden": "true" }, String(value)),
      );
      options.append(label, input);
    }
    fieldset.append(options);
    groups.append(fieldset);
  }
  form.append(groups);

  const reviewer = el("div", { class: "field" },
    el("label", { for: `reviewer-${audition.id}` }, "Reviewer name"),
    el("input", { type: "text", id: `reviewer-${audition.id}`, name: "reviewer", value: "local", autocomplete: "nickname" }),
  );
  const notes = el("div", { class: "field" },
    el("label", { for: `notes-${audition.id}` }, "Notes (optional)"),
    el("textarea", { id: `notes-${audition.id}`, name: "notes", rows: "3" }),
  );
  const status = el("p", { class: "status", role: "status", "aria-live": "polite" });
  const submit = el("button", { type: "submit" }, "Save rating");
  form.append(reviewer, notes, el("div", { class: "button-row" }, submit), status);

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const scores = {};
    for (const dimension of state.data.rating_dimensions) {
      const checked = form.querySelector(`input[name="rating-${audition.id}-${dimension.key}"]:checked`);
      if (!checked) {
        status.textContent = `Rate ${dimension.label} before saving.`;
        status.setAttribute("role", "alert");
        return;
      }
      scores[dimension.key] = Number(checked.value);
    }
    submit.disabled = true;
    status.removeAttribute("role");
    status.textContent = "Saving…";
    try {
      const response = await fetch("/api/rating", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          audition_id: audition.id,
          scores,
          reviewer: form.reviewer.value || "local",
          notes: form.notes.value,
        }),
      });
      const payload = await response.json();
      if (!response.ok) throw new Error(payload.error || "Could not save rating");
      status.textContent = `Saved. Mean ${payload.rating.mean}/5.`;
      if (audition.blind && !audition.revealed) {
        status.textContent += " You can reveal the engine now.";
      }
      await loadState();
    } catch (error) {
      status.textContent = String(error.message || error);
      status.setAttribute("role", "alert");
      submit.disabled = false;
    }
  });
  return details;
}

function buildApproval(audition) {
  const details = el("details", {},
    el("summary", {}, "Approve"),
  );
  const status = el("p", { class: "status", role: "status", "aria-live": "polite" });
  const pairing = el("button", { type: "button", class: "secondary" }, "Approve voice pairing");
  pairing.addEventListener("click", () => postApproval(audition, "voice_pairing", {}, pairing, status));

  const listened = el("input", { type: "checkbox", id: `listened-${audition.id}` });
  const pronunciation = el("input", { type: "checkbox", id: `pron-${audition.id}` });
  const captions = el("input", { type: "checkbox", id: `caps-${audition.id}` });
  const recording = el("button", { type: "button" }, "Approve complete recording");
  recording.disabled = !audition.publishable;
  recording.addEventListener("click", () => {
    const checks = {
      listened: listened.checked,
      pronunciation: pronunciation.checked,
      captions: captions.checked,
    };
    postApproval(audition, "recording", checks, recording, status);
  });

  details.append(
    el("p", { class: "small muted" },
      "A voice pairing approval records the choice. A recording approval requires explicit confirmation of listening, pronunciation and captions."),
    el("div", { class: "button-row" }, pairing),
    el("div", { class: "check" }, listened, el("label", { for: `listened-${audition.id}` }, "I listened to the complete recording")),
    el("div", { class: "check" }, pronunciation, el("label", { for: `pron-${audition.id}` }, "I checked pronunciation of names, acronyms and numbers")),
    el("div", { class: "check" }, captions, el("label", { for: `caps-${audition.id}` }, "I reviewed the captions and transcript")),
    el("div", { class: "button-row" }, recording),
    status,
  );
  if (!audition.publishable) {
    details.append(el("p", { class: "small" },
      "This read is flagged not publishable (mock/experimental provider or incomplete consent)."));
  }
  return details;
}

async function postApproval(audition, kind, checks, button, status) {
  button.disabled = true;
  status.textContent = "Saving approval…";
  try {
    const response = await fetch("/api/approve", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ audition_id: audition.id, kind, checks, reviewer: "local" }),
    });
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.error || "Could not approve");
    status.textContent = "Approval recorded.";
    await loadState();
  } catch (error) {
    status.textContent = String(error.message || error);
    button.disabled = false;
  }
}

/* ------------------------------------------------------------------ */
/* State                                                               */
/* ------------------------------------------------------------------ */
function render() {
  const list = $("#auditions");
  list.replaceChildren();
  const auditions = state.data.auditions || [];
  $("#empty-state").hidden = auditions.length > 0;
  for (const audition of auditions) {
    list.append(buildCard(audition));
  }
  const ratingCount = (state.data.ratings || []).length;
  $("#auditions-heading").textContent = `Auditions (${auditions.length})`;
  if (ratingCount) {
    $("#auditions-heading").textContent += ` · ${ratingCount} rating${ratingCount === 1 ? "" : "s"}`;
  }
}

async function loadState({ focusId = null } = {}) {
  const response = await fetch("/api/state");
  if (!response.ok) throw new Error(`State request failed: ${response.status}`);
  const previousScript = $("#script").value;
  state.data = await response.json();
  fillScripts();
  if (previousScript) $("#script").value = previousScript;
  fillProviders();
  render();
  if (focusId) {
    const heading = document.getElementById(`h-${focusId}`);
    if (heading) {
      heading.scrollIntoView({ block: "start" });
      heading.focus();
    }
  }
}

function init() {
  $("#speed").addEventListener("input", () => {
    $("#speed-out").textContent = `${Number($("#speed").value).toFixed(2)}×`;
  });
  $("#script").addEventListener("change", updateScriptHelp);
  $("#provider").addEventListener("change", updateVoices);
  $("#audition-form").addEventListener("submit", generateAudition);
  loadState().catch((error) => setStatus(`Could not load state: ${error.message}`, "error"));
}

document.addEventListener("DOMContentLoaded", init);
