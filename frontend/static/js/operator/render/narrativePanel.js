/** Panel narrativo: antes/durante/después + evidencias enlazadas. */

import { formatSeconds } from "../utils/format.js";
import { setHighlight } from "./evidencePanel.js";

export function renderNarrativePanel(vm) {
  renderNarrative(vm);
  renderEvidences(vm);
}

function renderNarrative(vm) {
  const before = document.getElementById("narrative-before");
  const during = document.getElementById("narrative-during");
  const after = document.getElementById("narrative-after");

  if (!vm?.modelOutput) {
    if (before) before.textContent = "—";
    if (during) during.textContent = "—";
    if (after) after.textContent = "—";
    return;
  }

  if (before) before.textContent = vm.modelOutput.before || vm.modelOutput.antes || "—";
  if (during) during.textContent = vm.modelOutput.during || vm.modelOutput.durante || "—";
  if (after) after.textContent = vm.modelOutput.after || vm.modelOutput.despues || "—";
}

function renderEvidences(vm) {
  const list = document.getElementById("evidence-list");
  const count = document.getElementById("evidence-count");
  if (!list) return;
  list.innerHTML = "";

  const items = vm?.evidences || [];
  if (count) count.textContent = items.length + (items.length === 1 ? " elemento" : " elementos");

  if (!items.length) {
    list.innerHTML = '<li class="evidence__item"><span class="evidence__text">Sin evidencias.</span></li>';
    return;
  }

  items.forEach((ev) => {
    const li = document.createElement("li");
    li.className = "evidence__item evidence__item--" + ev.importance;
    li.dataset.evidenceIndex = String(ev.index);
    if (ev.framePos != null) li.dataset.framePos = String(ev.framePos);

    const badge = document.createElement("span");
    badge.className = "evidence__index";
    badge.textContent = ev.id.replace("E", "");

    const body = document.createElement("div");
    body.className = "evidence__body";

    const text = document.createElement("p");
    text.className = "evidence__text";
    text.textContent = ev.text;

    const meta = document.createElement("div");
    meta.className = "evidence__meta";
    const parts = [];
    if (ev.framePos != null) parts.push("Frame " + ev.framePos);
    if (ev.timestampSec != null) parts.push(formatSeconds(ev.timestampSec));
    parts.push(importanceLabel(ev.importance));
    meta.textContent = parts.join(" · ");

    body.appendChild(text);
    body.appendChild(meta);
    li.appendChild(badge);
    li.appendChild(body);

    li.addEventListener("click", () => {
      setHighlight(ev.framePos, ev.index);
    });

    list.appendChild(li);
  });
}

function importanceLabel(level) {
  const map = { high: "Alta importancia", medium: "Media", normal: "Normal" };
  return map[level] || "Normal";
}
