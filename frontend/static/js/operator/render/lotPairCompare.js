/** Comparación video a video entre lote Gemini y lote Local (mismo N). */

function esc(s) {
  return String(s ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;");
}

let onOpenClip = null;

export function initLotPairCompare(openClipHandler) {
  onOpenClip = openClipHandler;
  document.getElementById("lot-pair-refresh")?.addEventListener("click", () => loadLotPairCompare());
  document.getElementById("lot-pair-filter-match")?.addEventListener("change", () => loadLotPairCompare());
  document.getElementById("lot-pair-filter-category")?.addEventListener("change", () => loadLotPairCompare());
  document.getElementById("lot-pair-gemini-id")?.addEventListener("change", () => loadLotPairCompare());
  document.getElementById("lot-pair-local-id")?.addEventListener("change", () => loadLotPairCompare());
}

function pickLatestLot(experiments, n, provider) {
  const lots = (experiments || []).filter(
    (e) =>
      e.role === "lot" &&
      e.n_frames === n &&
      (e.model_provider === provider ||
        (provider === "local" && String(e.experiment_id || "").includes("_local_lot_")) ||
        (provider === "gemini" && String(e.experiment_id || "").match(/^n\d+_lot_/))),
  );
  lots.sort((a, b) => (b.lot_number || 0) - (a.lot_number || 0));
  return lots[0]?.experiment_id || "";
}

export function applyLotPairDefaults(catalog) {
  const exps = catalog?.experiments || [];
  const n = 9;
  const geminiSel = document.getElementById("lot-pair-gemini-id");
  const localSel = document.getElementById("lot-pair-local-id");
  if (!geminiSel || !localSel) return;

  const fill = (sel, provider) => {
    const prev = sel.value;
    const options = exps.filter(
      (e) =>
        e.role === "lot" &&
        e.n_frames === n &&
        (e.model_provider === provider ||
          (provider === "local" && String(e.experiment_id).includes("_local_lot_"))),
    );
    sel.innerHTML = options
      .map(
        (e) =>
          `<option value="${esc(e.experiment_id)}">${esc(e.display_name || e.experiment_id)} · ${e.accuracy_pct != null ? e.accuracy_pct + "%" : "—"}</option>`,
      )
      .join("");
    if (prev && options.some((o) => o.experiment_id === prev)) sel.value = prev;
    else if (options.length) sel.value = options[options.length - 1].experiment_id;
  };

  fill(geminiSel, "gemini");
  fill(localSel, "local");
  if (!geminiSel.value) geminiSel.value = pickLatestLot(exps, n, "gemini");
  if (!localSel.value) localSel.value = pickLatestLot(exps, n, "local");
}

export async function loadLotPairCompare() {
  const root = document.getElementById("lot-pair-compare-root");
  if (!root) return;

  const geminiId = document.getElementById("lot-pair-gemini-id")?.value;
  const localId = document.getElementById("lot-pair-local-id")?.value;
  if (!geminiId || !localId) {
    root.innerHTML = '<p class="control__hint">Selecciona ambos lotes N=9.</p>';
    return;
  }

  const match = document.getElementById("lot-pair-filter-match")?.value || "";
  const category = document.getElementById("lot-pair-filter-category")?.value || "";

  root.innerHTML = '<p class="control__hint">Cargando comparación pareada…</p>';

  const params = new URLSearchParams({
    gemini_id: geminiId,
    local_id: localId,
    limit: "300",
  });
  if (match) params.set("match", match);
  if (category) params.set("category", category);

  try {
    const res = await fetch("/experiments/compare/lots?" + params.toString());
    if (!res.ok) throw new Error("HTTP " + res.status);
    const data = await res.json();
    renderLotPairCompare(data);
  } catch (err) {
    root.innerHTML = '<p class="batch-table__empty">Error: ' + esc(err.message) + "</p>";
  }
}

function renderLotPairCompare(data) {
  const root = document.getElementById("lot-pair-compare-root");
  if (!root) return;

  const stats = data.pairwise_stats || {};
  const gs = data.gemini_summary || {};
  const ls = data.local_summary || {};
  const delta = stats.accuracy_delta_local_minus_gemini_pct;

  let html = '<div class="lot-pair-compare">';

  html += '<div class="lot-pair-kpis">';
  html += kpi("Gemini", gs.accuracy_pct, gs.correct, gs.total);
  html += kpi("IA local", ls.accuracy_pct, ls.correct, ls.total);
  html += kpi("Δ local−Gemini", delta, null, null, true);
  html += kpi("Ambos aciertan", null, stats.both_correct, stats.videos_aligned);
  html += kpi("Solo Gemini", null, stats.gemini_only_correct, stats.videos_aligned);
  html += kpi("Desacuerdo pred.", null, stats.prediction_disagree, stats.videos_aligned);
  html += "</div>";

  html +=
    '<table class="batch-table lot-pair-table"><thead><tr>' +
    "<th>Video</th><th>Real</th><th>Gemini</th><th>Local</th><th>Coinciden</th><th></th>" +
    "</tr></thead><tbody>";

  const rows = data.rows || [];
  if (!rows.length) {
    html += '<tr><td colspan="6" class="batch-table__empty">Sin filas para el filtro.</td></tr>';
  } else {
    rows.forEach((row) => {
      const g = row.gemini || {};
      const l = row.local || {};
      const agree = row.providers_agree ? "Sí" : "No";
      const gCell = cellPred(g.category, g.category_match);
      const lCell = cellPred(l.category, l.category_match);
      html +=
        "<tr>" +
        "<td class=\"lot-pair-table__file\">" +
        esc(row.video_filename) +
        "</td>" +
        "<td>" +
        esc(row.ground_truth_label || row.ground_truth_category) +
        "</td>" +
        "<td>" +
        gCell +
        "</td>" +
        "<td>" +
        lCell +
        "</td>" +
        "<td>" +
        agree +
        "</td>" +
        '<td class="lot-pair-table__actions">' +
        '<button type="button" class="btn btn--ghost btn--xs" data-open-gemini="' +
        esc(g.clip_id || "") +
        '">G</button>' +
        '<button type="button" class="btn btn--ghost btn--xs" data-open-local="' +
        esc(l.clip_id || "") +
        '">L</button>' +
        "</td></tr>";
    });
  }
  html += "</tbody></table></div>";
  root.innerHTML = html;

  root.querySelectorAll("[data-open-gemini]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const id = btn.getAttribute("data-open-gemini");
      if (id && onOpenClip) onOpenClip(id);
    });
  });
  root.querySelectorAll("[data-open-local]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const id = btn.getAttribute("data-open-local");
      if (id && onOpenClip) onOpenClip(id);
    });
  });
}

function kpi(label, pct, num, den, isDelta) {
  let val = "—";
  if (isDelta && pct != null) val = (pct >= 0 ? "+" : "") + pct + "%";
  else if (pct != null) val = pct + "%";
  else if (num != null && den != null) val = num + "/" + den;
  return (
    '<div class="batch-kpi lot-pair-kpi"><span class="batch-kpi__label">' +
    esc(label) +
    '</span><span class="batch-kpi__value">' +
    val +
    "</span></div>"
  );
}

function cellPred(cat, ok) {
  const cls = ok === true ? "lot-pair-pred--ok" : ok === false ? "lot-pair-pred--fail" : "";
  const icon = ok === true ? "✓ " : ok === false ? "✗ " : "";
  return '<span class="lot-pair-pred ' + cls + '">' + icon + esc(cat || "—") + "</span>";
}
