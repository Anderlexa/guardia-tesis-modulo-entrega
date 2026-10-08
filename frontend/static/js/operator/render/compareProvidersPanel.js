/** Comparación Gemini vs IA local (lotes batch + runs). */

import { PROVIDER_META } from "../utils/badges.js";

const CATEGORY_ORDER = [
  "disparos",
  "incendios_provocados",
  "accidentes_transito",
  "peleas",
  "robos",
];

export function initProvidersComparePanel() {
  document.getElementById("providers-compare-refresh")?.addEventListener("click", loadProvidersCompare);
}

export async function loadProvidersCompare() {
  const root = document.getElementById("providers-compare-root");
  if (!root) return;
  root.innerHTML = '<p class="control__hint">Cargando comparación…</p>';
  try {
    const res = await fetch("/experiments/compare/providers");
    if (!res.ok) throw new Error("HTTP " + res.status);
    const data = await res.json();
    renderProvidersCompare(data);
  } catch (err) {
    root.innerHTML = '<p class="batch-table__empty">Error: ' + esc(err.message) + "</p>";
  }
}

function renderProvidersCompare(data) {
  const root = document.getElementById("providers-compare-root");
  if (!root) return;

  const labels = data.category_labels || {};
  const geminiBatch = data.gemini_batch?.experiments || [];
  const localBatch = data.local_batch?.experiments || [];
  const pairwise = data.pairwise_by_n || [];
  const geminiManual = data.gemini_manual || {};
  const localManual = data.local_manual || {};

  let html = '<div class="providers-compare">';

  if (pairwise.length) {
    html += sectionTitle("Gemini vs IA local (mismo N, último lote completo)");
    html += '<table class="batch-table"><thead><tr><th>N</th><th>Gemini</th><th>IA local</th><th>Δ local−Gemini</th></tr></thead><tbody>';
    pairwise.forEach((row) => {
      const g = row.gemini;
      const l = row.local;
      const gPct = g?.accuracy_pct != null ? g.accuracy_pct + "%" : "—";
      const lPct = l?.accuracy_pct != null ? l.accuracy_pct + "%" : "—";
      const delta = row.accuracy_delta_local_minus_gemini_pct;
      const deltaStr = delta != null ? (delta >= 0 ? "+" : "") + delta + "%" : "—";
      html += "<tr><td>" + row.n_frames + "</td><td>" + esc(g?.display_name || "—") + " · " + gPct +
        "</td><td>" + esc(l?.display_name || "—") + " · " + lPct +
        "</td><td><strong>" + deltaStr + "</strong></td></tr>";
    });
    html += "</tbody></table>";
  }

  html += sectionTitle("Gemini — lotes batch (300 clips)");
  html += renderExperimentTable(geminiBatch);
  if (geminiBatch.length) html += renderPerClassBlocks(geminiBatch, labels);

  html += sectionTitle((PROVIDER_META.local?.name || "IA local") + " — lotes batch");
  if (!localBatch.length) {
    html += '<p class="control__hint">Aún no hay lote local completo. Inicia batch con proveedor IA Local (N=6 recomendado).</p>';
  } else {
    html += renderExperimentTable(localBatch);
    html += renderPerClassBlocks(localBatch, labels);
  }

  html += sectionTitle("Análisis individuales (historial)");
  html += '<p class="control__hint">Runs fuera del batch masivo.</p>';
  html += providerStatsBlock("gemini", geminiManual);
  html += providerStatsBlock("local", localManual);

  html += "</div>";
  root.innerHTML = html;
}

function renderExperimentTable(rows) {
  if (!rows.length) return '<p class="batch-table__empty">Sin experimentos.</p>';
  let html = '<table class="batch-table"><thead><tr><th>Experimento</th><th>N</th><th>Proveedor</th><th>Precisión</th><th>Tiempo prom.</th><th>Prompt</th></tr></thead><tbody>';
  rows.forEach((row) => {
    html += "<tr><td>" + esc(row.display_name || row.experiment_id) +
      (row.is_baseline ? ' <span class="batch-badge batch-badge--corr">ref</span>' : "") +
      "</td><td>" + (row.n_frames ?? "—") +
      "</td><td>" + esc(row.model_name || row.model_provider || "—") +
      "</td><td><strong>" + (row.accuracy_pct != null ? row.accuracy_pct + "%" : "—") + "</strong></td><td>" +
      (row.avg_processing_time_sec != null ? row.avg_processing_time_sec + " s" : "—") +
      '</td><td class="providers-compare__prompt">' + esc(row.prompt_version || "—") + "</td></tr>";
  });
  html += "</tbody></table>";
  return html;
}

function renderPerClassBlocks(experiments, labels) {
  let html = '<div class="per-class-grid per-class-grid--compact">';
  experiments.forEach((exp) => {
    const perClass = exp.per_class || {};
    html += '<div class="per-class-card per-class-card--compact"><h4 class="per-class-card__title">' +
      esc(exp.display_name || exp.experiment_id) + " · N=" + (exp.n_frames ?? "?") + "</h4>";
    html += '<table class="per-class-table"><thead><tr><th>Categoría</th><th>Precisión</th><th>Aciertos</th></tr></thead><tbody>';
    CATEGORY_ORDER.forEach((slug) => {
      const row = perClass[slug];
      if (!row) return;
      const pct = row.accuracy_pct != null ? row.accuracy_pct + "%" : "—";
      html += '<tr class="' + precisionClass(row.accuracy_pct) + '"><td>' + esc(labels[slug] || slug) +
        '</td><td><strong>' + pct + "</strong></td><td>" + (row.correct ?? 0) + "/" + (row.total ?? 0) + "</td></tr>";
    });
    html += "</tbody></table></div>";
  });
  html += "</div>";
  return html;
}

function providerStatsBlock(kind, block) {
  const acc = block.accuracy_pct != null ? block.accuracy_pct + "%" : "—";
  const parts = [
    '<div class="providers-stats">',
    statBox("Casos", block.total_runs ?? 0),
    statBox("Evaluados", block.evaluated_runs ?? 0),
    statBox("Precisión", acc),
  ];
  if (block.by_n && Object.keys(block.by_n).length) {
    parts.push('<div class="providers-by-n">');
    Object.entries(block.by_n).forEach(([n, row]) => {
      parts.push('<span class="chip chip--experiment-mini">N=' + n + ": " +
        (row.accuracy_pct != null ? row.accuracy_pct + "%" : row.total + " casos") + "</span>");
    });
    parts.push("</div>");
  }
  parts.push("</div>");
  return parts.join("");
}

function statBox(label, value) {
  return '<div class="batch-kpi"><span class="batch-kpi__label">' + label +
    '</span><span class="batch-kpi__value">' + value + "</span></div>";
}

function sectionTitle(text) {
  return '<h3 class="providers-compare__section">' + esc(text) + "</h3>";
}

function precisionClass(pct) {
  if (pct == null) return "";
  if (pct >= 75) return "per-class-row--good";
  if (pct >= 50) return "per-class-row--mid";
  return "per-class-row--low";
}

function esc(s) {
  return String(s ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;");
}
