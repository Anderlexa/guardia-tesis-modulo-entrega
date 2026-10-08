/** Vista «Resultados Globales»: KPIs consolidados del análisis de lotes. */

let loaded = false;

function fmtPct(v) {
  if (v == null || Number.isNaN(Number(v))) return "—";
  return (Number(v) * 100).toFixed(2).replace(/\.00$/, "") + "%";
}

function fmtNum(v, d = 2) {
  if (v == null || Number.isNaN(Number(v))) return "—";
  return Number(v).toFixed(d);
}

function providerShort(p) {
  if (p === "gemini_cloud") return "Gemini";
  if (p === "qwen_local") return "Qwen local";
  return p || "—";
}

function setText(id, text) {
  const el = document.getElementById(id);
  if (el) el.textContent = text;
}

function renderKpis(eda, best) {
  setText("gr-m-clips", `${eda?.successful_clips ?? "—"} / ${eda?.total_clips ?? "—"}`);
  setText("gr-m-f1", fmtPct(eda?.global_f1_macro));
  const bf = best?.mejor_f1 || {};
  setText(
    "gr-m-best",
    bf.lote_id ? `${bf.lote_id} (N=${bf.n_frames ?? "—"})` : "—"
  );
  const lots = (window.__grLotKpis || []).find((r) => r.lote_id === bf.lote_id);
  const mean = lots?.timing_total_ms?.mean;
  setText("gr-m-time", mean != null ? `${fmtNum(mean / 1000, 1)} s` : "—");
}

function renderLotsTable(lotKpis) {
  const tbody = document.getElementById("gr-lots-tbody");
  if (!tbody) return;
  if (!lotKpis?.length) {
    tbody.innerHTML = '<tr><td colspan="8">Sin datos</td></tr>';
    return;
  }
  tbody.innerHTML = lotKpis
    .map((r) => {
      const t = r.timing_total_ms?.mean;
      return `<tr data-lote="${r.lote_id}">
        <td><strong>${r.lote_id}</strong></td>
        <td>${r.n_frames ?? "—"}</td>
        <td>${providerShort(r.modelo_ia)}</td>
        <td>${r.prompt_id || "—"}</td>
        <td>${r.clips ?? "—"}</td>
        <td>${fmtPct(r.f1_macro)}</td>
        <td>${t != null ? fmtNum(t / 1000, 1) + " s" : "—"}</td>
        <td>${r.lote_completo ? "Sí" : "No"}</td>
      </tr>`;
    })
    .join("");
}

function renderBestPrompt(topPrompt) {
  const box = document.getElementById("gr-best-prompt");
  if (!box) return;
  if (!topPrompt) {
    box.innerHTML = '<p class="control__hint">Sin prompt destacado.</p>';
    return;
  }
  box.innerHTML = `
    <p><strong>${topPrompt.prompt_id}</strong> · F1 macro ${fmtPct(topPrompt.f1_macro)} · ${topPrompt.clips} clips</p>
    <pre class="gr-prompt-pre">${(topPrompt.prompt_texto_resumen || "Texto no disponible en summary.").replace(/</g, "&lt;")}</pre>`;
}

function renderFigures(figures) {
  const gal = document.getElementById("gr-figures");
  if (!gal) return;
  if (!figures?.length) {
    gal.innerHTML = '<p class="control__hint">Sin figuras. Regenera el análisis.</p>';
    return;
  }
  gal.innerHTML = figures
    .map((url) => {
      const name = url.split("/").pop();
      return `<figure class="gr-fig">
        <a href="${url}" target="_blank" rel="noopener"><img src="${url}" alt="${name}" loading="lazy" /></a>
        <figcaption>${name} <a href="${url}" download>PNG</a></figcaption>
      </figure>`;
    })
    .join("");
}

function renderModelCompare(stats) {
  const el = document.getElementById("gr-model-compare");
  if (!el) return;
  const m = stats?.models_inference || {};
  el.innerHTML = `
    <ul class="gr-stat-list">
      <li>Gemini — media inferencia: <strong>${fmtNum(m.gemini_mean_ms, 0)} ms</strong> · IC95 ${JSON.stringify(m.gemini_ci95 || [])}</li>
      <li>Qwen local — media inferencia: <strong>${fmtNum(m.qwen_mean_ms, 0)} ms</strong> · IC95 ${JSON.stringify(m.qwen_ci95 || [])}</li>
      <li>Test ${m.test || "N/D"} · p=${m.p_value ?? "—"} ${m.significant ? "(significativo)" : ""}</li>
    </ul>`;
}

function renderNChartHint(eda) {
  const el = document.getElementById("gr-n-hint");
  if (!el) return;
  const dist = eda?.n_distribucion || {};
  el.textContent = `Distribución por N: ${Object.entries(dist).map(([k, v]) => `N=${k}→${v}`).join(", ") || "—"}. Ver fig03_n_f1_tiempo.png.`;
}

function applySummary(data) {
  if (!data?.available) {
    document.getElementById("gr-status")?.classList.add("is-missing");
    setText("gr-status-msg", data?.message || "Análisis no disponible.");
    return;
  }
  document.getElementById("gr-status")?.classList.remove("is-missing");
  setText("gr-status-msg", `Actualizado: ${data.generated_at || "—"}`);
  window.__grLotKpis = data.lot_kpis || [];
  renderKpis(data.eda, data.best);
  renderLotsTable(data.lot_kpis);
  renderBestPrompt(data.top_prompt);
  renderFigures(data.figures);
  renderModelCompare(data.stats);
  renderNChartHint(data.eda);
}

export function loadGlobalResultsView(force = false) {
  if (loaded && !force) return;
  loaded = true;
  fetch("/global-analysis/summary")
    .then((r) => (r.ok ? r.json() : { available: false }))
    .then(applySummary)
    .catch(() => applySummary({ available: false, message: "Error al cargar el análisis." }));
}

export function regenerateGlobalAnalysis() {
  const btn = document.getElementById("gr-regenerate-btn");
  if (btn) {
    btn.disabled = true;
    btn.textContent = "Regenerando…";
  }
  return fetch("/global-analysis/regenerate", { method: "POST" })
    .then((r) => (r.ok ? r.json() : null))
    .then((data) => {
      loaded = false;
      loadGlobalResultsView(true);
      return data;
    })
    .finally(() => {
      if (btn) {
        btn.disabled = false;
        btn.textContent = "Regenerar análisis";
      }
    });
}

export function initGlobalResultsView() {
  document.getElementById("gr-regenerate-btn")?.addEventListener("click", () => {
    regenerateGlobalAnalysis();
  });
  document.getElementById("gr-export-md")?.addEventListener("click", (e) => {
    e.preventDefault();
    window.open("/resultados/analisis_global/reporte_resultados_globales.md", "_blank");
  });
  document.getElementById("gr-export-csv")?.addEventListener("click", (e) => {
    e.preventDefault();
    window.open("/resultados/analisis_global/master_dataframe.csv", "_blank");
  });
  const filter = document.getElementById("gr-lot-filter");
  if (filter) {
    filter.addEventListener("input", () => {
      const q = filter.value.trim().toLowerCase();
      document.querySelectorAll("#gr-lots-tbody tr").forEach((tr) => {
        const id = (tr.dataset.lote || "").toLowerCase();
        tr.hidden = q && !id.includes(q);
      });
    });
  }
}
