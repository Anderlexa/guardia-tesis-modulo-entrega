/** Modal «Información de la IA» por corrida (prompt + config para tesis). */

let _currentExperimentId = null;

function esc(text) {
  const d = document.createElement("div");
  d.textContent = text == null ? "" : String(text);
  return d.innerHTML;
}

function formatConfigBlock(doc) {
  const gc = doc.generation_config || {};
  const env = doc.env_snapshot || {};
  const rows = [
    ["Modelo", doc.model_name || "—"],
    ["Proveedor", doc.model_provider || "—"],
    ["N (collage)", doc.n_frames != null ? String(doc.n_frames) : "—"],
    ["temperature", gc.temperature ?? env.GEMINI_TEMPERATURE ?? "—"],
    ["top_p", gc.top_p ?? env.GEMINI_TOP_P ?? "—"],
    ["max_output_tokens", gc.max_output_tokens ?? env.GEMINI_MAX_OUTPUT_TOKENS ?? "—"],
    ["safety_mode", env.GEMINI_SAFETY_MODE ?? "—"],
    ["response_mime_type", gc.response_mime_type ?? "application/json"],
  ];
  return (
    "<table class=\"ai-doc-table\"><tbody>" +
    rows.map(([k, v]) => "<tr><th>" + esc(k) + "</th><td>" + esc(v) + "</td></tr>").join("") +
    "</tbody></table>"
  );
}

function renderModalBody(doc) {
  const body = document.getElementById("ai-doc-modal-body");
  if (!body) return;

  if (!doc || !doc.found) {
    body.innerHTML =
      "<p class=\"ai-doc-empty\">" +
      esc(doc?.message || "Sin documentación para este experimento.") +
      "</p>";
    return;
  }

  const parts = [];
  parts.push("<section class=\"ai-doc-section\">");
  parts.push("<h3 class=\"ai-doc-section__title\">Identificación de la corrida</h3>");
  parts.push("<p><strong>Experimento:</strong> " + esc(doc.experiment_id) + "</p>");
  if (doc.batch_id) {
    parts.push("<p><strong>batch_id:</strong> <code>" + esc(doc.batch_id) + "</code></p>");
  }
  if (doc.status) {
    parts.push("<p><strong>Estado:</strong> " + esc(doc.status) + "</p>");
  }
  parts.push("</section>");

  parts.push("<section class=\"ai-doc-section\">");
  parts.push("<h3 class=\"ai-doc-section__title\">Versión de prompt</h3>");
  parts.push("<p><strong>" + esc(doc.prompt_title || doc.prompt_version) + "</strong></p>");
  parts.push("<p><code class=\"ai-doc-code\">" + esc(doc.prompt_version) + "</code></p>");
  if (doc.thesis_summary) {
    parts.push("<p class=\"ai-doc-summary\">" + esc(doc.thesis_summary) + "</p>");
  }
  if (doc.json_schema) {
    parts.push("<p><strong>Esquema JSON:</strong> " + esc(doc.json_schema) + "</p>");
  }
  if (doc.post_processing) {
    parts.push("<p><strong>Post-proceso backend:</strong> " + esc(doc.post_processing) + "</p>");
  }
  if (doc.note) {
    parts.push("<p class=\"ai-doc-note\">" + esc(doc.note) + "</p>");
  }
  parts.push("</section>");

  parts.push("<section class=\"ai-doc-section\">");
  parts.push("<h3 class=\"ai-doc-section__title\">Configuración de inferencia</h3>");
  parts.push(formatConfigBlock(doc));
  parts.push("</section>");

  if (doc.prompt_text) {
    parts.push("<section class=\"ai-doc-section\">");
    parts.push("<h3 class=\"ai-doc-section__title\">Prompt enviado a Gemini (texto completo)</h3>");
    parts.push(
      "<pre class=\"ai-doc-prompt\">" + esc(doc.prompt_text) + "</pre>"
    );
    parts.push("</section>");
  } else if (doc.prompt_version && doc.prompt_version !== doc.catalog?.title) {
    parts.push(
      "<p class=\"ai-doc-note\">Prompt completo no archivado para esta versión histórica; " +
        "véase el catálogo en <code>core/prompt_registry.py</code>.</p>"
    );
  }

  body.innerHTML = parts.join("");
}

export function initAiDocModal() {
  const modal = document.getElementById("ai-doc-modal");
  const closeBtn = document.getElementById("ai-doc-modal-close");
  const backdrop = modal?.querySelector(".ai-doc-modal__backdrop");

  closeBtn?.addEventListener("click", closeAiDocModal);
  backdrop?.addEventListener("click", closeAiDocModal);
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && modal && !modal.hidden) closeAiDocModal();
  });

  document.getElementById("batch-ai-info-btn")?.addEventListener("click", () => {
    openAiDocForExperiment(window.__batchPanelExperimentId);
  });
  document.getElementById("history-ai-info-btn")?.addEventListener("click", () => {
    const sel = document.getElementById("history-lot-select");
    openAiDocForExperiment(sel?.value || null);
  });
}

export function closeAiDocModal() {
  const modal = document.getElementById("ai-doc-modal");
  if (modal) modal.hidden = true;
  _currentExperimentId = null;
}

export async function openAiDocForExperiment(experimentId) {
  const modal = document.getElementById("ai-doc-modal");
  const title = document.getElementById("ai-doc-modal-title");
  const body = document.getElementById("ai-doc-modal-body");
  if (!modal || !body) return;

  if (!experimentId) {
    body.innerHTML = "<p class=\"ai-doc-empty\">Selecciona un lote o abre el panel de resultados.</p>";
    modal.hidden = false;
    return;
  }

  _currentExperimentId = experimentId;
  if (title) title.textContent = "Información de la IA · " + experimentId;
  body.innerHTML = "<p class=\"ai-doc-loading\">Cargando…</p>";
  modal.hidden = false;

  try {
    const res = await fetch(
      "/experiments/" + encodeURIComponent(experimentId) + "/ai-documentation"
    );
    if (!res.ok) throw new Error("HTTP " + res.status);
    const doc = await res.json();
    renderModalBody(doc);
  } catch (err) {
    body.innerHTML =
      "<p class=\"ai-doc-empty\">Error al cargar: " + esc(err.message) + "</p>";
  }
}

export function setBatchPanelExperimentId(experimentId) {
  window.__batchPanelExperimentId = experimentId || null;
}
