/**
 * Router de vistas de la HMI (alineado a la tesis):
 *   home · clip · trace · human · results
 *
 * Evoluciona el antiguo selector de modos (operator/evaluation/legacy/experiments)
 * reutilizando el motor de zonas (`data-hmi-zone`) y pestañas, sin romper IDs.
 */

import { appState } from "../state.js";
import { switchTab } from "./tabs.js";
import { VIEW_TABS } from "./viewTabs.js";

const STORAGE_KEY = "guardia_hmi_mode";
const VIEWS = ["home", "clip", "trace", "human", "results"];

/** Compatibilidad con valores guardados por la versión anterior. */
const LEGACY_ALIAS = {
  operator: "clip",
  evaluation: "trace",
  legacy: "trace",
  experiments: "trace",
};

/** Pestaña por defecto al entrar a la vista. */
const VIEW_DEFAULT_TAB = {
  trace: "resumen",
};

/** Vistas a pantalla completa (sin panel de control lateral). */
const FULL_VIEWS = new Set(["home", "human", "results"]);

let onViewChange = null;

function normalizeView(value) {
  if (!value) return null;
  if (VIEWS.includes(value)) return value;
  if (LEGACY_ALIAS[value]) return LEGACY_ALIAS[value];
  return null;
}

export function getHmiMode() {
  const fromBody = normalizeView(document.body?.dataset?.hmiMode);
  if (fromBody) return fromBody;
  try {
    const stored = normalizeView(localStorage.getItem(STORAGE_KEY));
    if (stored) return stored;
  } catch (_) { /* noop */ }
  return "clip";
}

export function getHmiView() {
  return document.body?.dataset?.hmiView || getHmiMode();
}

export { getAllowedTabs } from "./viewTabs.js";

export function setHmiMode(mode) {
  const view = normalizeView(mode);
  if (!view) return;
  const prev = getHmiMode();
  try { localStorage.setItem(STORAGE_KEY, view); } catch (_) { /* noop */ }
  applyHmiMode(view);
  ensureValidTabForMode(view);
  if (typeof onViewChange === "function") onViewChange(view, prev);
}

export function initModeSwitch(handler) {
  onViewChange = typeof handler === "function" ? handler : null;
  const nav = document.getElementById("hmi-mode-nav");
  if (nav) {
    nav.addEventListener("click", (event) => {
      const btn = event.target.closest("[data-hmi-mode]");
      if (btn?.dataset?.hmiMode) setHmiMode(btn.dataset.hmiMode);
    });
  }

  // Accesos rápidos desde la vista de inicio.
  document.querySelectorAll("[data-goto]").forEach((btn) => {
    btn.addEventListener("click", () => setHmiMode(btn.dataset.goto));
  });

  const initial = getHmiMode();
  applyHmiMode(initial);
  ensureValidTabForMode(initial);
  if (typeof onViewChange === "function") onViewChange(initial);
}

function ensureValidTabForMode(view) {
  const allowed = VIEW_TABS[view] || [];
  if (!allowed.length) return;
  if (!allowed.includes(appState.activeTab)) {
    switchTab(VIEW_DEFAULT_TAB[view] || allowed[0]);
  } else {
    applyTabVisibility(view);
  }
}

export function applyHmiMode(view) {
  if (!VIEWS.includes(view)) view = "clip";
  document.body.dataset.hmiMode = view;
  document.body.dataset.hmiView = view;
  document.body.classList.toggle("is-full-view", FULL_VIEWS.has(view));

  document.querySelectorAll("[data-hmi-mode]").forEach((btn) => {
    const active = btn.dataset.hmiMode === view;
    btn.classList.toggle("is-active", active);
    btn.setAttribute("aria-selected", active ? "true" : "false");
  });

  document.querySelectorAll("[data-hmi-zone]").forEach((el) => {
    const zones = (el.dataset.hmiZone || "").split(/\s+/).filter(Boolean);
    el.hidden = !zones.includes(view);
  });

  const hasTabs = (VIEW_TABS[view] || []).length > 0;
  const tabNav = document.getElementById("main-tabs");
  const tabNavWrap = document.querySelector(".tab-nav-wrap");
  const tabPanels = document.querySelector(".tab-panels");
  if (tabNav) tabNav.hidden = !hasTabs;
  if (tabNavWrap) tabNavWrap.hidden = !hasTabs;
  if (tabPanels) tabPanels.hidden = !hasTabs;

  if (hasTabs) applyTabVisibility(view);

  relocateClipPortablePanel(view);
}

function relocateClipPortablePanel(view) {
  const stack = document.getElementById("clip-portable-stack");
  const toolsMount = document.getElementById("clip-col-tools");
  const anchor = document.getElementById("clip-portable-anchor");
  if (!stack) return;

  if (view === "clip" && toolsMount) {
    toolsMount.appendChild(stack);
    return;
  }

  const parent = anchor?.parentElement;
  if (parent) {
    if (anchor) anchor.before(stack);
    else parent.appendChild(stack);
  }
}

function applyTabVisibility(view) {
  const allowed = new Set(VIEW_TABS[view] || []);
  document.querySelectorAll(".tab-nav__btn").forEach((btn) => {
    const tab = btn.dataset.tab;
    if (!tab) return;
    const visible = allowed.has(tab);
    btn.hidden = !visible;
    if (!visible) {
      btn.classList.remove("is-active");
      btn.setAttribute("aria-selected", "false");
    }
  });

  document.querySelectorAll(".tab-panel").forEach((panel) => {
    const tab = panel.id.replace("tab-panel-", "");
    if (!allowed.has(tab)) {
      panel.classList.remove("is-active");
      panel.setAttribute("hidden", "");
    }
  });

  const fallback = VIEW_DEFAULT_TAB[view];
  const desired =
    appState.activeTab && allowed.has(appState.activeTab)
      ? appState.activeTab
      : fallback && allowed.has(fallback)
        ? fallback
        : [...allowed][0];
  if (desired) switchTab(desired);
}
