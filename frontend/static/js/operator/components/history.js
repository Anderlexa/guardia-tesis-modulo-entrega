/** Historial de casos — vista Análisis por clip únicamente. */

import { formatDate, shortClipId } from "../utils/format.js";
import { applyProviderTag, applyValidationChip, PROVIDER_META } from "../utils/badges.js";
import { appState } from "../state.js";
import { getOperatorProvider } from "./providerSelect.js";

let selectedButton = null;
let onSelectRun = null;
let historyLoadSeq = 0;
let historyDebounceTimer = null;
let historyAbort = null;

const HISTORY_LIMIT = 150;
const HISTORY_DEBOUNCE_MS = 220;

export function initHistory(onSelect) {
  onSelectRun = onSelect;
  document.getElementById("clip-history-refresh")?.addEventListener("click", () => scheduleLoadHistory(0));
  document.getElementById("clip-history-list")?.addEventListener("keydown", handleKeydown);
  document.getElementById("history-n-filter")?.addEventListener("change", () => scheduleLoadHistory());
  document.getElementById("history-case-type")?.addEventListener("change", () => scheduleLoadHistory());
  document.getElementById("history-validation-filter")?.addEventListener("change", () => scheduleLoadHistory());
  document.getElementById("history-category-filter")?.addEventListener("change", () => scheduleLoadHistory());
}

export function scheduleLoadHistory(delayMs = HISTORY_DEBOUNCE_MS) {
  if (historyDebounceTimer) clearTimeout(historyDebounceTimer);
  historyDebounceTimer = setTimeout(() => {
    historyDebounceTimer = null;
    loadHistory().catch(() => {});
  }, delayMs);
}

export async function loadHistory() {
  const seq = ++historyLoadSeq;
  if (historyAbort) historyAbort.abort();
  historyAbort = new AbortController();
  const signal = historyAbort.signal;

  const provider = getOperatorProvider();
  const nFilter = document.getElementById("history-n-filter")?.value || "";
  const categoryFilter = document.getElementById("history-category-filter")?.value || "";
  const list = document.getElementById("clip-history-list");
  const countEl = document.getElementById("clip-history-count");
  const statusEl = document.getElementById("clip-history-status");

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
      experiment_id: "manual",
    });
    if (nFilter) params.set("n_frames", nFilter);
    if (categoryFilter) params.set("ground_truth_category", categoryFilter);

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
    let runs = filterRunsForClipView(data?.runs || []);
    if (seq !== historyLoadSeq) return [];

    appState.historyRuns = runs;
    appState.selectedExperiment = "manual";

    if (list) list.innerHTML = "";
    if (countEl) {
      countEl.textContent = runs.length + (runs.length === 1 ? " caso" : " casos");
    }

    if (!runs.length) {
      if (statusEl) {
        statusEl.hidden = false;
        statusEl.textContent =
          "Sin casos manuales con " + (PROVIDER_META[provider]?.name || provider) + ".";
      }
      return [];
    }

    runs.forEach((run) => list?.appendChild(createItem(run)));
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

function filterRunsForClipView(runs) {
  const caseType = document.getElementById("history-case-type")?.value || "";
  const validation = document.getElementById("history-validation-filter")?.value || "";
  return runs.filter((run) => {
    if (caseType === "manual" && run.video_filename) return false;
    if (caseType === "individual" && !run.video_filename) return false;
    const status = run.operator_validation?.status || "pending";
    if (validation && status !== validation) return false;
    return true;
  });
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

  head.appendChild(id);
  head.appendChild(tag);

  const meta = document.createElement("span");
  meta.className = "history__meta";
  meta.textContent = [
    formatDate(run.created_at),
    run.n_requested != null ? "N=" + run.n_requested : "",
    run.category || "",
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
    experimentId: "manual",
    videoFilename: run.video_filename,
    baselineClipId: clipId,
    variantsAvailable: ["baseline"],
    activeVariant: "baseline",
  });
}

function handleKeydown(event) {
  const focusables = Array.from(
    document.querySelectorAll("#clip-history-list .history__btn"),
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

export async function fetchRun(clipId) {
  const res = await fetch("/runs/" + encodeURIComponent(clipId));
  if (!res.ok) {
    const detail = await res.json().catch(() => ({}));
    throw new Error(detail.detail || "Run no encontrado (" + res.status + ").");
  }
  return res.json();
}
