/* Deterministic stage renderer. renderAt(ms) is a pure function of the episode
   data: no CSS animations, no randomness at render time. */

"use strict";

const DATA = window.EPISODE;
const STAGE = document.getElementById("stage");
const WORLD = document.querySelector(".world");
const PANEL = document.getElementById("panel");
const TITLE = document.getElementById("title-overlay");
const BUG = document.getElementById("scene-bug");
const LABEL = document.getElementById("scene-label");
const CAPTION_BAND = document.getElementById("caption-band");
const CAPTION_SPEAKER = document.querySelector("#caption-band .speaker");
const CAPTION_TEXT = document.querySelector("#caption-band .text");

const hosts = {
  maya: {
    root: document.querySelector(".host[data-host='maya']"),
    profile: DATA.episode.hosts.find((h) => h.id === "maya") || {},
    visemes: DATA.animation.visemes.maya || [],
    blinks: (DATA.animation.hosts.maya || {}).blinks || [],
  },
  devon: {
    root: document.querySelector(".host[data-host='devon']"),
    profile: DATA.episode.hosts.find((h) => h.id === "devon") || {},
    visemes: DATA.animation.visemes.devon || [],
    blinks: (DATA.animation.hosts.devon || {}).blinks || [],
  },
};

const MOUTH = {
  REST: "M194 226 Q210 231 226 226 Q210 229 194 226 Z",
  AA: "M186 220 Q210 208 234 220 Q210 256 186 220 Z",
  EE: "M186 222 Q210 214 234 222 Q210 242 186 222 Z",
  OH: "M194 218 Q210 210 226 218 Q210 250 194 218 Z",
  MM: "M192 226 Q210 229 228 226 Q210 228 192 226 Z",
  FV: "M192 222 Q210 217 228 222 Q210 236 192 222 Z",
};

for (const [key, host] of Object.entries(hosts)) {
  host.root.querySelectorAll(".head, .torso, .eyes, .brow-left, .brow-right, .arm-left, .arm-right, .forearm-left, .forearm-right, .pupil-left, .pupil-right, .mouth-shape").forEach((node) => {
    node.setAttribute("data-layer", node.classList[0]);
  });
  host.head = host.root.querySelector(".head");
  host.torso = host.root.querySelector(".torso");
  host.eyes = host.root.querySelector(".eyes");
  host.browLeft = host.root.querySelector(".brow-left");
  host.browRight = host.root.querySelector(".brow-right");
  host.armLeft = host.root.querySelector(".arm-left");
  host.armRight = host.root.querySelector(".arm-right");
  host.forearmLeft = host.root.querySelector(".forearm-left");
  host.forearmRight = host.root.querySelector(".forearm-right");
  host.pupilLeft = host.root.querySelector(".pupil-left");
  host.pupilRight = host.root.querySelector(".pupil-right");
  host.mouth = host.root.querySelector(".mouth-shape");
}

const scenes = DATA.storyboard.scenes;
const cues = DATA.cues.cues || [];
const turns = DATA.timings.turns || [];
let currentSceneId = null;
let currentCueKey = null;
let currentShot = null;

function clamp(value, min, max) { return Math.max(min, Math.min(max, value)); }

function sceneAt(seconds) {
  for (const scene of scenes) {
    if (seconds >= scene.start_s && seconds < scene.end_s) return scene;
  }
  return scenes[scenes.length - 1];
}

function cueAt(seconds) {
  for (const cue of cues) {
    if (seconds >= cue.start_s && seconds < cue.end_s) return cue;
  }
  return null;
}

function turnAt(seconds) {
  for (const turn of turns) {
    if (seconds >= turn.start_s && seconds < turn.end_s) return turn;
  }
  return null;
}

function cueForTurn(turnId) {
  return (DATA.animation.cues || []).find((cue) => cue.turn_id === turnId) || null;
}

function visemeAt(host, seconds) {
  const list = host.visemes;
  let low = 0;
  let high = list.length - 1;
  while (low <= high) {
    const middle = (low + high) >> 1;
    const item = list[middle];
    if (seconds < item.start_s) high = middle - 1;
    else if (seconds >= item.end_s) low = middle + 1;
    else return item.shape;
  }
  return "REST";
}

function blinkAt(host, seconds) {
  for (const blink of host.blinks) {
    if (seconds >= blink && seconds <= blink + 0.13) return 0.08;
  }
  return 1;
}

function setText(node, value) { node.textContent = value; }

function renderPanel(scene) {
  const graphic = scene.graphic || { kind: "none" };
  if (!graphic.kind || graphic.kind === "none" || graphic.kind === "title") {
    PANEL.hidden = true;
    return;
  }
  PANEL.hidden = false;
  PANEL.replaceChildren();
  const kicker = document.createElement("p");
  kicker.className = "kicker";
  setText(kicker, scene.type === "links" ? "Bright spot" : scene.type === "coverage" ? "Scan coverage" : scene.type === "closing" ? "Evidence" : "This week");
  PANEL.append(kicker);

  const heading = document.createElement("h2");
  if (graphic.kind === "coverage_grid") {
    setText(heading, "Some pages could not be measured");
  } else if (graphic.kind === "ratio") {
    setText(heading, "The basics are achievable");
  } else if (graphic.kind === "stat") {
    setText(heading, "Unverified, not failing");
  } else if (graphic.kind === "citation") {
    setText(heading, "Evidence and limits");
  } else {
    setText(heading, "This week");
  }
  PANEL.append(heading);
  PANEL.append(Object.assign(document.createElement("div"), { className: "rule" }));

  if (graphic.kind === "coverage_grid") {
    const big = document.createElement("p");
    big.className = "big-stat";
    big.append(document.createTextNode(String(graphic.failed)));
    const unit = document.createElement("span");
    unit.className = "unit";
    setText(unit, ` of ${graphic.total} pages`);
    big.append(unit);
    PANEL.append(big);
    const caption = document.createElement("p");
    caption.className = "stat-caption";
    setText(caption, `${graphic.share_percent}% of listed page loads were on those pages. A failed scan is missing data, not proof of failure.`);
    PANEL.append(caption);
    const grid = document.createElement("div");
    grid.className = "tile-grid";
    grid.setAttribute("aria-hidden", "true");
    for (let index = 0; index < graphic.total; index += 1) {
      const tile = document.createElement("span");
      tile.className = index < graphic.failed ? "tile failed" : "tile";
      grid.append(tile);
    }
    PANEL.append(grid);
    const legend = document.createElement("p");
    legend.className = "legend";
    const a = document.createElement("span");
    a.innerHTML = '<span class="swatch" style="background:#1f8a7a"></span>';
    a.append(document.createTextNode("Measured"));
    const b = document.createElement("span");
    b.innerHTML = '<span class="swatch" style="background:#e2542f"></span>';
    b.append(document.createTextNode("Failed scan"));
    legend.append(a, b);
    PANEL.append(legend);
  } else if (graphic.kind === "ratio") {
    const big = document.createElement("p");
    big.className = "big-stat";
    big.append(document.createTextNode(`${graphic.percent}`));
    const unit = document.createElement("span");
    unit.className = "unit";
    setText(unit, "%");
    big.append(unit);
    PANEL.append(big);
    const track = document.createElement("div");
    track.className = "bar-track";
    const fill = document.createElement("div");
    fill.className = "bar-fill";
    fill.style.width = `${graphic.percent}%`;
    track.append(fill);
    PANEL.append(track);
    const caption = document.createElement("p");
    caption.className = "stat-caption";
    setText(caption, `${graphic.value} of ${graphic.total} domains had every required link checked. Presence is not proof that the linked page is accessible.`);
    PANEL.append(caption);
  } else if (graphic.kind === "stat") {
    const big = document.createElement("p");
    big.className = "big-stat";
    setText(big, graphic.value || "");
    PANEL.append(big);
    const caption = document.createElement("p");
    caption.className = "stat-caption";
    setText(caption, graphic.caption || "");
    PANEL.append(caption);
  } else if (graphic.kind === "coverage_strip") {
    const caption = document.createElement("p");
    caption.className = "stat-caption";
    setText(caption, graphic.label || "Scan coverage for this week.");
    PANEL.append(caption);
  } else if (graphic.kind === "citation") {
    const url = document.createElement("p");
    url.className = "citation-url";
    setText(url, graphic.url || "");
    PANEL.append(url);
    const note = document.createElement("p");
    note.className = "stat-caption";
    setText(note, graphic.note || "");
    PANEL.append(note);
    const meta = document.createElement("p");
    meta.className = "meta";
    setText(meta, "Full evidence, including every failed scan, is linked in the transcript.");
    PANEL.append(meta);
  }
}

function cameraFor(scene) {
  if (DATA.meta && DATA.meta.reducedMotion) {
    return "translate(0vw, 0) scale(1)";
  }
  switch (scene.type) {
    case "maya_close": return "translate(9vw, 1.5vh) scale(1.2)";
    case "devon_close": return "translate(-8vw, 1.5vh) scale(1.2)";
    case "coverage":
    case "links": return "translate(1.5vw, 1vh) scale(0.95)";
    case "closing": return "translate(0vw, 0.5vh) scale(0.98)";
    default: return "translate(0vw, 0) scale(1)";
  }
}

function applyHost(host, hostId, seconds, activeTurn) {
  const speaking = Boolean(activeTurn && activeTurn.speaker === hostId);
  const cue = activeTurn ? cueForTurn(activeTurn.id) : null;
  const reduced = Boolean(DATA.meta && DATA.meta.reducedMotion);

  const shape = speaking ? visemeAt(host, seconds) : "REST";
  host.mouth.setAttribute("d", MOUTH[shape] || MOUTH.REST);
  if (shape === "REST" || shape === "MM") {
    host.mouth.setAttribute("fill", "none");
    host.mouth.setAttribute("stroke", "#5b2a1c");
    host.mouth.setAttribute("stroke-width", "3.4");
    host.mouth.setAttribute("stroke-linecap", "round");
  } else {
    host.mouth.setAttribute("fill", "#3a1410");
    host.mouth.setAttribute("stroke", "none");
  }

  const blink = blinkAt(host, seconds);
  if (host.eyes) host.eyes.style.transform = `scaleY(${blink})`;

  let headRotate = 0;
  let headY = 0;
  if (!reduced) {
    if (speaking) {
      headRotate = Math.sin(seconds * 3.4) * 1.1;
      headY = Math.sin(seconds * 2.1) * 1.2;
    } else {
      headRotate = Math.sin(seconds * 0.7 + (hostId === "maya" ? 0 : 1.7)) * 0.9;
      headY = Math.sin(seconds * 0.9) * 0.8;
    }
    if (cue && cue.head_motion === "nod" && speaking) {
      headRotate += Math.sin((seconds - activeTurn.start_s) * 5.2) * 1.6;
      headY += Math.sin((seconds - activeTurn.start_s) * 7.4) * 1.5;
    }
  }
  if (host.head) host.head.style.transform = `rotate(${headRotate.toFixed(2)}deg) translateY(${headY.toFixed(2)}px)`;

  const browY = cue && cue.brow === "raised" && speaking ? -2.5 : 0;
  if (host.browLeft && host.browRight) {
    host.browLeft.style.transform = `translateY(${browY}px)`;
    host.browRight.style.transform = `translateY(${browY}px)`;
  }

  let gazeX = 0;
  let gazeY = 0;
  if (cue && cue.gaze === "panel" && speaking) gazeX = 2;
  else if (hostId === "maya") gazeX = 1.5;
  else gazeX = -1.5;
  if (host.pupilLeft && host.pupilRight) {
    host.pupilLeft.style.transform = `translate(${gazeX}px, ${gazeY}px)`;
    host.pupilRight.style.transform = `translate(${gazeX}px, ${gazeY}px)`;
  }

  let armL = 0;
  let armR = 0;
  let foreL = 0;
  let foreR = 0;
  if (!reduced && speaking && cue) {
    const phase = clamp((seconds - activeTurn.start_s) / Math.max(0.4, activeTurn.end_s - activeTurn.start_s), 0, 1);
    const amplitude = Math.sin(Math.PI * phase);
    const gesture = cue.gesture;
    if (gesture === "open_palm") { armL = -7 * amplitude; foreL = -11 * amplitude; armR = 3 * amplitude; }
    else if (gesture === "count") { armR = -8 * amplitude; foreR = -16 * amplitude; armL = -2 * amplitude; }
    else if (gesture === "point_panel") { armR = -15 * amplitude; foreR = -20 * amplitude; }
    else if (gesture === "shrug") { armL = -6 * amplitude; armR = 6 * amplitude; foreL = 4 * amplitude; foreR = -4 * amplitude; }
    else if (gesture === "small_nod") { armR = -3 * amplitude; }
  }
  if (host.armLeft) host.armLeft.style.transform = `rotate(${armL.toFixed(2)}deg)`;
  if (host.armRight) host.armRight.style.transform = `rotate(${armR.toFixed(2)}deg)`;
  if (host.forearmLeft) host.forearmLeft.style.transform = `rotate(${foreL.toFixed(2)}deg)`;
  if (host.forearmRight) host.forearmRight.style.transform = `rotate(${foreR.toFixed(2)}deg)`;

  if (host.torso) {
    const breath = reduced ? 1 : 1 + Math.sin(seconds * 1.6 + (hostId === "maya" ? 0 : 2.1)) * 0.004;
    host.torso.style.transform = `scaleY(${breath.toFixed(4)})`;
  }
}

function renderAt(ms) {
  const seconds = ms / 1000;
  const scene = sceneAt(seconds);
  const activeTurn = turnAt(seconds);

  if (scene.id !== currentSceneId) {
    currentSceneId = scene.id;
    renderPanel(scene);
    setText(BUG, scene.type === "title" ? "" : scene.title || "");
    setText(LABEL, "");
    TITLE.classList.toggle("visible", scene.type === "title");
  }
  if (scene.type !== currentShot) {
    currentShot = scene.type;
    WORLD.style.transform = cameraFor(scene);
  }

  if (scene.type === "title") {
    TITLE.classList.add("visible");
    WORLD.classList.add("title-hidden");
  } else {
    TITLE.classList.remove("visible");
    WORLD.classList.remove("title-hidden");
  }

  applyHost(hosts.maya, "maya", seconds, activeTurn);
  applyHost(hosts.devon, "devon", seconds, activeTurn);

  const focus = scene.speaker_focus;
  hosts.maya.root.style.display = focus === "devon" ? "none" : "";
  hosts.devon.root.style.display = focus === "maya" ? "none" : "";

  const cue = cueAt(seconds);
  const cueKey = cue ? `${cue.index}:${cue.speaker}` : "none";
  if (cueKey !== currentCueKey) {
    currentCueKey = cueKey;
    if (cue) {
      CAPTION_BAND.hidden = false;
      setText(CAPTION_SPEAKER, cue.speaker);
      setText(CAPTION_TEXT, cue.text);
    } else {
      CAPTION_BAND.hidden = true;
    }
  }
}

renderAt(0);
window.__ready = true;
window.renderAt = renderAt;
