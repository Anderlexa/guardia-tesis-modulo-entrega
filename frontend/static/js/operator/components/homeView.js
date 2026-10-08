/** Vista de Inicio / Dashboard: estado general desde /experiments. */

let loaded = false;

function fmtPct(v) {
  if (v == null || Number.isNaN(Number(v))) return "—";
  return Number(v).toFixed(2).replace(/\.00$/, "") + "%";
}

function providerLabel(p) {
  if (p === "local") return "IA local";
  if (p === "gemini") return "Gemini";
  return p || "—";
}

function renderExperiments(data) {
  const list = Array.isArray(data?.experiments) ? data.experiments : [];
  const withResults = list.filter((e) => e.has_results && e.accuracy_pct != null);

  const lotsEl = document.getElementById("home-m-lots");
  if (lotsEl) lotsEl.textContent = String(list.length || "—");

  const accEl = document.getElementById("home-m-acc");
  const best = withResults.reduce((m, e) => (e.accuracy_pct > m ? e.accuracy_pct : m), 0);
  if (accEl) accEl.textContent = withResults.length ? fmtPct(best) : "—";

  const container = document.getElementById("home-lots");
  if (!container) return;
  const top = [...withResults]
    .sort((a, b) => (b.accuracy_pct || 0) - (a.accuracy_pct || 0))
    .slice(0, 8);

  if (!top.length) {
    container.innerHTML = '<p class="control__hint">Sin lotes con resultados todavía.</p>';
    return;
  }

  container.innerHTML = top
    .map((e) => {
      const acc = e.accuracy_pct || 0;
      return `<div class="home-lot">
        <div class="home-lot__id">
          <strong>${e.display_name || e.experiment_id}</strong>
          <span class="home-lot__meta">${providerLabel(e.model_provider)} · N=${e.n_frames ?? "—"} · ${e.total_items ?? "—"} clips</span>
        </div>
        <div class="home-lot__acc">
          <span class="home-lot__bar"><span style="width:${Math.min(100, acc)}%"></span></span>
          <span class="home-lot__pct">${fmtPct(acc)}</span>
        </div>
      </div>`;
    })
    .join("");
}

export function loadHomeView(force = false) {
  if (loaded && !force) return;
  loaded = true;

  fetch("/experiments")
    .then((r) => (r.ok ? r.json() : null))
    .then((data) => { if (data) renderExperiments(data); })
    .catch(() => {
      const c = document.getElementById("home-lots");
      if (c) c.innerHTML = '<p class="control__hint">No se pudo cargar el catálogo.</p>';
    });
}
