/** Health badge del backend. */

import { applyHealthToProvider } from "./providerSelect.js";
import { updateOperatorSystemState } from "../render/eventHeader.js";

const HEALTH_POLL_MS = 60000;

function shortModelLabel(model) {
  if (!model) return "Qwen2.5-VL";
  if (model.includes("Qwen2.5-VL")) return "Qwen2.5-VL";
  const tail = model.split("/").pop();
  return tail || model;
}

export function initHealth() {
  document.getElementById("health-badge")?.addEventListener("click", pollHealth);
  pollHealth();
  setInterval(pollHealth, HEALTH_POLL_MS);
}

export async function pollHealth() {
  const badge = document.getElementById("health-badge");
  const label = document.getElementById("health-label");
  const model = document.getElementById("health-model");
  if (!badge) return;

  try {
    const res = await fetch("/health", { cache: "no-store" });
    if (!res.ok) {
      setBadge(badge, label, model, "warn", "backend " + res.status, null);
      return;
    }
    const data = await res.json();
    let ok = data?.status === "ok";
    let sub = data?.model_label || data?.active_model;
    let statusLabel = ok ? "Sistema operativo" : "Sistema degradado";

    const wantsLocal =
      data?.active_model_provider === "local" ||
      document.getElementById("provider-local")?.checked;

    if (wantsLocal) {
      const backend = (data?.local_inference_backend || "vllm").toLowerCase();
      if (backend === "vllm" && data?.vllm) {
        const vllm = data.vllm;
        if (!vllm.reachable) {
          ok = false;
          statusLabel = "IA local no disponible";
          sub = shortModelLabel(vllm.model_configured || data.model_label);
          badge.title = "";
        } else if (vllm.model_available === false) {
          ok = false;
          statusLabel = "IA local iniciando";
          sub = shortModelLabel(vllm.model_configured || data.model_label);
          badge.title = "";
        } else {
          sub = "IA local · " + shortModelLabel(vllm.model_id || vllm.model_configured || sub);
        }
      } else if (data?.ollama) {
        const ollama = data.ollama;
        if (ollama.using_pc_ollama_by_mistake) {
          ok = false;
          statusLabel = "IA local no disponible";
          sub = shortModelLabel(ollama.model_configured || data.model_label);
          badge.title = "";
        } else if (!ollama.reachable) {
          ok = false;
          statusLabel = "IA local no disponible";
          sub = shortModelLabel(ollama.model_configured || data.model_label);
          badge.title = "";
        } else if (ollama.model_available === false) {
          ok = false;
          statusLabel = "IA local iniciando";
          sub = shortModelLabel(ollama.model_configured || data.model_label);
        } else if (ollama.model_available) {
          sub = "IA local · " + shortModelLabel(ollama.model_configured || sub);
        }
      }
    }

    setBadge(badge, label, model, ok ? "ok" : "warn", statusLabel, sub);
    applyHealthToProvider(data);
    updateOperatorSystemState({ ...data, status: ok ? "ok" : "degraded", model_label: sub });
  } catch (_) {
    setBadge(badge, label, model, "offline", "sin conexion", null);
  }
}

function setBadge(badge, labelEl, modelEl, state, label, sub) {
  badge.classList.remove("badge--ok", "badge--warn", "badge--offline", "badge--unknown");
  badge.classList.add("badge--" + state);
  if (labelEl) labelEl.textContent = label;
  if (sub != null && modelEl) modelEl.textContent = sub;
}
