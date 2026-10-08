/** Pestañas permitidas por vista HMI (fuente única, sin dependencias circulares). */

export const TRACE_CASE_TABS = ["resumen", "evidence", "narrative", "performance", "technical"];

export const VIEW_TABS = {
  home: [],
  clip: [],
  trace: [...TRACE_CASE_TABS],
  human: [],
};

export function getAllowedTabs(view) {
  const v =
    view ||
    document.body?.dataset?.hmiView ||
    document.body?.dataset?.hmiMode ||
    "clip";
  const list = VIEW_TABS[v] || [];
  return new Set(list);
}
