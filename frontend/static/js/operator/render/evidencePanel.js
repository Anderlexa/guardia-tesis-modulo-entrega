/** Zona de evidencia visual: video, collage, timeline sincronizada. */

import { formatSeconds } from "../utils/format.js";
import { appState } from "../state.js";

let onHighlightChange = null;

export function setHighlightCallback(fn) {
  onHighlightChange = fn;
}

export function renderEvidencePanel(vm) {
  renderVideo(vm?.videoUrl);
  renderCollage(vm?.collageUrl, vm?.motionTimelineUrl);
  renderFlowInspector(vm?.motionTimelineUrl);
  renderSyncTimeline(vm);
  renderFrameList(vm);
}

function renderVideo(url) {
  const slot = document.getElementById("video-slot");
  if (!slot) return;
  slot.innerHTML = "";
  if (!url) {
    slot.innerHTML = '<div class="empty empty--compact"><p>Clip no disponible.</p></div>';
    return;
  }
  const video = document.createElement("video");
  video.src = url;
  video.controls = true;
  video.preload = "metadata";
  video.playsInline = true;
  slot.appendChild(video);
}

function renderCollage(url, flowUrl) {
  const slot = document.getElementById("collage-slot");
  if (!slot) return;
  slot.innerHTML = "";
  if (!url) {
    slot.innerHTML = '<div class="empty"><p>Sin collage disponible.</p></div>';
    return;
  }
  const wrap = document.createElement("div");
  wrap.className = "collage-frame";
  const img = document.createElement("img");
  img.src = url;
  img.alt = "Collage numerado de frames significativos.";
  img.loading = "lazy";
  wrap.appendChild(img);

  if (flowUrl) {
    const toggle = document.createElement("button");
    toggle.type = "button";
    toggle.className = "collage-tech-toggle";
    toggle.title = "Flujo óptico / AUFM";
    toggle.textContent = "OF";
    toggle.addEventListener("click", (e) => {
      e.stopPropagation();
      toggleFlowInspector();
    });
    wrap.appendChild(toggle);
  }
  slot.appendChild(wrap);
}

function renderFlowInspector(flowUrl) {
  const inspector = document.getElementById("flow-inspector");
  const slot = document.getElementById("flow-inspector-slot");
  if (!slot) return;
  slot.innerHTML = "";
  if (!flowUrl) {
    if (inspector) inspector.hidden = true;
    return;
  }
  const img = document.createElement("img");
  img.src = flowUrl;
  img.alt = "Gráfica AUFM: score, umbral, picos y delta.";
  img.loading = "lazy";
  slot.appendChild(img);
  if (inspector) inspector.hidden = true;
}

export function toggleFlowInspector(forceState) {
  const inspector = document.getElementById("flow-inspector");
  if (!inspector?.querySelector("img")) return;
  const show = typeof forceState === "boolean" ? forceState : inspector.hidden;
  inspector.hidden = !show;
}

function renderSyncTimeline(vm) {
  const container = document.getElementById("sync-timeline");
  if (!container) return;
  container.innerHTML = "";

  if (!vm?.frames?.length) {
    container.innerHTML = '<div class="empty empty--compact"><p>Sin frames seleccionados.</p></div>';
    return;
  }

  const maxT = vm.durationSec || Math.max(...vm.frames.map((f) => f.timestampSec)) || 1;
  const track = document.createElement("div");
  track.className = "sync-timeline__track";

  const fill = document.createElement("div");
  fill.className = "sync-timeline__fill";
  track.appendChild(fill);

  vm.frames.forEach((frame) => {
    const marker = document.createElement("button");
    marker.type = "button";
    marker.className = "sync-timeline__marker";
    marker.style.left = Math.min(96, (frame.timestampSec / maxT) * 100) + "%";
    marker.dataset.framePos = String(frame.position);
    marker.title = formatSeconds(frame.timestampSec);

    if (frame.position === vm.triggerFrameIndex) marker.classList.add("is-trigger");
    if (appState.highlightFrame === frame.position) marker.classList.add("is-active");

    const num = document.createElement("span");
    num.className = "sync-timeline__num";
    num.textContent = String(frame.position);
    marker.appendChild(num);

    const time = document.createElement("span");
    time.className = "sync-timeline__time";
    time.textContent = formatSeconds(frame.timestampSec);
    marker.appendChild(time);

    marker.addEventListener("click", () => setHighlight(frame.position, null));
    track.appendChild(marker);
  });

  container.appendChild(track);

  const legend = document.createElement("div");
  legend.className = "sync-timeline__legend";
  legend.innerHTML = "<span>0 s</span><span>Duración " + formatSeconds(maxT) + "</span>";
  container.appendChild(legend);
}

function renderFrameList(vm) {
  const list = document.getElementById("frames-timeline-list");
  if (!list) return;
  list.innerHTML = "";

  if (!vm?.frames?.length) return;

  vm.frames.forEach((frame) => {
    const li = document.createElement("li");
    li.className = "frame-times__item";
    li.dataset.framePos = String(frame.position);
    if (frame.position === vm.triggerFrameIndex) li.classList.add("is-trigger");
    if (appState.highlightFrame === frame.position) li.classList.add("is-active");

    li.innerHTML =
      '<span class="frame-times__label">Frame ' + frame.position + "</span>" +
      '<strong class="frame-times__time">' + formatSeconds(frame.timestampSec) + "</strong>" +
      (frame.motionScore != null
        ? '<span class="frame-times__meta">score ' + Number(frame.motionScore).toFixed(3) + "</span>"
        : "");

    li.addEventListener("click", () => setHighlight(frame.position, null));
    list.appendChild(li);
  });
}

function seekVideoToFrame(vm, framePos) {
  const video = document.querySelector("#video-slot video");
  if (!video || framePos == null || !vm?.frames?.length) return;
  const frame = vm.frames.find((f) => f.position === Number(framePos));
  if (!frame || !Number.isFinite(frame.timestampSec)) return;
  try {
    video.currentTime = Math.max(0, frame.timestampSec);
    video.pause();
  } catch (_) { /* noop */ }
}

export function setHighlight(framePos, evidenceIndex) {
  appState.highlightFrame = framePos ?? appState.highlightFrame;
  appState.highlightEvidence = evidenceIndex ?? appState.highlightEvidence;
  if (framePos != null && appState.currentVm) {
    seekVideoToFrame(appState.currentVm, framePos);
  }
  if (typeof onHighlightChange === "function") onHighlightChange();
}

export function refreshHighlights(vm) {
  document.querySelectorAll(".frame-times__item, .sync-timeline__marker, .evidence__item").forEach((el) => {
    el.classList.remove("is-active");
  });

  if (appState.highlightFrame != null) {
    document.querySelectorAll('[data-frame-pos="' + appState.highlightFrame + '"]').forEach((el) => {
      el.classList.add("is-active");
    });
  }
  if (appState.highlightEvidence != null) {
    const ev = document.querySelector('[data-evidence-index="' + appState.highlightEvidence + '"]');
    if (ev) ev.classList.add("is-active");
  }

  renderSyncTimeline(vm);
  renderFrameList(vm);
}

export function initFlowClose() {
  document.getElementById("flow-close")?.addEventListener("click", () => toggleFlowInspector(false));
}
