/** Panel técnico: JSON, índices crudos, enlaces. */

export function renderTechnicalPanel(vm) {
  renderJson("json-model", vm?.modelOutput);
  renderJson("json-summary", vm?.pipelineSummary);
  renderRawTable(vm);
  renderLinks(vm);
}

function renderJson(id, value) {
  const el = document.getElementById(id);
  if (!el) return;
  if (value == null) {
    el.textContent = "// sin datos";
    return;
  }
  try {
    el.textContent = JSON.stringify(value, null, 2);
  } catch (_) {
    el.textContent = String(value);
  }
}

function renderRawTable(vm) {
  const wrap = document.getElementById("tech-raw-table");
  if (!wrap) return;
  wrap.innerHTML = "";

  const ps = vm?.pipelineSummary;
  if (!ps) {
    wrap.innerHTML = "<p class='control__hint'>Sin datos de selección.</p>";
    return;
  }

  const table = document.createElement("table");
  table.className = "tech-table";
  table.innerHTML =
    "<thead><tr><th>Pos</th><th>Índice</th><th>t (s)</th><th>Score</th></tr></thead>";
  const tbody = document.createElement("tbody");

  const frames = vm.frames?.length ? vm.frames : (ps.selected_timestamps_sec || []).map((ts, i) => ({
    position: i + 1,
    frameIndex: ps.selected_indices?.[i],
    timestampSec: ts,
    motionScore: ps.motion_scores?.[i],
  }));

  frames.forEach((f) => {
    const tr = document.createElement("tr");
    if (f.position === vm.triggerFrameIndex) tr.classList.add("is-trigger");
    tr.innerHTML =
      "<td>" + f.position + "</td>" +
      "<td>" + (f.frameIndex ?? "—") + "</td>" +
      "<td>" + (Number.isFinite(f.timestampSec) ? f.timestampSec.toFixed(3) : "—") + "</td>" +
      "<td>" + (f.motionScore != null ? Number(f.motionScore).toFixed(4) : "—") + "</td>";
    tbody.appendChild(tr);
  });

  table.appendChild(tbody);

  const meta = document.createElement("div");
  meta.className = "tech-meta";
  meta.innerHTML =
    "<p><strong>Estrategia:</strong> " + (ps.selection_strategy || "—") + "</p>" +
    "<p><strong>Fallback:</strong> " + (vm.fallbackUsed ? "sí" : "no") +
    (vm.fallbackReason ? " · " + vm.fallbackReason : "") + "</p>" +
    "<p><strong>FPS:</strong> " + (ps.fps ?? "—") + " · <strong>Frames totales:</strong> " + (ps.frame_count ?? "—") + "</p>";

  wrap.appendChild(meta);
  wrap.appendChild(table);
}

function renderLinks(vm) {
  const el = document.getElementById("json-links");
  if (!el) return;
  const parts = [];
  if (vm?.pipelineMetadataUrl) {
    parts.push('metadata: <a href="' + vm.pipelineMetadataUrl + '" target="_blank" rel="noopener">' + vm.pipelineMetadataUrl + "</a>");
  }
  if (vm?.collageUrl) {
    parts.push('collage: <a href="' + vm.collageUrl + '" target="_blank" rel="noopener">' + vm.collageUrl + "</a>");
  }
  if (vm?.videoUrl) {
    parts.push('clip: <a href="' + vm.videoUrl + '" target="_blank" rel="noopener">' + vm.videoUrl + "</a>");
  }
  if (vm?.motionTimelineUrl) {
    parts.push('AUFM: <a href="' + vm.motionTimelineUrl + '" target="_blank" rel="noopener">' + vm.motionTimelineUrl + "</a>");
  }
  el.innerHTML = parts.length ? parts.join("<br>") : "Sin enlaces.";
}
