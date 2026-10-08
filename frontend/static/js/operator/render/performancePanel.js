/** Panel Performance IA: barras, desglose, analítica histórica. */

import { formatSeconds } from "../utils/format.js";
import { PROVIDER_META } from "../utils/badges.js";

const STAGE_ROWS = [
  ["clip_receive_sec", "Recepción del clip", "ingest"],
  ["frame_loading_sec", "Extracción de frames", "vision"],
  ["optical_flow_compute_sec", "Flujo óptico (cómputo AUFM)", "vision"],
  ["motion_timeline_artifacts_sec", "Gráfica timeline AUFM (CSV/PNG)", "vision"],
  ["optical_flow_selection_sec", "Flujo óptico total (cómputo + gráfica)", "vision"],
  ["collage_build_sec", "Construcción del collage", "vision"],
  ["visual_pipeline_total_sec", "Pipeline visual total", "vision"],
  ["ai_model_request_response_sec", "Respuesta del modelo IA", "ai"],
  ["ai_parse_json_sec", "Parseo JSON", "ai"],
  ["ai_normalize_json_sec", "Postproceso JSON", "ai"],
  ["ai_analysis_total_sec", "Análisis IA total", "ai"],
];

const GROUP_LABELS = {
  ingest: "Ingesta",
  vision: "Visión",
  ai: "Inferencia IA",
};

export function renderPerformancePanel(vm, historyRuns = []) {
  renderTimingBars(vm);
  renderTimingList(vm);
  renderAnalytics(historyRuns);
}

function renderTimingBars(vm) {
  const container = document.getElementById("perf-bars");
  const totalLabel = document.getElementById("perf-total-label");
  const bottleneckEl = document.getElementById("perf-bottleneck");
  if (!container) return;
  container.innerHTML = "";

  const timings = vm?.processingTimingsSec || {};
  const total = vm?.processingTimeSec ?? (() => {
    const v = Number(timings.visual_pipeline_total_sec);
    const a = Number(timings.ai_analysis_total_sec);
    if (Number.isFinite(v) && Number.isFinite(a)) return v + a;
    if (Number.isFinite(v)) return v;
    if (Number.isFinite(a)) return a;
    return null;
  })();

  if (totalLabel) {
    totalLabel.textContent = total != null ? "Total " + formatSeconds(total) : "—";
  }

  const groups = aggregateGroups(timings);
  const groupTotal = Object.values(groups).reduce((a, b) => a + b, 0) || total || 1;

  Object.entries(groups).forEach(([key, value]) => {
    if (value <= 0) return;
    const pct = (value / groupTotal) * 100;
    const row = document.createElement("div");
    row.className = "perf-bar perf-bar--" + key;
    row.innerHTML =
      '<div class="perf-bar__head"><span>' + (GROUP_LABELS[key] || key) + "</span>" +
      "<strong>" + formatSeconds(value) + "</strong></div>" +
      '<div class="perf-bar__track"><div class="perf-bar__fill" style="width:' +
      Math.max(4, pct).toFixed(1) + '%"></div></div>';
    container.appendChild(row);
  });

  if (!container.children.length) {
    container.innerHTML = '<p class="control__hint">Sin mediciones de tiempo para esta corrida.</p>';
  }

  if (bottleneckEl) {
    const bn = detectBottleneck(timings);
    if (bn) {
      bottleneckEl.hidden = false;
      bottleneckEl.className = "perf-bottleneck perf-bottleneck--" + bn.type;
      bottleneckEl.textContent = "Cuello de botella probable: " + bn.label + " (" + formatSeconds(bn.value) + ").";
    } else {
      bottleneckEl.hidden = true;
    }
  }
}

function aggregateGroups(timings) {
  const groups = { ingest: 0, vision: 0, ai: 0 };
  STAGE_ROWS.forEach(([key, , group]) => {
    const val = Number(timings[key]);
    if (!Number.isFinite(val)) return;
    if (key.endsWith("_total_sec")) return;
    groups[group] = (groups[group] || 0) + val;
  });
  if (timings.visual_pipeline_total_sec != null) {
    groups.vision = Number(timings.visual_pipeline_total_sec);
  }
  if (timings.ai_analysis_total_sec != null) {
    groups.ai = Number(timings.ai_analysis_total_sec);
  }
  return groups;
}

function detectBottleneck(timings) {
  const candidates = [
    { type: "vision", label: "pipeline visual (OpenCV / selección)", value: Number(timings.visual_pipeline_total_sec) },
    { type: "ai", label: "inferencia del modelo IA", value: Number(timings.ai_model_request_response_sec || timings.ai_analysis_total_sec) },
    { type: "ingest", label: "recepción / carga del clip", value: Number(timings.clip_receive_sec) + Number(timings.frame_loading_sec || 0) },
  ].filter((c) => Number.isFinite(c.value) && c.value > 0);

  if (!candidates.length) return null;
  candidates.sort((a, b) => b.value - a.value);
  return candidates[0];
}

function renderTimingList(vm) {
  const list = document.getElementById("process-timing-list");
  if (!list) return;
  list.innerHTML = "";

  const timings = vm?.processingTimingsSec || {};
  STAGE_ROWS.forEach(([key, label]) => {
    if (timings[key] == null) return;
    const row = document.createElement("div");
    row.className = "process-times__row";
    row.innerHTML = "<dt>" + label + "</dt><dd>" + formatSeconds(timings[key]) + "</dd>";
    list.appendChild(row);
  });

  if (!list.children.length) {
    list.innerHTML = '<p class="control__hint">Sin desglose por etapa.</p>';
  }
}

function renderAnalytics(historyRuns) {
  const container = document.getElementById("perf-analytics");
  if (!container) return;

  if (!historyRuns.length) {
    container.innerHTML = '<p class="control__hint">Sin runs históricos cargados.</p>';
    return;
  }

  const byProvider = {};
  const byN = {};
  const byCategory = {};
  let confirmed = 0;
  let falseAlarm = 0;
  let ambiguous = 0;
  let pending = 0;

  historyRuns.forEach((run) => {
    const prov = run.model_provider || "unknown";
    byProvider[prov] = (byProvider[prov] || 0) + 1;
    const n = run.n_requested;
    if (n != null) byN[n] = (byN[n] || 0) + 1;
    if (run.category) {
      const cat = String(run.category).slice(0, 40);
      byCategory[cat] = (byCategory[cat] || 0) + 1;
    }
    const v = run.operator_validation?.status || "pending";
    if (v === "confirmed") confirmed++;
    else if (v === "false_alarm") falseAlarm++;
    else if (v === "ambiguous") ambiguous++;
    else pending++;
  });

  const validatedTotal = confirmed + falseAlarm + ambiguous;

  const grid = document.createElement("div");
  grid.className = "perf-analytics__grid";

  grid.appendChild(analyticsCard("Runs en historial", String(historyRuns.length)));
  grid.appendChild(analyticsCard("Confirmados", validatedTotal ? Math.round((confirmed / validatedTotal) * 100) + "%" : "—"));
  grid.appendChild(analyticsCard("Falsas alarmas", validatedTotal ? Math.round((falseAlarm / validatedTotal) * 100) + "%" : "—"));
  grid.appendChild(analyticsCard("Pendientes", String(pending)));
  grid.appendChild(analyticsCard("Ambiguos", validatedTotal ? String(ambiguous) : "—"));

  const provCard = document.createElement("div");
  provCard.className = "analytics-card analytics-card--wide";
  provCard.innerHTML = "<h4>Por proveedor</h4>";
  const provList = document.createElement("ul");
  provList.className = "analytics-list";
  Object.entries(byProvider).forEach(([prov, count]) => {
    const li = document.createElement("li");
    li.textContent = (PROVIDER_META[prov]?.name || prov) + ": " + count + " runs";
    provList.appendChild(li);
  });
  provCard.appendChild(provList);
  grid.appendChild(provCard);

  const nCard = document.createElement("div");
  nCard.className = "analytics-card analytics-card--wide";
  nCard.innerHTML = "<h4>Por N de collage</h4>";
  const nList = document.createElement("ul");
  nList.className = "analytics-list";
  [3, 6, 9].forEach((n) => {
    if (byN[n]) {
      const li = document.createElement("li");
      li.textContent = "N=" + n + ": " + byN[n] + " runs";
      nList.appendChild(li);
    }
  });
  if (!nList.children.length) nList.innerHTML = "<li>Sin datos de N.</li>";
  nCard.appendChild(nList);
  grid.appendChild(nCard);

  const catCard = document.createElement("div");
  catCard.className = "analytics-card analytics-card--wide";
  catCard.innerHTML = "<h4>Clases detectadas (histórico)</h4>";
  const catList = document.createElement("ul");
  catList.className = "analytics-list";
  const topCats = Object.entries(byCategory).sort((a, b) => b[1] - a[1]).slice(0, 8);
  if (!topCats.length) {
    catList.innerHTML = "<li>Sin categorías en el historial cargado.</li>";
  } else {
    topCats.forEach(([cat, count]) => {
      const li = document.createElement("li");
      li.textContent = cat + ": " + count;
      catList.appendChild(li);
    });
  }
  catCard.appendChild(catList);
  grid.appendChild(catCard);

  container.innerHTML = "";
  container.appendChild(grid);
}

function analyticsCard(label, value) {
  const card = document.createElement("div");
  card.className = "analytics-card";
  card.innerHTML = "<span>" + label + "</span><strong>" + value + "</strong>";
  return card;
}
