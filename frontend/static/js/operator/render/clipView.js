/** Vista Análisis por clip: layout 3 columnas (herramientas · narrativa · video). */

import { formatSeconds } from "../utils/format.js";
import { appState } from "../state.js";
import { setHighlight } from "./evidencePanel.js";

let scrollBound = false;
let lastScrollY = 0;
let scrollTicking = false;

function isClipView() {
  return document.body?.dataset?.hmiView === "clip";
}

export function initClipView() {
  if (scrollBound) return;
  const scrollCol = document.querySelector(".clip-col--narrative");
  const bar = document.getElementById("clip-incident-bar");
  if (!scrollCol || !bar) return;

  scrollCol.addEventListener(
    "scroll",
    () => {
      if (!isClipView()) return;
      if (scrollTicking) return;
      scrollTicking = true;
      requestAnimationFrame(() => {
        const y = scrollCol.scrollTop;
        const delta = y - lastScrollY;
        if (y > 48 && delta > 4) {
          bar.classList.add("clip-incident-bar--collapsed");
        } else if (delta < -6 || y < 24) {
          bar.classList.remove("clip-incident-bar--collapsed");
        }
        lastScrollY = y;
        scrollTicking = false;
      });
    },
    { passive: true },
  );

  scrollBound = true;
}

export function renderClipWorkspace(vm, options = {}) {
  if (!options.force && !isClipView()) return;

  const hero = document.getElementById("clip-hero-category");
  if (hero) {
    if (!vm || vm.statusState === "idle") {
      hero.textContent = "Selecciona o analiza un clip";
      hero.classList.remove("clip-hero__category--alert");
    } else if (vm.statusState === "error") {
      hero.textContent = vm.category || "Error de análisis";
      hero.classList.add("clip-hero__category--alert");
    } else {
      hero.textContent = vm.category || "—";
      hero.classList.toggle(
        "clip-hero__category--alert",
        vm.severity?.level === "high" || vm.severity?.level === "critical",
      );
    }
  }

  renderClipCaseFacts(vm);
  renderClipVideo(vm?.videoUrl);
  renderIntegratedNarrative(vm);
}

function renderClipCaseFacts(vm) {
  const root = document.getElementById("clip-case-facts");
  if (!root) return;
  root.innerHTML = "";

  if (!vm || vm.statusState === "idle") return;

  const items = [
    { label: "Frame disparador", value: vm.triggerLabel || "—", accent: vm.triggerFrameIndex != null },
    { label: "Duración", value: vm.durationSec != null ? formatSeconds(vm.durationSec) : "—" },
    { label: "Tiempo proceso", value: vm.processingTimeSec != null ? formatSeconds(vm.processingTimeSec) : "—" },
  ];

  const dl = document.createElement("dl");
  dl.className = "clip-case-facts__grid";
  items.forEach((item) => {
    const wrap = document.createElement("div");
    wrap.className = "clip-case-facts__item";
    const dt = document.createElement("dt");
    dt.textContent = item.label;
    const dd = document.createElement("dd");
    dd.textContent = item.value;
    if (item.accent) dd.classList.add("clip-case-facts__accent");
    wrap.appendChild(dt);
    wrap.appendChild(dd);
    dl.appendChild(wrap);
  });
  root.appendChild(dl);
}

function renderClipVideo(url) {
  const slot = document.getElementById("clip-video-slot");
  if (!slot) return;
  slot.innerHTML = "";
  if (!url) {
    slot.innerHTML =
      '<div class="empty empty--compact"><p>Clip no disponible.</p></div>';
    return;
  }
  const video = document.createElement("video");
  video.src = url;
  video.controls = true;
  video.preload = "metadata";
  video.playsInline = true;
  video.className = "clip-video__player";
  slot.appendChild(video);
}

function renderIntegratedNarrative(vm) {
  const root = document.getElementById("clip-narrative-integrated");
  if (!root) return;
  root.innerHTML = "";

  if (!vm?.modelOutput) {
    const idle = document.createElement("p");
    idle.className = "clip-story__idle";
    idle.textContent =
      vm?.statusState === "loading"
        ? "Generando interpretación semántica…"
        : vm == null || vm.statusState === "idle"
          ? "Sube un clip o elige un caso del historial para ver la interpretación semántica."
          : "Sin narrativa disponible para este caso.";
    root.appendChild(idle);
    return;
  }

  const mo = vm.modelOutput;
  const phases = [
    { key: "before", label: "Antes", text: mo.before },
    { key: "during", label: "Durante", text: mo.during, accent: true },
    { key: "after", label: "Después", text: mo.after },
  ];
  const items = vm.evidences || [];
  const buckets = splitEvidences(items, phases.length);

  phases.forEach((phase, idx) => {
    const block = document.createElement("section");
    block.className = "clip-phase" + (phase.accent ? " clip-phase--accent" : "");
    block.dataset.phase = phase.key;

    const tag = document.createElement("span");
    tag.className = "clip-phase__tag";
    tag.textContent = phase.label;

    const text = document.createElement("p");
    text.className = "clip-phase__text";
    text.textContent = phase.text || "—";

    block.appendChild(tag);
    block.appendChild(text);

    const evList = buckets[idx] || [];
    if (evList.length) {
      const ul = document.createElement("ul");
      ul.className = "clip-phase__evidence";
      ul.setAttribute("aria-label", "Evidencias · " + phase.label);
      evList.forEach((ev) => ul.appendChild(buildEvidenceChip(ev)));
      block.appendChild(ul);
    }

    root.appendChild(block);
  });
}

function splitEvidences(items, parts) {
  if (!items.length) return [[], [], []];
  const out = Array.from({ length: parts }, () => []);
  const per = Math.ceil(items.length / parts);
  items.forEach((ev, i) => {
    const bucket = Math.min(parts - 1, Math.floor(i / per));
    out[bucket].push(ev);
  });
  return out;
}

function buildEvidenceChip(ev) {
  const li = document.createElement("li");
  li.className = "clip-evidence clip-evidence--" + (ev.importance || "normal");
  li.dataset.evidenceIndex = String(ev.index);
  if (ev.framePos != null) li.dataset.framePos = String(ev.framePos);

  if (appState.highlightEvidence === ev.index) {
    li.classList.add("is-active");
  }

  const idx = document.createElement("span");
  idx.className = "clip-evidence__idx";
  idx.textContent = ev.id.replace("E", "");

  const body = document.createElement("span");
  body.className = "clip-evidence__text";
  body.textContent = ev.text;

  const meta = document.createElement("span");
  meta.className = "clip-evidence__meta";
  const parts = [];
  if (ev.framePos != null) parts.push("F" + ev.framePos);
  if (ev.timestampSec != null) parts.push(formatSeconds(ev.timestampSec));
  meta.textContent = parts.join(" · ");

  li.appendChild(idx);
  li.appendChild(body);
  if (parts.length) li.appendChild(meta);

  li.addEventListener("click", () => {
    setHighlight(ev.framePos, ev.index);
    rootHighlight(ev.index);
  });

  return li;
}

function rootHighlight(evidenceIndex) {
  document.querySelectorAll(".clip-evidence.is-active").forEach((el) => {
    el.classList.remove("is-active");
  });
  document
    .querySelectorAll('.clip-evidence[data-evidence-index="' + evidenceIndex + '"]')
    .forEach((el) => el.classList.add("is-active"));
}

export function refreshClipHighlights() {
  if (!isClipView()) return;
  const idx = appState.highlightEvidence;
  document.querySelectorAll(".clip-evidence").forEach((el) => {
    el.classList.toggle(
      "is-active",
      idx != null && Number(el.dataset.evidenceIndex) === idx,
    );
  });
}

/** Vacía el workspace clip al cambiar de vista (el DOM sigue montado pero oculto). */
export function clearClipWorkspace() {
  renderClipWorkspace(null, { force: true });
}
