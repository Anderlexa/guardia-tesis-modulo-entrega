/** Contexto de caso en Trazabilidad (sin toggle de variantes en la cabecera). */

import { appState } from "../state.js";
import { VARIANT_BASELINE } from "./frameStrategy.js";

export function updateEventVariantUi() {
  /* Las variantes solo se comparan en el panel de métricas del lote. */
}

export function bindEventVariantToggle() {
  /* Sin toggle en la vista de caso abierto. */
}

export function setCaseContext({ experimentId, videoFilename, baselineClipId }) {
  appState.currentExperimentId = experimentId || null;
  appState.currentVideoFilename = videoFilename || null;
  appState.baselineClipId = baselineClipId || null;
  appState.activeVariant = VARIANT_BASELINE;
  appState.variantsAvailable = [VARIANT_BASELINE];
}

export function clearCaseContext() {
  appState.currentExperimentId = null;
  appState.currentVideoFilename = null;
  appState.baselineClipId = null;
  appState.activeVariant = VARIANT_BASELINE;
  appState.variantsAvailable = [VARIANT_BASELINE];
}
