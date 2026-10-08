/** Selector de versión de lote dentro del panel de métricas. */

import { getSelectedExperiment, isBatchExperimentId } from "./traceHistory.js";
import {
  VARIANT_BASELINE,
  VARIANT_WINDOWS,
  getActiveLotVariant,
  setActiveLotVariant,
} from "./frameStrategy.js";
import { appState } from "../state.js";
import { isMetricsPanelOpen } from "./metricsPanel.js";

function isGeminiLot(eid) {
  return /^n[369]_lot_\d+$/i.test(eid || "");
}

function formatAccuracyPct(value) {
  if (value == null || value === "") return "—";
  const num = Number(value);
  return Number.isFinite(num) ? num + "%" : String(value);
}

export function updateBatchPanelVariantToolbar(data) {
  const toolbar = document.getElementById("batch-panel-variant-toolbar");
  const hint = document.getElementById("batch-panel-variant-hint");
  const windowsRadio = document.getElementById("lot-variant-windows");
  const baselineRadio = document.getElementById("lot-variant-baseline");
  const versionWrap = document.getElementById("batch-panel-variant-switch");
  if (!toolbar) return;

  const eid = getSelectedExperiment();
  const panelOpen = isMetricsPanelOpen();
  if (!panelOpen || !isBatchExperimentId(eid)) {
    toolbar.hidden = true;
    return;
  }

  toolbar.hidden = false;
  const available = data?.variants_available || appState.variantsAvailable || [VARIANT_BASELINE];
  appState.variantsAvailable = available;
  const hasWindows = available.includes(VARIANT_WINDOWS) && isGeminiLot(eid);
  const dual = data?.dual_variant;
  const cmp = dual?.comparison || data?.variant_comparison;
  const manifest = cmp?.manifest;
  const baseAcc =
    manifest?.baseline_accuracy_pct ??
    dual?.baselineSummary?.accuracy_pct ??
    data?.summary?.accuracy_pct;
  const winAcc =
    manifest?.variant_accuracy_pct ??
    dual?.windowsSummary?.accuracy_pct;

  if (versionWrap) versionWrap.hidden = false;
  if (windowsRadio) {
    windowsRadio.disabled = !hasWindows;
    if (!hasWindows && getActiveLotVariant() === VARIANT_WINDOWS) {
      setActiveLotVariant(VARIANT_BASELINE);
    }
  }

  const active = getActiveLotVariant();
  if (baselineRadio) baselineRadio.checked = active === VARIANT_BASELINE;
  if (windowsRadio) windowsRadio.checked = active === VARIANT_WINDOWS;

  if (hint) {
    if (!hasWindows) {
      hint.textContent =
        "Versión original del lote. No hay reanálisis con ventanas ópticas guardado para este lote.";
    } else if (active === VARIANT_WINDOWS) {
      hint.innerHTML =
        "Mostrando <strong>ventanas ópticas</strong> · Precisión " +
        formatAccuracyPct(winAcc) +
        (baseAcc != null ? " (original " + formatAccuracyPct(baseAcc) + ")" : "") +
        (manifest?.overlay_count || cmp?.reanalyzed_count
          ? " · " + (manifest?.overlay_count || cmp?.reanalyzed_count) + " clips reanalizados"
          : "");
    } else if (baseAcc != null && winAcc != null) {
      const delta = Number(winAcc) - Number(baseAcc);
      const deltaLabel =
        delta > 0
          ? ' <span class="optical-delta optical-delta--up">+' + delta.toFixed(1) + " pp</span>"
          : delta < 0
            ? ' <span class="optical-delta optical-delta--down">' + delta.toFixed(1) + " pp</span>"
            : "";
      hint.innerHTML =
        "Comparación disponible: original <strong>" +
        formatAccuracyPct(baseAcc) +
        "</strong> → ventanas ópticas <strong>" +
        formatAccuracyPct(winAcc) +
        "</strong>" +
        deltaLabel +
        ". Usa el selector para cambiar la tabla y los KPIs.";
    } else {
      hint.textContent =
        "Cambia a «Ventanas ópticas» para ver la versión reanalizada del lote.";
    }
  }
}

export function bindLotVariantBar(onVariantChange) {
  document.querySelectorAll('input[name="lot_variant"]').forEach((el) => {
    el.addEventListener("change", async () => {
      if (!el.checked || !isMetricsPanelOpen()) return;
      setActiveLotVariant(el.value);
      if (typeof onVariantChange === "function") {
        await onVariantChange();
      }
    });
  });
}
