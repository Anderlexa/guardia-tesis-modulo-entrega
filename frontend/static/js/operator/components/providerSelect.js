/** Selector de proveedor IA — operador (clip) y batch (evaluación) independientes. */

import { PROVIDER_META } from "../utils/badges.js";

/** @type {object | null} */
let lastHealth = null;

function shortModelLabel(model) {
  if (!model) return "Qwen2.5-VL";
  if (model.includes("Qwen2.5-VL")) return "Qwen2.5-VL";
  const tail = model.split("/").pop();
  return tail || model;
}

export function getOperatorProvider() {
  const el = document.querySelector('input[name="operator_provider"]:checked');
  return el?.value === "local" ? "local" : "gemini";
}

export function getBatchProvider() {
  const el = document.querySelector('input[name="batch_provider"]:checked');
  return el?.value === "local" ? "local" : "gemini";
}

/** Clip unitario (operador) o histórico de lotes (trazabilidad). */
export function getSelectedProvider() {
  const view = document.body?.dataset?.hmiView || document.body?.dataset?.hmiMode;
  if (view === "trace") return getBatchProvider();
  return getOperatorProvider();
}

/** N por defecto según proveedor: local → 6, Gemini → 9. */
export function defaultNForProvider(provider) {
  return provider === "local" ? 6 : 9;
}

export function applyBatchProviderDefaults(provider) {
  const prov = provider || getBatchProvider();
  if (document.body?.dataset?.hmiView !== "trace") return;
  const n = defaultNForProvider(prov);
  const nSel = document.getElementById("history-n-select");
  if (nSel) nSel.value = String(n);
  document.querySelectorAll(".trace-n-radio").forEach((el) => {
    el.checked = el.dataset.n === String(n);
  });
}

export function applyOperatorNDefaults(provider) {
  const prov = provider || getOperatorProvider();
  const n = defaultNForProvider(prov);
  const input = document.querySelector('input[name="n"][value="' + n + '"]');
  if (input) input.checked = true;
}

export function initProviderSelect({ onChange } = {}) {
  document.querySelectorAll('input[name="operator_provider"]').forEach((el) => {
    el.addEventListener("change", () => {
      refreshOperatorProviderUi();
      applyOperatorNDefaults(getOperatorProvider());
      onChange?.();
    });
  });
  document.querySelectorAll('input[name="batch_provider"]').forEach((el) => {
    el.addEventListener("change", () => {
      refreshBatchProviderUi();
      applyBatchProviderDefaults(getBatchProvider());
      if (document.body?.dataset?.hmiView === "trace" && typeof window.rebuildHistoryForProvider === "function") {
        window.rebuildHistoryForProvider();
      }
      if (typeof window.updateBatchLotHint === "function") {
        window.updateBatchLotHint();
      }
    });
  });
  refreshProviderUi();
}

export function applyHealthToProvider(data) {
  lastHealth = data;
  refreshProviderUi();
}

export function syncProviderRadios() {
  refreshOperatorProviderUi();
  refreshBatchProviderUi();
}

export function refreshProviderUi() {
  refreshOperatorProviderUi();
  refreshBatchProviderUi();
  applyOperatorNDefaults(getOperatorProvider());
}

function refreshOperatorProviderUi() {
  updateOperatorLocalReadiness();
  document.querySelectorAll('input[name="operator_provider"]').forEach((input) => {
    const label = input.closest("label");
    if (label) label.classList.toggle("is-selected", input.checked);
  });
}

function refreshBatchProviderUi() {
  document.querySelectorAll('input[name="batch_provider"]').forEach((input) => {
    const label = input.closest("label");
    if (label) label.classList.toggle("is-selected", input.checked);
  });
  updateBatchSidebarIdleText();
}

function updateBatchSidebarIdleText() {
  const el = document.getElementById("batch-sidebar-status");
  if (!el || el.dataset.batchActive === "1" || document.body?.dataset?.hmiView !== "trace") return;
  const prov = getBatchProvider();
  const name = prov === "local" ? "IA Local" : "Gemini";
  el.textContent = "Listo para explorar el histórico con " + name + ".";
}

function localBatchReadiness() {
  if (!lastHealth) {
    return {
      ok: false,
      state: "unknown",
      message: "Comprobando conexión con la IA local…",
    };
  }

  const backend = (lastHealth.local_inference_backend || "vllm").toLowerCase();

  if (backend === "vllm") {
    const vllm = lastHealth.vllm;
    if (!vllm) {
      return { ok: false, state: "warn", message: "No se pudo verificar la IA local." };
    }
    if (!vllm.reachable) {
      return {
        ok: false,
        state: "warn",
        message: "La inferencia local no está disponible. Puedes usar Gemini en nube.",
      };
    }
    if (vllm.model_available === false) {
      return {
        ok: false,
        state: "warn",
        message: "La IA local se está preparando. Inténtalo de nuevo en unos momentos.",
      };
    }
    return {
      ok: true,
      state: "ok",
      message: "IA local lista · " + shortModelLabel(vllm.model_id || vllm.model_configured),
    };
  }

  const ollama = lastHealth.ollama;
  if (!ollama) {
    return { ok: false, state: "warn", message: "No se pudo verificar la IA local." };
  }
  if (ollama.using_pc_ollama_by_mistake || !ollama.reachable) {
    return {
      ok: false,
      state: "warn",
      message: "La inferencia local no está disponible. Puedes usar Gemini en nube.",
    };
  }
  if (ollama.model_available === false) {
    return {
      ok: false,
      state: "warn",
      message: "La IA local se está preparando. Inténtalo de nuevo en unos momentos.",
    };
  }
  return {
    ok: true,
    state: "ok",
    message: "IA local lista · " + shortModelLabel(ollama.model_configured),
  };
}

function updateOperatorLocalReadiness() {
  const box = document.getElementById("operator-local-readiness");
  if (!box) return;

  const view = document.body?.dataset?.hmiView || document.body?.dataset?.hmiMode;
  const prov = getOperatorProvider();
  if (view !== "clip" || prov !== "local") {
    box.hidden = true;
    return;
  }

  box.hidden = false;
  const check = localBatchReadiness();
  box.className = "readiness readiness--" + (check.state || "unknown") + " operator-readiness";
  const title = box.querySelector(".readiness__title");
  const detail = box.querySelector(".readiness__detail");
  if (title) {
    if (check.state === "unknown") title.textContent = "Comprobando IA local…";
    else if (check.ok) title.textContent = "✓ IA local lista";
    else title.textContent = "⚠ IA local no lista";
  }
  if (detail) {
    detail.textContent = check.message || (check.ok
      ? "Disponible para analizar clips individuales."
      : "Selecciona Gemini o espera a que la IA local esté lista.");
  }
}

export function canStartLocalBatch() {
  const check = localBatchReadiness();
  return { ok: check.ok, message: check.message };
}
