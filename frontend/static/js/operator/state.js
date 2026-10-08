/** Estado global mínimo de la consola. */

const VALIDATIONS_KEY = "guardia_tic_validations";

export const appState = {
  currentVm: null,
  historyRuns: [],
  selectedClipId: null,
  activeTab: "resumen",
  highlightFrame: null,
  highlightEvidence: null,
  /** Lote activo al abrir un caso desde historial/panel batch. */
  currentExperimentId: null,
  currentVideoFilename: null,
  baselineClipId: null,
  /** Vista HMI que “posee” el incidente mostrado (clip | trace). */
  incidentView: null,
  variantsAvailable: ["baseline"],
};

export function loadValidation(clipId) {
  if (!clipId) return "pending";
  try {
    const all = JSON.parse(localStorage.getItem(VALIDATIONS_KEY) || "{}");
    return all[clipId] || "pending";
  } catch (_) {
    return "pending";
  }
}

export function saveValidation(clipId, validation) {
  if (!clipId) return;
  try {
    const all = JSON.parse(localStorage.getItem(VALIDATIONS_KEY) || "{}");
    all[clipId] = validation;
    localStorage.setItem(VALIDATIONS_KEY, JSON.stringify(all));
  } catch (_) { /* noop */ }
}

export function clearValidation(clipId) {
  if (!clipId) return;
  try {
    const all = JSON.parse(localStorage.getItem(VALIDATIONS_KEY) || "{}");
    delete all[clipId];
    localStorage.setItem(VALIDATIONS_KEY, JSON.stringify(all));
  } catch (_) { /* noop */ }
}

export function getAllValidations() {
  try {
    return JSON.parse(localStorage.getItem(VALIDATIONS_KEY) || "{}");
  } catch (_) {
    return {};
  }
}
