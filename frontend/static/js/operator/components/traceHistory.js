/** Historial y explorador — vista Trazabilidad únicamente. */

import { formatDate, shortClipId } from "../utils/format.js";
import { applyProviderTag, applyValidationChip, PROVIDER_META } from "../utils/badges.js";
import { appState } from "../state.js";
import { closeMetricsPanel, isMetricsPanelOpen, updateMetricsPanelButton } from "./metricsPanel.js";
import { defaultNForProvider, getBatchProvider } from "./providerSelect.js";

let selectedButton = null;
let onSelectRun = null;
let catalogExperiments = [];
let lastTraceProvider = null;
let historyLoadSeq = 0;
let historyDebounceTimer = null;
let historyAbort = null;

const HISTORY_LIMIT = 300;
const HISTORY_DEBOUNCE_MS = 220;
const HISTORY_CACHE_MAX = 12;

let traceHistoryCache = new Map();

export function initTraceHistory(onSelect) {
  onSelectRun = onSelect;
  document.getElementById("trace-history-refresh")?.addEventListener("click", () => scheduleLoadTraceHistory(0));
  document.getElementById("trace-history-list")?.addEventListener("keydown", handleKeydown);
  document.querySelectorAll(".trace-n-radio").forEach((el) => {
    el.addEventListener("change", onTraceNChange);
  });
  document.querySelectorAll('input[name="history-scope"]').forEach((el) => {
    el.addEventListener("change", onTraceScopeChange);
  });
  document.getElementById("history-trace-category")?.addEventListener("change", () => scheduleLoadTraceHistory());
  document.getElementById("history-match-filter")?.addEventListener("change", () => scheduleLoadTraceHistory());
  updateMetricsPanelButton();
}

window.applyExperimentsCatalog = function (data) {
  catalogExperiments = data.experiments || [];
  if (isTraceView()) rebuildHistoryForProvider();
};

window.reloadExperimentsCatalog = async function () {
  const res = await fetch("/experiments");
  if (!res.ok) return null;
  const data = await res.json();
  window.applyExperimentsCatalog(data);
  if (data?.next_lot_by_provider) window.__nextLotByProvider = data.next_lot_by_provider;
  if (data?.next_lot) window.__nextLotByN = data.next_lot;
  if (typeof window.onExperimentsCatalogUpdated === "function") {
    window.onExperimentsCatalogUpdated(data);
  }
  return data;
};

export function rebuildHistoryForProvider() {
  if (!isTraceView()) return;
  closeMetricsPanel();
  const provider = getBatchProvider();
  if (provider !== lastTraceProvider) {
    syncTraceNForProvider(provider);
    invalidateTraceHistoryCache();
    lastTraceProvider = provider;
  }
  syncTraceNRadiosFromSelect();
  if (getTraceScope() === "lots") primeTraceLotPicker();
  updateTraceScopeUi();
  syncHistoryFiltersForExperiment(getSelectedExperiment());
  updateMetricsPanelButton();
  scheduleLoadTraceHistory(0);
}

window.rebuildHistoryForProvider = rebuildHistoryForProvider;

export function scheduleLoadTraceHistory(delayMs = HISTORY_DEBOUNCE_MS) {
  if (historyDebounceTimer) clearTimeout(historyDebounceTimer);
  historyDebounceTimer = setTimeout(() => {
    historyDebounceTimer = null;
    loadTraceHistory().catch(() => {});
  }, delayMs);
}

export async function loadTraceHistory() {
  if (!isTraceView()) return [];
  const seq = ++historyLoadSeq;
  if (historyAbort) historyAbort.abort();
  historyAbort = new AbortController();
  const signal = historyAbort.signal;

  const provider = getBatchProvider();
  let experimentId = getSelectedExperiment();
  if (!experimentId || experimentId === "manual") experimentId = "manual";

  const matchFilter = document.getElementById("history-match-filter")?.value || "";
  const nFilter = String(getSelectedN());
  const categoryFilter = document.getElementById("history-trace-category")?.value || "";
  const list = document.getElementById("trace-history-list");
  const countEl = document.getElementById("trace-history-count");
  const contextEl = document.getElementById("history-context");
  const statusEl = document.getElementById("trace-history-status");
  const scope = getTraceScope();
  const ctxLabel = traceScopeLabel(scope);
  const nPart = nFilter ? " · N=" + nFilter : "";

  if (contextEl) {
    contextEl.textContent =
      (PROVIDER_META[provider]?.name || provider) + " · " + ctxLabel + nPart;
  }
  if (countEl) countEl.textContent = "Cargando…";
  if (statusEl) {
    statusEl.hidden = true;
    statusEl.textContent = "";
  }
  if (list) {
    list.innerHTML = '<li class="history__skeleton" aria-hidden="true"></li>'.repeat(3);
  }

  try {
    const params = new URLSearchParams({
      limit: String(HISTORY_LIMIT),
      provider,
      experiment_id: experimentId,
    });
    if (matchFilter) params.set("match", matchFilter);
    if (nFilter) params.set("n_frames", nFilter);
    if (categoryFilter) params.set("ground_truth_category", categoryFilter);

    const cacheKey = params.toString();
    const cached = readTraceHistoryCache(cacheKey);
    if (cached) {
      if (seq !== historyLoadSeq) return [];
      renderTraceHistoryList(cached, { list, countEl, statusEl, ctxLabel, provider });
      return cached;
    }

    const res = await fetch("/runs?" + params.toString(), { signal });
    if (seq !== historyLoadSeq) return [];

    if (!res.ok) {
      if (list) list.innerHTML = "";
      if (countEl) countEl.textContent = "—";
      if (statusEl) {
        statusEl.hidden = false;
        statusEl.textContent = "Error al cargar (" + res.status + ").";
      }
      appState.historyRuns = [];
      return [];
    }

    const data = await res.json();
    const runs = data?.runs || [];
    if (seq !== historyLoadSeq) return [];

    writeTraceHistoryCache(cacheKey, runs);
    renderTraceHistoryList(runs, { list, countEl, statusEl, ctxLabel, provider });
    return runs;
  } catch (err) {
    if (err.name === "AbortError") return [];
    if (seq !== historyLoadSeq) return [];
    if (list) list.innerHTML = "";
    if (countEl) countEl.textContent = "—";
    if (statusEl) {
      statusEl.hidden = false;
      statusEl.textContent = "Error de red: " + err.message;
    }
    appState.historyRuns = [];
    return [];
  }
}

export function getSelectedExperiment() {
  const scope = getTraceScope();
  if (scope === "individual") return "manual";
  if (scope === "all") return "all";
  const lotSel = document.getElementById("history-lot-select");
  const val = lotSel?.value || "";
  if (val && val !== "manual") return val;
  const activeChip = document.querySelector(".history-lot-chip.is-active");
  if (activeChip?.dataset?.eid) return activeChip.dataset.eid;
  return "manual";
}

export function isBatchExperimentId(experimentId) {
  const eid = (experimentId ?? getSelectedExperiment() ?? "").trim();
  if (!eid || eid === "manual") return false;
  const exp = catalogExperiments.find((e) => e.experiment_id === eid);
  if (exp?.role === "lot") return true;
  if (exp?.role === "reference") return true;
  return /^n[369]_lot_\d+$/i.test(eid) || /^n[369]_local_lot_\d+$/i.test(eid);
}


export function syncHistoryFiltersForExperiment(experimentId) {
  const exp = catalogExperiments.find((e) => e.experiment_id === experimentId);
  const nSel = document.getElementById("history-n-select");
  const lotSel = document.getElementById("history-lot-select");
  if (exp && nSel && String(exp.n_frames) !== nSel.value) {
    nSel.value = String(exp.n_frames);
    rebuildLotSelectForN(exp.n_frames);
  }
  if (lotSel && experimentId && experimentId !== "manual" && experimentId !== "all") {
    lotSel.value = experimentId;
  }
}

function isTraceView() {
  return document.body?.dataset?.hmiView === "trace";
}

function getTraceScope() {
  const el = document.querySelector('input[name="history-scope"]:checked');
  return el?.value || "lots";
}

function getSelectedN() {
  const sel = document.getElementById("history-n-select");
  return sel ? parseInt(sel.value, 10) : 9;
}

function syncTraceNForProvider(provider) {
  setTraceN(defaultNForProvider(provider || getBatchProvider()));
}

function setTraceN(n) {
  const nSel = document.getElementById("history-n-select");
  if (nSel) nSel.value = String(n);
  syncTraceNRadiosFromSelect();
}

function syncTraceNRadiosFromSelect() {
  const n = String(getSelectedN());
  document.querySelectorAll(".trace-n-radio").forEach((el) => {
    el.checked = el.dataset.n === n;
  });
}

function primeTraceLotPicker() {
  if (!catalogExperiments.length) return;
  rebuildLotSelectForN(getSelectedN());
}

function experimentProvider(exp) {
  if (!exp) return "gemini";
  if (exp.model_provider === "local" || exp.model_provider === "gemini") return exp.model_provider;
  const eid = exp.experiment_id || "";
  if (eid.includes("_local_lot_")) return "local";
  return "gemini";
}

function experimentsForN(n, provider) {
  const prov = provider || getBatchProvider();
  const nNum = Number(n);
  return catalogExperiments.filter((e) => {
    if (Number(e.n_frames) !== nNum) return false;
    if (e.role === "reference") return prov === "gemini";
    if (e.role === "lot") return experimentProvider(e) === prov;
    return false;
  });
}

function renderTraceLotPicker(n, items, selectedEid) {
  const picker = document.getElementById("history-lot-picker");
  const countEl = document.getElementById("history-lot-picker-count");
  const lotSel = document.getElementById("history-lot-select");
  if (!picker || !lotSel) return;

  const refs = items.filter((e) => e.role === "reference");
  const lots = items.filter((e) => e.role === "lot");
  let html = "";

  refs.forEach((e) => {
    const acc = e.accuracy_pct != null ? e.accuracy_pct + "%" : "—";
    const active = e.experiment_id === selectedEid ? " is-active" : "";
    html +=
      '<button type="button" class="history-lot-chip history-lot-chip--ref' + active + '" data-eid="' +
      e.experiment_id + '" role="option" aria-selected="' + (active ? "true" : "false") + '">' +
      '<span class="history-lot-chip__title">Referencia N=' + e.n_frames + "</span>" +
      '<span class="history-lot-chip__meta">' + acc + " · Gemini</span></button>";
  });
  lots.forEach((e) => {
    const num = e.lot_number || "?";
    const acc = e.accuracy_pct != null ? e.accuracy_pct + "%" : "—";
    const tag = experimentProvider(e) === "local" ? "IA local" : "Gemini";
    const active = e.experiment_id === selectedEid ? " is-active" : "";
    html +=
      '<button type="button" class="history-lot-chip' + active + '" data-eid="' + e.experiment_id +
      '" role="option" aria-selected="' + (active ? "true" : "false") + '">' +
      '<span class="history-lot-chip__title">Lote ' + num + " · N=" + e.n_frames + "</span>" +
      '<span class="history-lot-chip__meta">' + tag + " · " + acc + "</span></button>";
  });

  if (!refs.length && !lots.length) {
    html = '<p class="history-lot-picker__empty">Sin lotes para este motor y N.</p>';
  }

  picker.innerHTML = html;
  if (countEl) countEl.textContent = lots.length + " lotes";

  let optionsHtml = '<option value="manual">Análisis unitarios</option>';
  refs.forEach((e) => { optionsHtml += '<option value="' + e.experiment_id + '">' + e.experiment_id + "</option>"; });
  lots.forEach((e) => { optionsHtml += '<option value="' + e.experiment_id + '">' + e.experiment_id + "</option>"; });
  lotSel.innerHTML = optionsHtml;

  picker.querySelectorAll(".history-lot-chip").forEach((btn) => {
    btn.addEventListener("click", () => {
      const eid = btn.dataset.eid;
      if (!eid || lotSel.value === eid) return;
      lotSel.value = eid;
      onHistoryLotChange();
    });
  });
}

function rebuildLotSelectForN(n) {
  const lotSel = document.getElementById("history-lot-select");
  if (!lotSel) return;
  const prov = getBatchProvider();
  const prev = lotSel.value;
  const items = experimentsForN(n, prov);
  const refs = items.filter((e) => e.role === "reference");
  const lots = items.filter((e) => e.role === "lot");
  let next = prev;
  const valid = new Set(["manual", ...refs.map((e) => e.experiment_id), ...lots.map((e) => e.experiment_id)]);
  if (!valid.has(prev)) {
    if (lots.length) next = lots[lots.length - 1].experiment_id;
    else if (refs.length) next = refs[0].experiment_id;
    else next = "manual";
  }
  lotSel.value = next;
  renderTraceLotPicker(n, items, next);
  updateTraceScopeUi();
}

function updateTraceScopeUi() {
  const scope = getTraceScope();
  const lotWrap = document.getElementById("history-lot-picker-wrap");
  if (lotWrap) lotWrap.hidden = scope !== "lots";
  updateMetricsPanelButton();
}

function onTraceNChange() {
  const checked = document.querySelector(".trace-n-radio:checked");
  if (!checked) return;
  setTraceN(parseInt(checked.dataset.n, 10));
  closeMetricsPanel();
  invalidateTraceHistoryCache();
  rebuildLotSelectForN(getSelectedN());
  syncHistoryFiltersForExperiment(getSelectedExperiment());
  scheduleLoadTraceHistory(0);
  updateMetricsPanelButton();
}

function onTraceScopeChange() {
  closeMetricsPanel();
  invalidateTraceHistoryCache();
  updateTraceScopeUi();
  if (getTraceScope() === "lots") primeTraceLotPicker();
  scheduleLoadTraceHistory(0);
  updateMetricsPanelButton();
}

function onHistoryLotChange() {
  closeMetricsPanel();
  syncLotPickerActiveState();
  syncHistoryFiltersForExperiment(getSelectedExperiment());
  updateTraceScopeUi();
  scheduleLoadTraceHistory(HISTORY_DEBOUNCE_MS);
  updateMetricsPanelButton();
}

function renderTraceHistoryList(runs, { list, countEl, statusEl, ctxLabel, provider }) {
  appState.historyRuns = runs;
  appState.selectedExperiment = getSelectedExperiment();
  updateTraceScopeUi();

  if (list) list.innerHTML = "";
  if (countEl) {
    countEl.textContent = runs.length + (runs.length === 1 ? " caso" : " casos");
  }

  if (!runs.length) {
    if (statusEl) {
      statusEl.hidden = false;
      statusEl.textContent =
        "Sin casos para " + ctxLabel + " con " + (PROVIDER_META[provider]?.name || provider) + ".";
    }
    return;
  }

  if (statusEl) {
    statusEl.hidden = true;
    statusEl.textContent = "";
  }
  runs.forEach((run) => list?.appendChild(createItem(run)));
}

function readTraceHistoryCache(key) {
  const hit = traceHistoryCache.get(key);
  return hit?.runs || null;
}

function writeTraceHistoryCache(key, runs) {
  if (traceHistoryCache.size >= HISTORY_CACHE_MAX) {
    const oldest = traceHistoryCache.keys().next().value;
    traceHistoryCache.delete(oldest);
  }
  traceHistoryCache.set(key, { runs, at: Date.now() });
}

function invalidateTraceHistoryCache() {
  traceHistoryCache.clear();
}

function syncLotPickerActiveState() {
  const eid = getSelectedExperiment();
  document.querySelectorAll(".history-lot-chip").forEach((btn) => {
    const active = btn.dataset.eid === eid;
    btn.classList.toggle("is-active", active);
    btn.setAttribute("aria-selected", active ? "true" : "false");
  });
}

function refreshBatchPanelIfNeeded() {
  updateMetricsPanelButton();
  if (!isMetricsPanelOpen()) return;
  if (typeof window.refreshBatchResults === "function" && isBatchExperimentId(getSelectedExperiment())) {
    window.refreshBatchResults();
  }
}

function traceScopeLabel(scope) {
  if (scope === "individual") return "Análisis unitarios";
  if (scope === "all") return "Todos los orígenes";
  return experimentContextLabel(getSelectedExperiment());
}

function experimentContextLabel(experimentId) {
  if (experimentId === "manual") return "Análisis unitarios";
  const exp = catalogExperiments.find((e) => e.experiment_id === experimentId);
  if (!exp) return experimentId;
  const prov = experimentProvider(exp) === "local" ? " · IA local" : " · Gemini";
  if (exp.role === "reference") {
    return "Referencia N=" + exp.n_frames + (exp.accuracy_pct != null ? " · " + exp.accuracy_pct + "%" : "") + prov;
  }
  return "Lote " + (exp.lot_number || "?") + " · N=" + exp.n_frames + prov;
}

function createItem(run) {
  const li = document.createElement("li");
  li.className = "history__item";
  const btn = document.createElement("button");
  btn.type = "button";
  btn.className = "history__btn";
  btn.dataset.clipId = run.clip_id;
  btn.dataset.provider = run.model_provider || "unknown";
  btn.setAttribute("role", "option");

  const head = document.createElement("div");
  head.className = "history__head";
  const id = document.createElement("span");
  id.className = "history__id";
  id.textContent = shortClipId(run.clip_id);
  id.title = run.clip_id;
  const tag = document.createElement("span");
  tag.className = "provider-tag provider-tag--mini";
  applyProviderTag(tag, run.model_provider);
  const expTag = document.createElement("span");
  expTag.className = "chip chip--experiment-mini";
  const eid = run.experiment_id || "manual";
  if (eid === "manual") {
    expTag.textContent = "unitario";
    expTag.title = "Análisis unitario · " + (run.model_provider || "—");
  } else {
    expTag.textContent = experimentContextLabel(eid)
      .replace("Referencia ", "ref ")
      .replace(" · N=", "·")
      .replace(" · IA local", "·local")
      .replace(" · Gemini", "");
    expTag.title = eid;
  }
  head.appendChild(id);
  head.appendChild(tag);
  head.appendChild(expTag);

  const meta = document.createElement("span");
  meta.className = "history__meta";
  const matchIcon = run.category_match === true ? "✓" : run.category_match === false ? "✗" : "";
  meta.textContent = [
    formatDate(run.created_at),
    run.n_requested != null ? "N=" + run.n_requested : "",
    run.category || "",
    matchIcon,
  ].filter(Boolean).join(" · ");

  const foot = document.createElement("div");
  foot.className = "history__foot";
  const valChip = document.createElement("span");
  applyValidationChip(valChip, run.operator_validation?.status || "pending");
  valChip.classList.add("chip--validation-mini");
  foot.appendChild(valChip);

  btn.appendChild(head);
  btn.appendChild(meta);
  btn.appendChild(foot);
  btn.addEventListener("click", () => selectRun(btn, run));
  li.appendChild(btn);
  return li;
}

function selectRun(button, run) {
  const clipId = run?.clip_id;
  if (!clipId) return;
  if (selectedButton) {
    selectedButton.classList.remove("is-selected");
    selectedButton.setAttribute("aria-selected", "false");
  }
  button.classList.add("is-selected");
  button.setAttribute("aria-selected", "true");
  selectedButton = button;
  onSelectRun?.(clipId, {
    experimentId: run.experiment_id || null,
    videoFilename: run.video_filename || null,
    baselineClipId: clipId,
  });
}

function handleKeydown(event) {
  const focusables = Array.from(
    document.querySelectorAll("#trace-history-list .history__btn"),
  );
  if (!focusables.length) return;
  const idx = focusables.indexOf(document.activeElement);
  if (event.key === "ArrowDown") {
    event.preventDefault();
    focusables[Math.min(idx + 1, focusables.length - 1)]?.focus();
  } else if (event.key === "ArrowUp") {
    event.preventDefault();
    focusables[Math.max(idx - 1, 0)]?.focus();
  } else if (event.key === "Enter" || event.key === " ") {
    if (document.activeElement?.classList.contains("history__btn")) {
      event.preventDefault();
      document.activeElement.click();
    }
  }
}

export function enterTraceView() {
  syncTraceNRadiosFromSelect();
  updateTraceScopeUi();
  if (catalogExperiments.length) primeTraceLotPicker();
}
