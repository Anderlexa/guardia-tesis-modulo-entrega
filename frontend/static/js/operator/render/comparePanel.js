/** Panel Comparación: baseline vs N=3/6/9. */

export function initComparePanel() {
  document.getElementById("compare-refresh")?.addEventListener("click", loadCompare);
  document.getElementById("compare-video-input")?.addEventListener("change", onVideoLookup);
  document.getElementById("compare-video-input")?.addEventListener("keydown", (e) => {
    if (e.key === "Enter") onVideoLookup();
  });
}

export async function loadCompare() {
  try {
    const res = await fetch("/experiments/compare");
    if (!res.ok) throw new Error("compare " + res.status);
    const data = await res.json();
    renderGlobalTable(data.global_comparison || []);
    window.__compareN3RefDelta = data.accuracy_delta_exp_N3_vs_baseline_N3 || null;
    renderDeltas(data.accuracy_delta_vs_baseline || {});
    renderConfusion(data.per_experiment || {});
    fillVideoList(data);
  } catch (err) {
    const el = document.getElementById("compare-global-table");
    if (el) el.innerHTML = "<p class=\"batch-table__empty\">Error: " + err.message + "</p>";
  }
}

function renderGlobalTable(rows) {
  const el = document.getElementById("compare-global-table");
  if (!el) return;
  if (!rows.length) {
    el.innerHTML = "<p class=\"batch-table__empty\">Sin resultados aún.</p>";
    return;
  }
  const sel = document.getElementById("compare-ai-info-select");
  if (sel) {
    sel.innerHTML = rows
      .map((r) => {
        const id = r.experiment_id || "";
        const label = (r.display_name || id) + (r.accuracy_pct != null ? " · " + r.accuracy_pct + "%" : "");
        return "<option value=\"" + esc(id) + "\">" + esc(label) + "</option>";
      })
      .join("");
  }

  let html = "<table class=\"batch-table\"><thead><tr><th>Corrida</th><th>N</th><th>Lote</th><th>Precisión</th><th>Aciertos</th><th>Total</th><th>Tiempo prom.</th></tr></thead><tbody>";
  rows.forEach((r) => {
    const lot = r.role === "reference" ? "ref" : (r.lot_number ?? "—");
    html += "<tr><td>" + esc(r.display_name || r.experiment_id) + "</td><td>" + (r.n_frames ?? "—") +
      "</td><td>" + lot +
      "</td><td><strong>" + (r.accuracy_pct != null ? r.accuracy_pct + "%" : "—") + "</strong></td><td>" +
      (r.correct ?? "—") + "</td><td>" + (r.total ?? "—") + "</td><td>" +
      (r.avg_processing_time_sec != null ? r.avg_processing_time_sec + " s" : "—") + "</td></tr>";
  });
  html += "</tbody></table>";
  el.innerHTML = html;
}

function renderDeltas(delta) {
  const el = document.getElementById("compare-deltas");
  if (!el) return;
  const parts = [];
  if (delta.baseline_accuracy_pct != null) {
    parts.push("Baseline: " + delta.baseline_accuracy_pct + "%");
  }
  const latest = delta.latest_by_n || [];
  latest.forEach((block) => {
    if (block.accuracy_pct != null) {
      const label = "N=" + block.n_frames + " L" + (block.lot_number || "?");
      parts.push(label + ": " + block.accuracy_pct + "%");
    }
  });
  if (window.__compareN3RefDelta) {
    const d = window.__compareN3RefDelta;
    if (d.delta != null) {
      parts.push("Último N=3 vs ref N=3: " + (d.delta > 0 ? "+" : "") + d.delta + " pp");
    }
  }
  el.innerHTML = parts.length
    ? "<p class=\"compare-deltas__text\">" + parts.join(" · ") + "</p>"
    : "";
}

function renderConfusion(perExperiment) {
  const root = document.getElementById("compare-confusion");
  if (!root) return;
  root.innerHTML = "";
  const keys = Object.keys(perExperiment).sort();
  keys.forEach((eid) => {
    const block = perExperiment[eid];
    if (!block?.has_results || !block.confusion_matrix) return;
    const card = document.createElement("div");
    card.className = "compare-confusion-card";
    card.innerHTML = "<h4>" + esc(block.display_name || eid) + "</h4>";
    card.appendChild(matrixTable(block.confusion_matrix));
    root.appendChild(card);
  });
  if (!root.children.length) {
    root.innerHTML = "<p class=\"batch-table__empty\">Ejecuta los experimentos para ver matrices.</p>";
  }
}

function matrixTable(matrix) {
  const preds = new Set();
  Object.values(matrix).forEach((row) => {
    Object.keys(row).forEach((k) => preds.add(k));
  });
  const predList = [...preds].sort();
  const table = document.createElement("table");
  table.className = "batch-table batch-table--matrix";
  let head = "<thead><tr><th>Real \\ Pred</th>";
  predList.forEach((p) => { head += "<th>" + esc(p) + "</th>"; });
  head += "</tr></thead><tbody>";
  let body = "";
  Object.keys(matrix).forEach((gt) => {
    body += "<tr><th>" + esc(gt) + "</th>";
    predList.forEach((p) => {
      body += "<td>" + (matrix[gt][p] || 0) + "</td>";
    });
    body += "</tr>";
  });
  table.innerHTML = head + body + "</tbody>";
  return table;
}

function fillVideoList(data) {
  const list = document.getElementById("compare-video-list");
  if (!list) return;
  list.innerHTML = "";
  const names = new Set();
  const per = data.per_experiment || {};
  Object.values(per).forEach((exp) => {
    if (!exp.summary) return;
  });
  fetch("/experiments/exp_N9/results?limit=1").catch(() => {});
  fetch("/experiments/baseline/results")
    .then((r) => r.json())
    .then((d) => {
      (d.items || []).forEach((it) => {
        const n = it.video_filename || it.filename;
        if (n) names.add(n);
      });
      return fetch("/experiments/exp_N9/results");
    })
    .then((r) => r.json())
    .then((d) => {
      (d.items || []).forEach((it) => {
        const n = it.video_filename || it.filename;
        if (n) names.add(n);
      });
      [...names].sort().slice(0, 300).forEach((n) => {
        const opt = document.createElement("option");
        opt.value = n;
        list.appendChild(opt);
      });
    })
    .catch(() => { /* sin catálogo */ });
}

async function onVideoLookup() {
  const input = document.getElementById("compare-video-input");
  const detail = document.getElementById("compare-video-detail");
  if (!input || !detail) return;
  const video = input.value.trim();
  if (!video) return;
  try {
    const res = await fetch("/experiments/compare?video=" + encodeURIComponent(video));
    const data = await res.json();
    const vd = data.video_detail;
    if (!vd) {
      detail.innerHTML = "<p class=\"batch-table__empty\">Video no encontrado en resultados.</p>";
      return;
    }
    let html = "<p><strong>Real:</strong> " + esc(vd.ground_truth_label || vd.ground_truth_category) + "</p><table class=\"batch-table\"><thead><tr><th>Experimento</th><th>N</th><th>Normalizada</th><th>Match</th><th>Conf.</th></tr></thead><tbody>";
    EXP_ORDER.forEach((eid) => {
      const cell = vd.by_experiment?.[eid];
      if (!cell) {
        html += "<tr><td>" + eid + "</td><td colspan=\"4\">—</td></tr>";
        return;
      }
      html += "<tr><td>" + eid + "</td><td>" + (cell.n_frames ?? "—") + "</td><td>" +
        esc(cell.predicted_category_normalized || "—") + "</td><td>" +
        (cell.category_match ? "✓" : "✗") + "</td><td>" +
        (cell.confianza != null ? Math.round(cell.confianza * 100) + "%" : "—") + "</td></tr>";
    });
    html += "</tbody></table>";
    if (vd.by_experiment?.exp_N9?.justificacion_breve) {
      html += "<p class=\"compare-just\"><em>N=9:</em> " + esc(vd.by_experiment.exp_N9.justificacion_breve) + "</p>";
    }
    detail.innerHTML = html;
  } catch (err) {
    detail.innerHTML = "<p>Error: " + esc(err.message) + "</p>";
  }
}

function esc(s) {
  return String(s ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;");
}
