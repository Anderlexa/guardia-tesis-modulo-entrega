/** Panel de métricas de lote: visible solo bajo demanda (Trazabilidad). */

function traceLotExperimentId() {
  const scope = document.querySelector('input[name="history-scope"]:checked')?.value;
  if (scope !== "lots") return "";
  const val = document.getElementById("history-lot-select")?.value || "";
  return val && val !== "manual" ? val : "";
}

function isBatchLotId(eid) {
  const id = (eid || "").trim();
  if (!id || id === "manual") return false;
  return /^n[369]_lot_\d+$/i.test(id) || /^n[369]_local_lot_\d+$/i.test(id);
}

function isTraceLotMetricsAvailable() {
  if (document.body?.dataset?.hmiView !== "trace") return false;
  return isBatchLotId(traceLotExperimentId());
}

export function isMetricsPanelOpen() {
  return document.body.classList.contains("is-metrics-panel-open");
}

export function openMetricsPanel() {
  const panel = document.getElementById("batch-panel");
  if (!panel) return false;
  if (!isBatchLotId(traceLotExperimentId())) return false;
  panel.removeAttribute("hidden");
  document.body.classList.add("is-metrics-panel-open");
  updateMetricsPanelButton();
  return true;
}

export function closeMetricsPanel() {
  document.getElementById("batch-panel")?.setAttribute("hidden", "");
  document.body.classList.remove("is-metrics-panel-open");
  updateMetricsPanelButton();
}

export function updateMetricsPanelButton() {
  const btn = document.getElementById("batch-show-panel-btn");
  if (!btn) return;
  const lotReady = isTraceLotMetricsAvailable();
  btn.hidden = !lotReady;
  btn.disabled = !lotReady;
  if (!lotReady) {
    btn.title = "Selecciona un lote en el histórico";
    return;
  }
  btn.title = isMetricsPanelOpen()
    ? "El panel de métricas está abierto"
    : "Ver KPIs, ventanas ópticas y tabla del lote";
}
