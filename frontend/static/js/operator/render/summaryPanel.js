/** Panel resumen operativo (pestaña Resumen). */

import { formatSeconds } from "../utils/format.js";
import { setHighlight } from "./evidencePanel.js";

export function renderSummaryPanel(vm) {
  const lead = document.getElementById("resumen-evento");
  const recBlock = document.getElementById("resumen-recomendacion");
  const recText = document.getElementById("resumen-accion");
  const timelineMini = document.getElementById("resumen-timeline-mini");
  const topEvidences = document.getElementById("resumen-evidencias-top");
  const kpiTimes = document.getElementById("resumen-kpi-times");

  renderClassification(vm);

  if (!vm || !vm.modelOutput) {
    if (lead) lead.textContent = vm?.eventSummary || "—";
    if (recBlock) recBlock.hidden = true;
    if (timelineMini) timelineMini.innerHTML = '<div class="empty empty--compact"><p>Sin datos.</p></div>';
    if (topEvidences) topEvidences.innerHTML = "";
    if (kpiTimes) kpiTimes.innerHTML = "";
    return;
  }

  if (lead) lead.textContent = vm.eventSummary;
  if (recBlock && recText) {
    recBlock.hidden = false;
    recText.textContent = vm.recommendedAction;
  }

  renderMiniTimeline(timelineMini, vm);
  renderTopEvidences(topEvidences, vm);
  renderKpiTimes(kpiTimes, vm);
}

function renderClassification(vm) {
  const card = document.getElementById("resumen-clasificacion-card");
  const probable = document.getElementById("cls-probable");
  const normalized = document.getElementById("cls-normalizada");
  const conf = document.getElementById("cls-confianza");
  const correction = document.getElementById("cls-correccion");

  if (!card) return;
  if (!vm?.modelOutput) {
    if (probable) probable.textContent = "—";
    if (normalized) normalized.textContent = "—";
    if (conf) conf.textContent = "—";
    if (correction) correction.textContent = "—";
    return;
  }

  if (probable) {
    probable.textContent = vm.categoryProbable || vm.modelOutput.categoria_probable || "—";
  }
  if (normalized) {
    normalized.textContent = vm.categoryNormalized || "—";
  }
  const confRow = conf?.closest("div");
  if (confRow) confRow.hidden = true;
  if (correction) {
    if (vm.normalizationCorrected) {
      correction.textContent = "Postprocesada · " + (vm.normalizationReason || "normalizada");
      correction.className = "cls-correccion cls-correccion--yes";
    } else {
      correction.textContent = "Sin corrección (observada = final)";
      correction.className = "cls-correccion cls-correccion--no";
    }
  }
}

function renderMiniTimeline(container, vm) {
  if (!container) return;
  container.innerHTML = "";
  if (!vm.frames?.length) {
    container.innerHTML = '<div class="empty empty--compact"><p>Sin frames.</p></div>';
    return;
  }

  const maxT = vm.durationSec || Math.max(...vm.frames.map((f) => f.timestampSec)) || 1;
  const bar = document.createElement("div");
  bar.className = "timeline-mini__bar";

  vm.frames.forEach((frame) => {
    const dot = document.createElement("button");
    dot.type = "button";
    dot.className = "timeline-mini__dot";
    if (frame.position === vm.triggerFrameIndex) dot.classList.add("is-trigger");
    dot.style.left = Math.min(98, (frame.timestampSec / maxT) * 100) + "%";
    dot.title = "Frame " + frame.position + " · " + formatSeconds(frame.timestampSec);
    dot.textContent = String(frame.position);
    dot.dataset.framePos = String(frame.position);
    dot.addEventListener("click", () => setHighlight(frame.position, null));
    bar.appendChild(dot);
  });

  const labels = document.createElement("div");
  labels.className = "timeline-mini__labels";
  labels.innerHTML = "<span>0 s</span><span>" + formatSeconds(maxT) + "</span>";

  container.appendChild(bar);
  container.appendChild(labels);
}

function renderTopEvidences(container, vm) {
  if (!container) return;
  container.innerHTML = "";
  const items = (vm.evidences || []).slice(0, 3);
  if (!items.length) {
    container.innerHTML = '<li class="evidence__item"><span class="evidence__text">Sin evidencias.</span></li>';
    return;
  }
  items.forEach((ev) => {
    const li = document.createElement("li");
    li.className = "evidence__item";
    const badge = document.createElement("span");
    badge.className = "evidence__index";
    badge.textContent = ev.id.replace("E", "");
    const body = document.createElement("span");
    body.className = "evidence__text";
    body.textContent = ev.text;
    li.appendChild(badge);
    li.appendChild(body);
    container.appendChild(li);
  });
}

function renderKpiTimes(container, vm) {
  if (!container) return;
  container.innerHTML = "";
  const t = vm.processingTimingsSec || {};
  const rows = [
    ["visual_pipeline_total_sec", "Pipeline visual"],
    ["ai_analysis_total_sec", "Análisis IA"],
    ["collage_build_sec", "Collage"],
  ];
  rows.forEach(([key, label]) => {
    if (t[key] == null && key !== "visual_pipeline_total_sec") return;
    const val = t[key] ?? vm.processingTimeSec;
    if (val == null) return;
    const item = document.createElement("div");
    item.className = "kpi-pill";
    item.innerHTML = "<span>" + label + "</span><strong>" + formatSeconds(val) + "</strong>";
    container.appendChild(item);
  });
}
