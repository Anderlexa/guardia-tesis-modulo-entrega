/** Cabecera sticky del incidente + acciones operativas. */

import {
  applyProviderTag,
  applySeverityChip,
  applyStatusChip,
  applyValidationChip,
  PROVIDER_META,
} from "../utils/badges.js";
import { formatSeconds, shortClipId } from "../utils/format.js";
import { getHmiView } from "../components/modeSwitch.js";

const els = {
  header:      () => document.getElementById("event-header"),
  status:      () => document.getElementById("event-status"),
  severity:    () => document.getElementById("event-severity"),
  provider:    () => document.getElementById("event-provider"),
  category:    () => document.getElementById("event-category"),
  summary:     () => document.getElementById("event-summary"),
  clipId:      () => document.getElementById("kpi-clip-id"),
  trigger:     () => document.getElementById("kpi-trigger"),
  duration:    () => document.getElementById("kpi-duration"),
  elapsed:     () => document.getElementById("kpi-elapsed"),
  n:           () => document.getElementById("kpi-n"),
  validation:  () => document.getElementById("kpi-validation"),
  dataAge:     () => document.getElementById("kpi-data-age"),
  required:    () => document.getElementById("kpi-required-action"),
  systemState: () => document.getElementById("op-system-state"),
  stripAge:    () => document.getElementById("op-data-age"),
  stripHint:   () => document.getElementById("op-semantics-hint"),
  compact:     () => document.getElementById("event-header-compact"),
  clipBar:     () => document.getElementById("clip-incident-bar"),
  compactProvider: () => document.getElementById("compact-provider"),
  compactCategory: () => document.getElementById("compact-category"),
  compactDuring: () => document.getElementById("compact-during"),
  compactClipId: () => document.getElementById("compact-clip-id"),
  compactTrigger: () => document.getElementById("compact-trigger"),
  compactN: () => document.getElementById("compact-n"),
  compactValidation: () => document.getElementById("compact-validation"),
};

function isClipView() {
  return getHmiView() === "clip";
}

export function renderEventHeader(vm) {
  const header = els.header();
  if (!header) return;

  if (isClipView()) {
    renderClipHeader(vm);
    return;
  }

  renderFullHeader(vm);
}

function renderClipHeader(vm) {
  const bar = els.clipBar();
  if (!bar) return;

  if (!vm || vm.statusState === "idle") {
    bar.className = "clip-incident-bar clip-incident-bar--idle";
    setCompactEmpty();
    setCompactActionsEnabled(false);
    return;
  }

  bar.className = "clip-incident-bar clip-incident-bar--" + vm.statusState;

  const prov = vm.modelProvider || "unknown";
  const provEl = els.compactProvider();
  if (provEl) {
    const meta = PROVIDER_META[prov] || PROVIDER_META.gemini;
    provEl.textContent = meta.name || prov;
    provEl.className = "provider-tag provider-tag--compact provider-tag--" + prov;
  }

  const clipEl = els.compactClipId();
  if (clipEl) {
    clipEl.textContent = shortClipId(vm.clipId) || "—";
    clipEl.title = vm.clipId || "";
  }

  if (els.compactN()) {
    els.compactN().textContent = vm.nRequested != null ? "N=" + vm.nRequested : "—";
  }

  applyValidationChip(els.compactValidation(), vm.validation || "pending");

  setCompactActionsEnabled(
    vm.statusState === "ready" ||
    vm.statusState === "reopened" ||
    vm.statusState === "partial",
  );
}

function renderFullHeader(vm) {
  const header = els.header();
  const compact = els.compact();
  if (compact) compact.setAttribute("aria-hidden", "true");

  if (!vm || vm.statusState === "idle") {
    header.className = "event-header event-header--idle";
    applyStatusChip(els.status(), "idle", "Sin análisis");
    const categoryEl = els.category();
    if (categoryEl) categoryEl.textContent = "Selecciona o analiza un clip";
    const summaryEl = els.summary();
    if (summaryEl) summaryEl.textContent = "Sube un clip o elige un caso del historial.";
    const severityEl = els.severity();
    if (severityEl) severityEl.hidden = true;
    const providerEl = els.provider();
    if (providerEl) providerEl.hidden = true;
    setKpisEmpty();
    setFullActionsEnabled(false);
    return;
  }

  header.className = "event-header event-header--" + vm.statusState;
  applyStatusChip(els.status(), vm.statusState, vm.statusLabel);
  applySeverityChip(els.severity(), vm.severity);

  applyProviderTag(els.provider(), vm.modelProvider, vm.providerMeta);
  if (els.category()) els.category().textContent = vm.category;
  if (els.summary()) els.summary().textContent = vm.eventSummary;

  const clipEl = els.clipId();
  if (clipEl) {
    clipEl.textContent = shortClipId(vm.clipId) || "—";
    clipEl.title = vm.clipId || "";
  }

  const triggerEl = els.trigger();
  if (triggerEl) {
    triggerEl.textContent = vm.triggerLabel;
    triggerEl.classList.toggle("kpi--trigger-active", vm.triggerFrameIndex != null);
  }

  if (els.duration()) els.duration().textContent = vm.durationSec != null ? formatSeconds(vm.durationSec) : "—";
  if (els.elapsed()) els.elapsed().textContent = vm.processingTimeSec != null ? formatSeconds(vm.processingTimeSec) : "—";
  if (els.n()) els.n().textContent = vm.nRequested != null ? "N=" + vm.nRequested : "—";
  applyValidationChip(els.validation(), vm.validation);
  if (els.dataAge()) els.dataAge().textContent = vm.dataAgeLabel || "—";
  if (els.required()) els.required().textContent = vm.requiredActionLabel || "—";
  if (els.stripAge()) els.stripAge().textContent = "Dato: " + (vm.dataAgeLabel || "—");
  if (els.stripHint()) els.stripHint().textContent = vm.semanticsHint || "—";

  setFullActionsEnabled(
    vm.statusState === "ready" ||
    vm.statusState === "reopened" ||
    vm.statusState === "partial",
  );
}

export function updateOperatorSystemState(health) {
  const el = els.systemState();
  if (!el || !health) return;
  const status = health.status === "degraded" ? "Degradado" : health.status === "ok" ? "Operativo" : health.status;
  const model = health.model_label || health.active_model || "";
  el.textContent = "Sistema: " + status + (model ? " · " + model : "");
  el.className = "operator-status-strip__item operator-status-strip__item--" + (health.status || "unknown");
}

function setKpisEmpty() {
  ["kpi-clip-id", "kpi-trigger", "kpi-duration", "kpi-elapsed", "kpi-n"].forEach((id) => {
    const el = document.getElementById(id);
    if (el) el.textContent = "—";
  });
  applyValidationChip(els.validation(), "pending");
}

function setCompactEmpty() {
  ["compact-provider", "compact-clip-id", "compact-n"].forEach((id) => {
    const el = document.getElementById(id);
    if (el) el.textContent = "—";
  });
  const clipEl = document.getElementById("compact-clip-id");
  if (clipEl) clipEl.title = "";
  applyValidationChip(els.compactValidation(), "pending");
}

/** Limpia la barra compacta al salir de la vista clip (evita bleed en otras pantallas). */
export function resetClipIncidentBar() {
  const bar = els.clipBar();
  if (!bar) return;
  bar.className = "clip-incident-bar clip-incident-bar--idle";
  bar.classList.remove("clip-incident-bar--collapsed");
  setCompactEmpty();
  setCompactActionsEnabled(false);
}

function setFullActionsEnabled(enabled) {
  document.querySelectorAll(".event-header__actions--full .btn-action").forEach((btn) => {
    btn.disabled = !enabled;
  });
}

function setCompactActionsEnabled(enabled) {
  document.querySelectorAll(".event-header__actions--compact .btn-action").forEach((btn) => {
    btn.disabled = !enabled;
  });
}

export function initEventActions(onAction) {
  const handler = (event) => {
    const root = event.currentTarget;
    const btn = event.target.closest("[data-action]");
    if (!btn || btn.disabled || !root.contains(btn)) return;
    onAction(btn.dataset.action);
  };
  els.header()?.addEventListener("click", handler);
  els.clipBar()?.addEventListener("click", handler);
}
