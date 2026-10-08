/** Detalle técnico colapsable (modo Operador). */

import { formatSeconds } from "../utils/format.js";

export function renderOperatorTechCollapse(vm) {
  const slot = document.getElementById("operator-tech-slot");
  if (!slot) return;

  if (!vm?.pipelineSummary && !vm?.modelOutput) {
    slot.innerHTML = "<p class='control__hint'>Sin datos técnicos hasta completar un análisis.</p>";
    return;
  }

  const ps = vm.pipelineSummary || {};
  const prov = vm.providerMeta || {};
  const lines = [
    ["Proveedor", prov.display_name ? prov.display_name + (prov.display_sub ? " · " + prov.display_sub : "") : (vm.modelName || "—")],
    ["Modelo ID", prov.model_id || "—"],
    ["Prompt", prov.prompt_version || "—"],
    ["Estrategia frames", ps.selection_strategy || "—"],
    ["Fallback selección", vm.fallbackUsed ? "sí" + (vm.fallbackReason ? " · " + vm.fallbackReason : "") : "no"],
    ["Severidad fuente", vm.severity?.source || "—"],
    ["Normalización", vm.normalizationCorrected ? "postprocesada · " + (vm.normalizationReason || "") : "sin corrección"],
    ["Tiempo total", vm.processingTimeSec != null ? formatSeconds(vm.processingTimeSec) : "—"],
  ];

  let html = '<dl class="operator-tech-dl">';
  lines.forEach(([dt, dd]) => {
    html += "<div><dt>" + dt + "</dt><dd>" + escapeHtml(String(dd)) + "</dd></div>";
  });
  html += "</dl>";

  if (vm.pipelineMetadataUrl) {
    html += '<p class="operator-tech-links"><a href="' + vm.pipelineMetadataUrl + '" target="_blank" rel="noopener">Metadata JSON</a>';
    if (vm.collageUrl) {
      html += ' · <a href="' + vm.collageUrl + '" target="_blank" rel="noopener">Collage</a>';
    }
    html += "</p>";
  }

  slot.innerHTML = html;
}

function escapeHtml(text) {
  return text
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;");
}
