/** Render del panel y progreso de evaluación masiva. */

import { setBatchPanelExperimentId } from "../components/aiDocModal.js";
import { refreshProviderUi } from "../components/providerSelect.js";
import { formatSeconds } from "../utils/format.js";
import { variantLabel } from "../components/frameStrategy.js";

const LEGACY_CATEGORY_LABELS = {
  disparos: "Disparos (carpeta)",
  incendios_provocados: "Incendios provocados (carpeta)",
  accidentes_transito: "Accidentes de tránsito",
  peleas: "Peleas (carpeta)",
  robos: "Robos (carpeta)",
};

const EVAL_CATEGORY_LABELS = {
  incendios: "Incendios",
  accidentes_transito: "Accidentes de tránsito",
  incidentes_peatonales: "Incidentes peatonales",
  sin_incidentes: "Sin incidentes catalogizados",
};

const EVAL_CATEGORY_ORDER = [
  "incendios",
  "accidentes_transito",
  "incidentes_peatonales",
  "sin_incidentes",
];

function experimentTitle(eid, data) {
  if (data?.lot_number != null && data?.n_frames != null) {
    return "N=" + data.n_frames + " · Lote " + data.lot_number;
  }
  const known = {
    baseline: "Referencia N=9",
    baseline_N3: "Referencia N=3",
  };
  return known[eid] || eid || "—";
}

function isEvalTaxonomy(data, perClass) {
  const tv = data?.taxonomy_version || "";
  if (String(tv).includes("v2")) return true;
  if (!perClass) return false;
  return EVAL_CATEGORY_ORDER.some((slug) => perClass[slug]);
}

function pickPerClass(summary, data) {
  if (!summary) return null;
  const evalPc = summary.per_class_eval;
  const evalKeys = evalPc
    ? Object.keys(evalPc).filter((k) => k && k !== "unknown")
    : [];
  if (evalKeys.length) return evalPc;
  const legacyPc = summary.per_class;
  if (legacyPc && Object.keys(legacyPc).length) return legacyPc;
  return evalPc || null;
}

/** Orden estable: v2 eval (4 clases) o carpetas legacy; incluye claves extra al final. */
function perClassDisplayOrder(perClass, data) {
  if (!perClass || !Object.keys(perClass).length) return [];
  const keys = Object.keys(perClass);
  const base = isEvalTaxonomy(data, perClass)
    ? EVAL_CATEGORY_ORDER
    : Object.keys(LEGACY_CATEGORY_LABELS);
  const ordered = base.filter((slug) => perClass[slug]);
  const tail = keys.filter((slug) => !ordered.includes(slug)).sort();
  return ordered.concat(tail);
}

function providerLabel(data) {
  const p = data?.model_provider;
  if (p === "local") return "IA local";
  if (p === "gemini") return "Gemini";
  return "Gemini o IA local";
}

function categoryLabel(key, data) {
  if (isEvalTaxonomy(data) || EVAL_CATEGORY_LABELS[key]) {
    return EVAL_CATEGORY_LABELS[key] || LEGACY_CATEGORY_LABELS[key] || key || "—";
  }
  return LEGACY_CATEGORY_LABELS[key] || EVAL_CATEGORY_LABELS[key] || key || "—";
}

function exportLinks(experimentId) {
  const jsonA = document.getElementById("batch-download-json");
  const csvA = document.getElementById("batch-download-csv");
  const eid = experimentId || "baseline_N3";
  const names = {
    baseline: "results_baseline",
    baseline_N3: "results_baseline_N3",
  };
  const base = "/artifacts/experiments/" + eid + "/";
  const file = names[eid] || "results.json";
  if (jsonA) {
    jsonA.href = base + file;
    jsonA.hidden = false;
  }
  if (csvA) {
    csvA.href = base + file.replace(".json", ".csv");
    csvA.hidden = false;
  }
}

export function renderBatchProgress(status) {
  const wrap = document.getElementById("batch-progress-wrap");
  const label = document.getElementById("batch-progress-label");
  const pctEl = document.getElementById("batch-progress-pct");
  const fill = document.getElementById("batch-progress-fill");
  const bar = document.getElementById("batch-progress-bar");
  const clipEl = document.getElementById("batch-current-clip");

  if (!wrap || !status) return;
  if (status.status === "running" || status.completed > 0) {
    wrap.hidden = false;
  }

  const total = status.total || 0;
  const done = status.completed || 0;
  const pct = total ? Math.round((done / total) * 100) : 0;

  if (label) {
    label.textContent = total
      ? done + " / " + total + " · " + (status.correct || 0) + " aciertos"
      : "—";
  }
  if (pctEl) pctEl.textContent = pct + "%";
  if (fill) fill.style.width = pct + "%";
  if (bar) {
    bar.setAttribute("aria-valuenow", String(pct));
    bar.setAttribute("aria-valuemax", "100");
  }
  if (clipEl) {
    const folder = status.current_folder ? " · " + status.current_folder : "";
    clipEl.textContent = status.current_filename
      ? "#" + status.current_index + " " + status.current_filename + folder
      : "—";
  }
}

export function renderBatchSidebarStatus(status) {
  const el = document.getElementById("batch-sidebar-status");
  if (!el || !status) return;
  const st = status.status || "idle";
  if (st === "running") {
    el.dataset.batchActive = "1";
    const prov =
      status.provider === "local"
        ? "IA local"
        : status.provider === "gemini"
          ? "Gemini"
          : "";
    el.textContent = "Procesando lote" + (prov ? " (" + prov + ")…" : "…");
    return;
  }
  delete el.dataset.batchActive;
  if (st === "idle") {
    refreshProviderUi();
    return;
  }
  const map = {
    completed: "Lote finalizado.",
    cancelled: "Lote cancelado.",
    error: "Error: " + (status.last_error || "desconocido"),
  };
  el.textContent = map[st] || st;
}

export function renderBatchPanel(data, onSelectRun, experimentId) {
  const kpiRoot = document.getElementById("batch-summary-kpis");
  const perClassRoot = document.getElementById("batch-per-class-metrics");
  const categoryFocus = document.getElementById("batch-category-focus");
  const tbody = document.getElementById("batch-results-body");
  if (!tbody) return;

  const summary = data?.summary || {};
  const eid = data?.experiment_id || "";
  setBatchPanelExperimentId(eid);
  const activeCategory = document.getElementById("batch-filter-category")?.value || "";
  const nFrames = data?.n_frames;
  exportLinks(eid);
  const eyebrow = document.getElementById("batch-panel-eyebrow");
  const title = document.getElementById("batch-panel-title");
  const lotNum = data?.lot_number ?? summary?.lot_number;
  const expLabel = experimentTitle(eid, { n_frames: nFrames, lot_number: lotNum });
  const variantTag =
    data?.variant && data.variant !== "baseline"
      ? " · " + variantLabel(data.variant)
      : "";
  if (eyebrow) eyebrow.textContent = expLabel + " · " + providerLabel(data) + variantTag;
  if (title) {
    title.textContent =
      "Evaluación masiva — " +
      (summary.total ?? data?.items?.length ?? 0) +
      " clips" +
      variantTag;
  }

  renderOpticalWindowsSection(data);
  renderVariantCompare(data);

  const perClass = pickPerClass(summary, data);
  renderPerClassMetrics(perClassRoot, perClass, activeCategory, data);
  renderCategoryFocus(categoryFocus, perClass, activeCategory, data);

  if (kpiRoot) {
    const dual = data?.dual_variant;
    const cmp = dual?.comparison || data?.variant_comparison;
    const manifest = cmp?.manifest;
    const baseAcc =
      manifest?.baseline_accuracy_pct ?? dual?.baselineSummary?.accuracy_pct;
    const winAcc =
      manifest?.variant_accuracy_pct ?? dual?.windowsSummary?.accuracy_pct;
    const hasDual = baseAcc != null && winAcc != null;
    const activeVariant = data?.variant || "baseline";
    const acc =
      activeVariant === "aufm_equal_windows" && winAcc != null
        ? winAcc + "%"
        : summary.accuracy_pct != null
          ? summary.accuracy_pct + "%"
          : "—";

    const kpiItems = [
      kpi("Procesados", summary.total ?? data?.items?.length ?? 0),
      kpi("Aciertos", summary.correct ?? "—"),
      kpi("Fallos IA", summary.failed ?? "—"),
    ];

    if (hasDual) {
      kpiItems.push(kpi("Original (lote)", baseAcc + "%"));
      kpiItems.push(kpi("Ventanas ópticas", winAcc + "%"));
    } else {
      kpiItems.push(kpi("Precisión", acc));
    }

    kpiItems.push(kpi("Tiempo prom.", formatSeconds(summary.avg_processing_time_sec)));
    kpiRoot.innerHTML = kpiItems.join("");
  }

  const items = data?.items || [];
  if (!items.length) {
    tbody.innerHTML = '<tr><td colspan="9" class="batch-table__empty">Sin filas para los filtros actuales.</td></tr>';
    return;
  }

  tbody.innerHTML = items.map((row) => {
    const state = !row.success
      ? '<span class="batch-badge batch-badge--error">Error</span>'
      : row.category_match
        ? '<span class="batch-badge batch-badge--ok">Acierto</span>'
        : '<span class="batch-badge batch-badge--fail">Fallo</span>';
    const reanalBadge = row.reanalyzed
      ? ' <span class="batch-badge batch-badge--reanal">reanal.</span>'
      : "";
    const canOpen = row.clip_id && (!data?.variant || data.variant === "baseline" || row.reanalyzed);
    const detailBtn = canOpen
      ? '<button type="button" class="batch-table__btn" data-clip-id="' + escapeAttr(row.clip_id) +
        '" data-video-filename="' + escapeAttr(row.filename || row.video_filename || "") + '">Ver caso</button>'
      : '<span class="batch-table__muted" title="Sin reanálisis en esta versión">—</span>';
    return "<tr>" +
      "<td>" + row.index + "</td>" +
      "<td title=\"" + escapeAttr(row.filename) + "\">" + escapeHtml(shortName(row.filename)) + "</td>" +
      "<td>" + escapeHtml(categoryLabel(row.ground_truth_eval_category || row.ground_truth_category, data)) + "</td>" +
      "<td title=\"" + escapeAttr(row.predicted_category) + "\">" + escapeHtml(shortName(row.predicted_category || "—")) + "</td>" +
      "<td><strong>" + escapeHtml(row.categoria_normalizada || row.predicted_category_normalized || "—") + "</strong></td>" +
      "<td>" + (row.confianza != null ? Math.round(Number(row.confianza) * 100) + "%" : "—") + "</td>" +
      "<td>" + state + reanalBadge + (row.normalization_corrected ? " <span class=\"batch-badge batch-badge--corr\" title=\"" + escapeAttr(row.normalization_reason) + "\">corr.</span>" : "") + "</td>" +
      "<td>" + formatSeconds(row.processing_time_sec) + "</td>" +
      "<td>" + detailBtn + "</td>" +
      "</tr>";
  }).join("");

  const eidForCase = experimentId || eid;
  const variantsAvailable = data?.variants_available || ["baseline"];
  tbody.querySelectorAll(".batch-table__btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const clipId = btn.getAttribute("data-clip-id");
      const videoFilename = btn.getAttribute("data-video-filename");
      if (clipId && onSelectRun) {
        const row = items.find(
          (r) => (r.filename || r.video_filename) === videoFilename || r.clip_id === clipId
        );
        onSelectRun(clipId, {
          experimentId: eidForCase,
          videoFilename,
          baselineClipId: row?.baseline_clip_id || row?.reanalysis_of_clip_id || clipId,
          variantsAvailable,
          activeVariant: data?.variant || "baseline",
        });
      }
    });
  });
}

function renderOpticalWindowsSection(data) {
  const el = document.getElementById("batch-optical-compare");
  if (!el) return;

  const dual = data?.dual_variant;
  const available = data?.variants_available || [];
  const hasWindows = available.includes("aufm_equal_windows");
  const base = dual?.baselineSummary || (data?.variant === "baseline" || !data?.variant ? data?.summary : null);
  const win = dual?.windowsSummary;
  const cmp = dual?.comparison || data?.variant_comparison;
  const manifest = cmp?.manifest;

  if (!hasWindows || !base) {
    el.hidden = true;
    el.innerHTML = "";
    return;
  }

  const delta =
    base?.accuracy_pct != null && win?.accuracy_pct != null
      ? (Number(win.accuracy_pct) - Number(base.accuracy_pct)).toFixed(2)
      : null;
  const deltaLabel =
    delta == null
      ? ""
      : Number(delta) > 0
        ? '<span class="optical-delta optical-delta--up">+' + delta + " pp</span>"
        : Number(delta) < 0
          ? '<span class="optical-delta optical-delta--down">' + delta + " pp</span>"
          : '<span class="optical-delta">sin cambio</span>';

  el.hidden = false;
  el.innerHTML =
    '<header class="batch-optical-compare__head">' +
    '<span class="block__eyebrow">Reanálisis disponible</span>' +
    "<h3>Ventanas ópticas vs versión original</h3>" +
    "</header>" +
    '<div class="batch-optical-compare__grid">' +
    opticalMetricCard("Original", base, "Flujo óptico inicial del lote") +
    opticalMetricCard(
      "Ventanas ópticas",
      win || {},
      manifest
        ? (manifest.overlay_count || cmp?.reanalyzed_count || 0) + " clips reanalizados"
        : "Sin métricas de variante",
      true
    ) +
    "</div>" +
    '<div class="batch-optical-compare__footer">' +
    (cmp
      ? "Recuperados: <strong>" + (cmp.recovered ?? 0) + "</strong> · " +
        "Regresiones: <strong>" + (cmp.regressed ?? 0) + "</strong> · " +
        "Reanalizados: " + (cmp.reanalyzed_count ?? manifest?.overlay_count ?? 0) +
        (deltaLabel ? " · Δ precisión " + deltaLabel : "")
      : "Usa el selector de versión para ver la tabla con ventanas ópticas.") +
    "</div>";
}

function opticalMetricCard(title, summary, subtitle, highlight) {
  const acc = summary?.accuracy_pct != null ? summary.accuracy_pct + "%" : "—";
  const cls = highlight ? " optical-metric-card--highlight" : "";
  return (
    '<article class="optical-metric-card' + cls + '">' +
    "<h4>" + escapeHtml(title) + "</h4>" +
    '<p class="optical-metric-card__sub">' + escapeHtml(subtitle) + "</p>" +
    '<dl class="optical-metric-card__dl">' +
    "<div><dt>Precisión</dt><dd><strong>" + acc + "</strong></dd></div>" +
    "<div><dt>Aciertos</dt><dd>" + (summary?.correct ?? "—") + "</dd></div>" +
    "<div><dt>Fallos</dt><dd>" + (summary?.failed ?? "—") + "</dd></div>" +
    "<div><dt>Procesados</dt><dd>" + (summary?.total ?? "—") + "</dd></div>" +
    "</dl></article>"
  );
}

function renderVariantCompare(data) {
  const el = document.getElementById("batch-variant-compare");
  if (!el) return;
  const cmp = data?.variant_comparison;
  const variant = data?.variant;
  const manifest = cmp?.manifest;
  if (!cmp || !manifest || variant === "baseline" || !variant) {
    el.hidden = true;
    el.innerHTML = "";
    return;
  }
  const baseAcc = manifest.baseline_accuracy_pct;
  const varAcc = manifest.variant_accuracy_pct ?? data?.summary?.accuracy_pct;
  el.hidden = false;
  el.innerHTML =
    '<div class="batch-variant-compare__inner">' +
    "<strong>Vista activa: ventanas ópticas</strong> · " +
    "Recuperados: <strong>" + (cmp.recovered ?? 0) + "</strong> · " +
    "Regresiones: <strong>" + (cmp.regressed ?? 0) + "</strong> · " +
    "Reanalizados: " + (cmp.reanalyzed_count ?? manifest.overlay_count ?? 0) +
    (baseAcc != null && varAcc != null
      ? " · Precisión " + baseAcc + "% → <strong>" + varAcc + "%</strong>"
      : "") +
    "</div>";
}

function kpi(label, value) {
  return '<div class="batch-kpi"><span class="batch-kpi__label">' + label + '</span><span class="batch-kpi__value">' + value + '</span></div>';
}

function renderPerClassMetrics(root, perClass, activeCategory, data) {
  if (!root) return;
  if (!perClass || !Object.keys(perClass).length) {
    root.innerHTML = "";
    root.hidden = true;
    return;
  }
  root.hidden = false;
  let rows = "";
  const slugs = perClassDisplayOrder(perClass, data);
  slugs.forEach((slug) => {
    const row = perClass[slug];
    if (!row) return;
    const pct = row.accuracy_pct != null ? row.accuracy_pct + "%" : "—";
    const isActive = activeCategory === slug;
    const rowClass = precisionRowClass(row.accuracy_pct) + (isActive ? " per-class-row--selected" : "");
    rows += '<tr class="' + rowClass + '" data-category="' + escapeAttr(slug) + '">' +
      "<td>" + escapeHtml(categoryLabel(slug, data)) + "</td>" +
      "<td><strong>" + pct + "</strong></td>" +
      "<td>" + (row.correct ?? 0) + "/" + (row.total ?? 0) + "</td>" +
      "<td>" + (row.incorrect ?? 0) + " fallos</td>" +
      "</tr>";
  });
  root.innerHTML =
    '<div class="per-class-card">' +
    '<h3 class="per-class-card__title">Precisión por categoría (ground truth)</h3>' +
    '<table class="per-class-table"><thead><tr>' +
    "<th>Categoría</th><th>Precisión</th><th>Aciertos</th><th>Detalle</th>" +
    "</tr></thead><tbody>" + rows + "</tbody></table></div>";
}

function renderCategoryFocus(el, perClass, activeCategory, data) {
  if (!el) return;
  if (!activeCategory || !perClass?.[activeCategory]) {
    el.hidden = true;
    el.innerHTML = "";
    return;
  }
  const row = perClass[activeCategory];
  const pct = row.accuracy_pct != null ? row.accuracy_pct + "%" : "—";
  el.hidden = false;
  el.innerHTML =
    '<div class="batch-category-focus__inner">' +
    '<span class="batch-category-focus__label">Filtro activo · ' + escapeHtml(categoryLabel(activeCategory, data)) + "</span>" +
    '<span class="batch-category-focus__value">Precisión <strong>' + pct + "</strong> · " +
    (row.correct ?? 0) + " aciertos de " + (row.total ?? 0) + " clips</span>" +
    "</div>";
}

function precisionRowClass(pct) {
  if (pct == null) return "";
  if (pct >= 75) return "per-class-row--good";
  if (pct >= 50) return "per-class-row--mid";
  return "per-class-row--low";
}

function shortName(name) {
  if (!name || name.length <= 28) return name || "—";
  return name.slice(0, 12) + "…" + name.slice(-12);
}

function escapeHtml(s) {
  return String(s ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
}

function escapeAttr(s) {
  return String(s ?? "").replace(/"/g, "&quot;");
}
