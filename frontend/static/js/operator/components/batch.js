/** Evaluación masiva: un lote nuevo por N (nunca sobrescribe lotes previos). */



import { renderBatchPanel, renderBatchSidebarStatus } from "../render/batchPanel.js";

import {
  getSelectedExperiment,
  isBatchExperimentId,
  syncHistoryFiltersForExperiment,
} from "./traceHistory.js";
import {
  getActiveLotVariant,
  getBatchSelectionStrategy,
  setActiveLotVariant,
  VARIANT_BASELINE,
  VARIANT_WINDOWS,
} from "./frameStrategy.js";
import {
  bindLotVariantBar,
  updateBatchPanelVariantToolbar,
} from "./lotVariantBar.js";
import {
  closeMetricsPanel,
  isMetricsPanelOpen,
  openMetricsPanel,
  updateMetricsPanelButton,
} from "./metricsPanel.js";
import { appState } from "../state.js";
import {
  getBatchProvider,
  refreshProviderUi,
} from "./providerSelect.js";



let pollTimer = null;

let onSelectRun = null;

/** @type {Record<string, Record<string, object>>} */
let nextLotByProvider = { gemini: {}, local: {} };



function getBatchN() {

  const radio = document.querySelector('input[name="batch_n"]:checked');

  return radio ? parseInt(radio.value, 10) : 3;

}






function updateNextLotHint() {
  /* batch-next-lot-hint retirado de la HMI; noop por compatibilidad con listeners legacy */
}

window.updateBatchLotHint = updateNextLotHint;



async function loadExperimentsCatalog() {

  try {

    const data = typeof window.reloadExperimentsCatalog === "function"

      ? await window.reloadExperimentsCatalog()

      : null;

    if (data) {
      applyNextLotCatalog(data);
    }

    updateNextLotHint();

  } catch {

    /* ignore */

  }

}



function applyNextLotCatalog(data) {
  const byProv = data?.next_lot_by_provider;
  if (byProv && typeof byProv === "object") {
    nextLotByProvider = {
      gemini: byProv.gemini || {},
      local: byProv.local || {},
    };
  } else {
    const legacy = data?.next_lot || window.__nextLotByN || {};
    nextLotByProvider = { gemini: legacy, local: {} };
  }
  window.__nextLotByProvider = nextLotByProvider;
}

window.onExperimentsCatalogUpdated = function (data) {
  applyNextLotCatalog(data);
  updateNextLotHint();
};



async function fetchCatalog() {

  const res = await fetch("/batch/evaluate/catalog");

  if (!res.ok) throw new Error("No se pudo leer el catálogo (" + res.status + ")");

  return res.json();

}



async function fetchStatus() {

  const res = await fetch("/batch/evaluate/status");

  if (!res.ok) throw new Error("Estado batch (" + res.status + ")");

  return res.json();

}



function shouldSkipBatchPanel() {
  return !isBatchExperimentId(getSelectedExperiment());
}

async function fetchResults() {
  if (shouldSkipBatchPanel()) {
    return { experiment_id: "manual", items: [], summary: null, source: "manual" };
  }

  const eid = getSelectedExperiment();

  const cat = document.getElementById("batch-filter-category")?.value || "";

  const match = document.getElementById("batch-filter-match")?.value || "";

  const params = new URLSearchParams({ experiment_id: eid });
  const variant = getActiveLotVariant();
  if (variant && variant !== VARIANT_BASELINE) params.set("variant", variant);

  if (cat) params.set("category", cat);

  if (match) params.set("match", match);

  const res = await fetch("/batch/evaluate/results?" + params.toString());

  if (!res.ok) throw new Error("Resultados batch (" + res.status + ")");

  return res.json();

}



async function fetchSummaryForVariant(variant) {
  if (shouldSkipBatchPanel()) {
    return { experiment_id: "manual", summary: null, status: "idle" };
  }
  const eid = getSelectedExperiment();
  const params = new URLSearchParams({ experiment_id: eid });
  if (variant && variant !== VARIANT_BASELINE) params.set("variant", variant);
  const res = await fetch("/batch/evaluate/summary?" + params.toString());
  if (!res.ok) throw new Error("Resumen batch (" + res.status + ")");
  return res.json();
}

async function fetchSummary() {
  return fetchSummaryForVariant(getActiveLotVariant());
}



function stopPolling() {

  if (pollTimer) {

    clearInterval(pollTimer);

    pollTimer = null;

  }

}



function startPolling() {

  stopPolling();

  pollTimer = setInterval(async () => {

    try {

      let status = await fetchStatus();

      if (status.status === "running" && isBatchExperimentId(getSelectedExperiment())) {
        try {
          const summary = await fetchSummary();
          if (["completed", "cancelled", "error"].includes(summary.status)) {
            status = { ...status, status: summary.status, summary: summary.summary };
            await fetch("/batch/evaluate/reset", { method: "POST" });
          }
        } catch {
          /* ignore */
        }
      }

      renderBatchSidebarStatus(status);

      if (status.status === "running" && isBatchExperimentId(getSelectedExperiment())) {
        if (isMetricsPanelOpen()) openMetricsPanel();

        const pollData = await fetchResults();
        syncVariantPicker(pollData);
        renderBatchPanel(pollData, onSelectRun, getSelectedExperiment());

      }

      if (["completed", "cancelled", "error"].includes(status.status)) {

        stopPolling();

        const data = await fetchResults();

        const summary = await fetchSummary();

        syncVariantPicker(data);
        renderBatchPanel(
          { ...data, summary: summary.summary || data.summary },
          onSelectRun,
          getSelectedExperiment()
        );

        renderBatchSidebarStatus(status);

        await loadExperimentsCatalog();

        if (typeof window.loadHistory === "function") window.loadHistory();

      }

    } catch (err) {

      renderBatchSidebarStatus({ status: "error", last_error: err.message });

    }

  }, 2000);

}



function parseLotNFromExperimentId(experimentId) {
  const m = /^n(\d+)_(?:local_)?lot_/i.exec(experimentId || "");
  return m ? parseInt(m[1], 10) : null;
}

function syncBatchNFromExperiment(experimentId) {
  const lotN = parseLotNFromExperimentId(experimentId);
  if (!lotN) return;
  const radio = document.querySelector(
    'input[name="batch_n"][value="' + String(lotN) + '"]'
  );
  if (radio) {
    radio.checked = true;
  }
}

async function loadDualVariantContext(data) {
  const available = data?.variants_available || [VARIANT_BASELINE];
  if (!available.includes(VARIANT_WINDOWS)) {
    return { baselineSummary: data?.summary, windowsSummary: null, comparison: data?.variant_comparison };
  }
  try {
    const eid = getSelectedExperiment();
    const [basePack, winPack] = await Promise.all([
      fetchSummaryForVariant(VARIANT_BASELINE),
      fetchSummaryForVariant(VARIANT_WINDOWS),
    ]);
    const winResults = await fetch(
      "/batch/evaluate/results?" +
        new URLSearchParams({
          experiment_id: eid,
          variant: VARIANT_WINDOWS,
        }).toString()
    ).then((r) => (r.ok ? r.json() : null));
    return {
      baselineSummary: basePack?.summary || data?.summary,
      windowsSummary: winPack?.summary || null,
      comparison: winResults?.variant_comparison || data?.variant_comparison,
    };
  } catch {
    return {
      baselineSummary: data?.summary,
      windowsSummary: null,
      comparison: data?.variant_comparison,
    };
  }
}

async function refreshResults() {
  if (shouldSkipBatchPanel()) {
    closeMetricsPanel();
    return;
  }

  try {
    const data = await fetchResults();
    const summary = await fetchSummary();
    const dual = await loadDualVariantContext({
      ...data,
      summary: summary.summary || data.summary,
    });
    syncVariantPicker({ ...data, dual_variant: dual, summary: summary.summary || data.summary });
    renderBatchPanel(
      {
        ...data,
        summary: summary.summary || data.summary,
        dual_variant: dual,
      },
      onSelectRun,
      getSelectedExperiment()
    );
    if (isMetricsPanelOpen()) {
      openMetricsPanel();
    }
    updateMetricsPanelButton();
  } catch (err) {
    renderBatchSidebarStatus({ status: "error", last_error: err.message });
  }
}



window.refreshBatchResults = refreshResults;

function syncVariantPicker(data) {
  const select = document.getElementById("batch-variant-select");
  const available = data?.variants_available || [VARIANT_BASELINE];
  appState.variantsAvailable = available;
  if (select) {
    const opts = available.map((id) => {
      const label = id === VARIANT_WINDOWS ? "Ventanas ópticas" : "Original";
      return '<option value="' + id + '">' + label + "</option>";
    });
    select.innerHTML = opts.join("");
  }
  const current = getActiveLotVariant();
  if (!available.includes(current)) {
    setActiveLotVariant(VARIANT_BASELINE);
  } else {
    setActiveLotVariant(current);
  }
  updateBatchPanelVariantToolbar(data);
}

export function initBatch(selectRunCallback) {

  onSelectRun = selectRunCallback;



  loadExperimentsCatalog();
  if (window.__nextLotByProvider) {
    applyNextLotCatalog({ next_lot_by_provider: window.__nextLotByProvider });
    updateNextLotHint();
  }



  document.getElementById("batch-show-panel-btn")?.addEventListener("click", async () => {
    if (!isBatchExperimentId(getSelectedExperiment())) return;
    if (isMetricsPanelOpen()) return;
    openMetricsPanel();
    await refreshResults();
  });

  document.getElementById("batch-panel-close")?.addEventListener("click", () => {
    closeMetricsPanel();
  });

  document.getElementById("batch-refresh-results")?.addEventListener("click", refreshResults);

  document.getElementById("batch-filter-category")?.addEventListener("change", refreshResults);

  document.getElementById("batch-filter-match")?.addEventListener("change", refreshResults);

  bindLotVariantBar(refreshResults);

  document.querySelectorAll('input[name="batch_n"]').forEach((el) => {

    el.addEventListener("change", updateNextLotHint);

  });



  fetchStatus().then(async (status) => {
    if (status.status === "running" && isBatchExperimentId(getSelectedExperiment())) {
      try {
        const summary = await fetchSummary();
        if (["completed", "cancelled", "error"].includes(summary.status)) {
          status = { ...status, status: summary.status };
          await fetch("/batch/evaluate/reset", { method: "POST" });
        }
      } catch {
        /* ignore */
      }
    }

    renderBatchSidebarStatus(status);

    if (status.status === "running") {
      startPolling();
    } else if (isMetricsPanelOpen() && ["completed", "cancelled", "error"].includes(status.status)) {
      refreshResults().catch(() => {});
    }

  }).catch(() => {});

  refreshProviderUi();
  updateMetricsPanelButton();
}


