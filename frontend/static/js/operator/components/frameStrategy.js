/** Estrategias de selección de frames (flujo óptico). */

export const FRAME_STRATEGIES = [
  { id: "aufm_global", label: "Flujo óptico inicial" },
  { id: "aufm_equal_windows", label: "Ventanas ópticas" },
];

export const VARIANT_BASELINE = "baseline";
export const VARIANT_WINDOWS = "aufm_equal_windows";

export function getManualSelectionStrategy() {
  const el = document.querySelector('input[name="selection_strategy"]:checked');
  return el ? el.value : "aufm_equal_windows";
}

export function getBatchSelectionStrategy() {
  const el = document.querySelector('input[name="batch_selection_strategy"]:checked');
  return el ? el.value : "aufm_global";
}

export function getActiveLotVariant() {
  const radio = document.querySelector('input[name="lot_variant"]:checked');
  if (radio?.value) return radio.value;
  const el = document.getElementById("batch-variant-select");
  return el?.value || VARIANT_BASELINE;
}

export function setActiveLotVariant(value) {
  const v = value || VARIANT_BASELINE;
  const select = document.getElementById("batch-variant-select");
  if (select) select.value = v;
  const baseline = document.getElementById("lot-variant-baseline");
  const windows = document.getElementById("lot-variant-windows");
  if (baseline) baseline.checked = v === VARIANT_BASELINE;
  if (windows) windows.checked = v === VARIANT_WINDOWS;
}

export function variantLabel(variantId) {
  if (variantId === VARIANT_WINDOWS) return "Ventanas ópticas";
  return "Original";
}
