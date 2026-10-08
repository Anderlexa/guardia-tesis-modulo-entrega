/**
 * Guardia TIC — Consola del operador (dashboard)
 * Entry point ES module.
 */

import { buildViewModel, buildReopenedViewModel } from "./adapters/viewModel.js";
import { patchOperatorValidation } from "./components/api.js";
import {
  appState,
  loadValidation,
  clearValidation,
} from "./state.js";
import { initTabs, switchTab } from "./components/tabs.js";
import { initBatch } from "./components/batch.js";
import {
  initHistory,
  loadHistory,
  scheduleLoadHistory,
  fetchRun,
} from "./components/history.js";
import {
  initTraceHistory,
  loadTraceHistory,
  scheduleLoadTraceHistory,
  rebuildHistoryForProvider,
  enterTraceView,
} from "./components/traceHistory.js";
import { initHealth } from "./components/health.js?v=20260711b";
import { initProviderSelect, applyOperatorNDefaults, getSelectedProvider, refreshProviderUi } from "./components/providerSelect.js?v=20260711f";
import { initAiDocModal } from "./components/aiDocModal.js";
import { initModeSwitch, getHmiView } from "./components/modeSwitch.js";
import { TRACE_CASE_TABS } from "./components/viewTabs.js";
import { closeMetricsPanel } from "./components/metricsPanel.js";
import { loadHomeView } from "./components/homeView.js";
import { initGlobalResultsView, loadGlobalResultsView } from "./components/globalResultsView.js";
import { loadHumanEvalDashboard, unloadHumanEvalDashboard } from "./components/humanEvalDashboard.js";
import { renderEventHeader, initEventActions, updateOperatorSystemState, resetClipIncidentBar } from "./render/eventHeader.js";
import { renderOperatorTechCollapse } from "./render/operatorTechCollapse.js?v=20260711d";
import { renderSummaryPanel } from "./render/summaryPanel.js";
import {
  renderEvidencePanel,
  refreshHighlights,
  initFlowClose,
  setHighlightCallback,
} from "./render/evidencePanel.js";
import { renderNarrativePanel } from "./render/narrativePanel.js";
import { renderClipWorkspace, initClipView, refreshClipHighlights, clearClipWorkspace } from "./render/clipView.js?v=20260711d";
import { renderPerformancePanel } from "./render/performancePanel.js";
import { renderTechnicalPanel } from "./render/technicalPanel.js";
import { getManualSelectionStrategy } from "./components/frameStrategy.js";
import {
  clearCaseContext,
  setCaseContext,
} from "./components/variantCase.js";

function isClipView() {
  return getHmiView() === "clip";
}

function vmForView(view) {
  if (getHmiView() !== view) return null;
  if (view === "clip" || view === "trace") {
    return appState.currentVm;
  }
  return null;
}

function syncTraceCaseChrome(preferredTab = "resumen") {
  if (getHmiView() !== "trace") return;
  const allowed = new Set(TRACE_CASE_TABS);
  document.querySelectorAll(".tab-nav__btn").forEach((btn) => {
    const tab = btn.dataset.tab;
    if (!tab) return;
    btn.hidden = !allowed.has(tab);
  });
  document.querySelectorAll(".tab-panel").forEach((panel) => {
    const tab = panel.id.replace("tab-panel-", "");
    if (!allowed.has(tab)) {
      panel.classList.remove("is-active");
      panel.setAttribute("hidden", "");
    }
  });
  if (preferredTab) switchTab(preferredTab);
}

function syncCasePresentation(vm, preferredTab = "resumen") {
  renderAll(vm);
  if (getHmiView() === "trace") {
    syncTraceCaseChrome(preferredTab);
  } else if (!isClipView() && preferredTab) {
    switchTab(preferredTab);
  }
}

function renderClipIncident(vm) {
  renderEventHeader(vm);
  renderClipWorkspace(vm);
  refreshClipHighlights();
}

function renderLegacyIncident(vm) {
  try { renderEventHeader(vm); } catch (err) { console.error("eventHeader", err); }
  try { renderSummaryPanel(vm); } catch (err) { console.error("summaryPanel", err); }
  try { renderEvidencePanel(vm); } catch (err) { console.error("evidencePanel", err); }
  try { renderNarrativePanel(vm); } catch (err) { console.error("narrativePanel", err); }
  try { renderPerformancePanel(vm, appState.historyRuns); } catch (err) { console.error("performancePanel", err); }
  try { renderTechnicalPanel(vm); } catch (err) { console.error("technicalPanel", err); }
  try { renderOperatorTechCollapse(vm); } catch (err) { console.error("operatorTechCollapse", err); }
  try { refreshHighlights(vm); } catch (err) { console.error("refreshHighlights", err); }
}

function renderAll(vm) {
  const view = getHmiView();
  if (view === "home" || view === "human") return;

  if (view === "clip") {
    renderClipIncident(vm);
    return;
  }

  if (view === "trace") {
    renderLegacyIncident(vm);
  }
}

function setLoading(clipId) {
  const vm = buildViewModel({
    success: true,
    pipeline_summary: clipId ? { clip_id: clipId } : null,
  }, { loading: true });
  vm.statusState = "loading";
  vm.statusLabel = "Procesando";
  vm.category = "Analizando clip…";
  vm.eventSummary = "Extracción, flujo óptico, collage y modelo IA en curso.";
  appState.currentVm = vm;
  appState.incidentView = getHmiView();
  renderAll(vm);
}

async function handleProcessSubmit(event) {
  event.preventDefault();
  const clipInput = document.getElementById("clip-input");
  const submitBtn = document.getElementById("submit-btn");
  const chosenN = document.querySelector('input[name="n"]:checked');

  if (!clipInput?.files?.length) {
    renderEventHeader(buildViewModel(null));
    return;
  }
  if (!chosenN) return;

  const provider = getSelectedProvider();
  const fd = new FormData();
  fd.append("clip", clipInput.files[0]);
  fd.append("n", chosenN.value);
  fd.append("provider", provider);
  fd.append("selection_strategy", getManualSelectionStrategy());

  clearCaseContext();
  submitBtn?.classList.add("is-loading");
  if (submitBtn) submitBtn.disabled = true;
  setLoading(null);
  if (!isClipView()) switchTab("resumen");

  try {
    const res = await fetch("/process-clip", { method: "POST", body: fd });
    const payload = await res.json();
    const clipId = payload.pipeline_summary?.clip_id;
    const vm = buildViewModel(payload, {
      validation: payload.operator_validation?.status || loadValidation(clipId),
    });
    if (clipId && payload.operator_validation?.status !== "pending") {
      clearValidation(clipId);
    }
    appState.currentVm = vm;
    appState.incidentView = "clip";
    appState.selectedClipId = clipId;
    appState.highlightFrame = vm?.triggerFrameIndex ?? null;
    appState.highlightEvidence = null;
    renderAll(vm);
    await loadHistory();
  } catch (err) {
    const vm = buildViewModel({
      success: false,
      error: { message: "Fallo de red: " + err.message, code: "network_error", detail: err.message, ui_state: "error" },
    });
    appState.currentVm = vm;
    renderAll(vm);
  } finally {
    submitBtn?.classList.remove("is-loading");
    if (submitBtn) submitBtn.disabled = false;
  }
}

async function handleSelectRun(clipId, context) {
  if (!clipId) return;
  if (getHmiView() === "trace") closeMetricsPanel();
  appState.selectedClipId = clipId;
  appState.incidentView = getHmiView();
  appState.highlightFrame = null;
  appState.highlightEvidence = null;

  const experimentId = context?.experimentId;
  const validExperimentId =
    experimentId && experimentId !== "manual" && experimentId !== "all"
      ? experimentId
      : null;

  setCaseContext({
    experimentId: validExperimentId,
    videoFilename: context?.videoFilename || null,
    baselineClipId: context?.baselineClipId || clipId,
  });

  setLoading(clipId);

  try {
    const data = await fetchRun(clipId);
    let validation = data.operator_validation?.status || loadValidation(clipId);
    const localOnly = loadValidation(clipId);
    if (validation === "pending" && localOnly !== "pending") {
      try {
        await patchOperatorValidation(clipId, localOnly, "migrate_local");
        validation = localOnly;
        clearValidation(clipId);
        data.operator_validation = { status: localOnly };
      } catch (_) { /* conservar local hasta próximo intento */ }
    }
    const vm = buildReopenedViewModel(data, validation);
    appState.currentVm = vm;
    appState.highlightFrame = vm.triggerFrameIndex ?? null;
    appState.incidentView = getHmiView();
    syncCasePresentation(vm, "resumen");
  } catch (err) {
    const vm = buildViewModel({
      success: false,
      error: { message: err.message, code: "run_load_error", detail: err.message, ui_state: "error" },
      clip_id: clipId,
    });
    appState.currentVm = vm;
    renderAll(vm);
  }
}

async function handleOperatorAction(action) {
  const vm = appState.currentVm;
  if (!vm?.clipId) return;

  if (action === "export") {
    const blob = new Blob([JSON.stringify({
      clip_id: vm.clipId,
      model_output: vm.modelOutput,
      pipeline_summary: vm.pipelineSummary,
      processing_timings_sec: vm.processingTimingsSec,
      validation: vm.validation,
    }, null, 2)], { type: "application/json" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = vm.clipId + "_export.json";
    a.click();
    URL.revokeObjectURL(a.href);
    return;
  }

  const map = {
    confirm: "confirmed",
    false_alarm: "false_alarm",
    escalate: "confirmed",
    mute: "ambiguous",
  };
  const validation = map[action];
  if (!validation) return;

  try {
    const result = await patchOperatorValidation(vm.clipId, validation, action);
    vm.validation = result.operator_validation?.status || validation;
    vm.operatorValidation = result.operator_validation;
    clearValidation(vm.clipId);
  } catch (err) {
    vm.validation = validation;
    alert("No se pudo guardar en servidor: " + err.message);
  }

  appState.currentVm = vm;
  renderAll(vm);
  renderPerformancePanel(vm, appState.historyRuns);
  loadHistory();
}

function purgeIncidentForViewChange(view, prevView) {
  if (prevView === "clip" && view !== "clip") {
    clearClipWorkspace();
    resetClipIncidentBar();
  }
  if (prevView === "trace" && view !== "trace") {
    renderLegacyIncident(null);
  }
}

function bootstrap() {
  initClipView();
  initTabs();
  initHistory(handleSelectRun);
  initTraceHistory(handleSelectRun);
  initBatch(handleSelectRun);
  initAiDocModal();
  initHealth();
  initGlobalResultsView();
  initProviderSelect({
    onChange: () => {
      if (getHmiView() === "trace") {
        rebuildHistoryForProvider();
      } else {
        scheduleLoadHistory(0);
      }
      if (typeof window.updateBatchLotHint === "function") window.updateBatchLotHint();
    },
  });
  window.loadHistory = loadHistory;
  window.loadTraceHistory = loadTraceHistory;

  initModeSwitch((view, prevView) => {
    const prev = prevView || view;
    refreshProviderUi();
    purgeIncidentForViewChange(view, prev);

    if (view === "home") loadHomeView();
    if (view === "results") loadGlobalResultsView();
    if (view === "human") loadHumanEvalDashboard(true);
    if (view !== "human") unloadHumanEvalDashboard();
    if (view === "clip") {
      initClipView();
      scheduleLoadHistory(0);
      renderAll(vmForView("clip"));
      return;
    }
    if (view === "trace") {
      enterTraceView();
      if (typeof window.reloadExperimentsCatalog === "function") {
        window.reloadExperimentsCatalog().finally(() => {
          rebuildHistoryForProvider();
          renderAll(vmForView("trace"));
        });
      } else {
        rebuildHistoryForProvider();
        renderAll(vmForView("trace"));
      }
      return;
    }
  });
  initFlowClose();
  initEventActions(handleOperatorAction);

  setHighlightCallback(() => {
    if (!appState.currentVm) return;
    if (isClipView()) refreshClipHighlights();
    else refreshHighlights(appState.currentVm);
  });

  document.getElementById("process-form")?.addEventListener("submit", handleProcessSubmit);
  applyOperatorNDefaults(getSelectedProvider());
  syncCasePresentation(vmForView(getHmiView()), getHmiView() === "trace" ? "resumen" : null);
  fetch("/experiments")
    .then((r) => (r.ok ? r.json() : null))
    .then((data) => {
      if (data && typeof window.applyExperimentsCatalog === "function") {
        window.applyExperimentsCatalog(data);
      }
      if (data?.next_lot_by_provider) {
        window.__nextLotByProvider = data.next_lot_by_provider;
      } else if (data?.next_lot) {
        window.__nextLotByN = data.next_lot;
      }
    })
    .catch(() => {})
    .finally(() => {
      if (getHmiView() === "trace") {
        rebuildHistoryForProvider();
      } else {
        loadHistory();
      }
    });

  if (getHmiView() === "human") loadHumanEvalDashboard(true);
}

bootstrap();
