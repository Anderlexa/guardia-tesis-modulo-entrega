/** Navegación por pestañas operativa / técnica. */

import { appState } from "../state.js";
import { getAllowedTabs } from "./viewTabs.js";

const TAB_IDS = ["resumen", "evidence", "narrative", "performance", "technical"];

function currentView() {
  return document.body?.dataset?.hmiView || document.body?.dataset?.hmiMode || "clip";
}

export function initTabs(onTabChange) {
  const nav = document.getElementById("main-tabs");
  if (!nav) return;

  nav.addEventListener("click", (event) => {
    const btn = event.target.closest(".tab-nav__btn");
    if (!btn || btn.hidden) return;
    const tab = btn.dataset.tab;
    if (tab) switchTab(tab, onTabChange);
  });
}

export function switchTab(tabId, onTabChange) {
  if (!TAB_IDS.includes(tabId)) return;

  const allowed = getAllowedTabs(currentView());
  if (allowed.size && !allowed.has(tabId)) {
    tabId = allowed.has("resumen") ? "resumen" : [...allowed][0] || tabId;
  }
  appState.activeTab = tabId;

  document.querySelectorAll(".tab-nav__btn").forEach((btn) => {
    const tab = btn.dataset.tab;
    if (!tab) return;
    const visible = !allowed.size || allowed.has(tab);
    const active = visible && tab === tabId;
    btn.classList.toggle("is-active", active);
    btn.setAttribute("aria-selected", active ? "true" : "false");
  });

  document.querySelectorAll(".tab-panel").forEach((panel) => {
    const id = panel.id.replace("tab-panel-", "");
    if (allowed.size && !allowed.has(id)) {
      panel.classList.remove("is-active");
      panel.setAttribute("hidden", "");
      return;
    }
    panel.removeAttribute("hidden");
    panel.classList.toggle("is-active", id === tabId);
  });

  if (typeof onTabChange === "function") onTabChange(tabId);
}
