/** Panel de monitoreo — evaluación humana semántica (vista HMI «human»). */

const POLL_MS = 8000;
let pollTimer = null;
let lastPayload = null;

function fmtPct(v) {
  if (v == null || Number.isNaN(Number(v))) return "—";
  return `${Number(v).toFixed(1).replace(/\.0$/, "")}%`;
}

function fmtScore(v) {
  if (v == null || Number.isNaN(Number(v))) return "—";
  return Number(v).toFixed(1).replace(/\.0$/, "");
}

function fmtTime(iso) {
  if (!iso) return "—";
  try {
    return new Date(iso).toLocaleTimeString("es", { hour: "2-digit", minute: "2-digit", second: "2-digit" });
  } catch {
    return "—";
  }
}

function fmtRelative(iso) {
  if (!iso) return "";
  const diff = Date.now() - new Date(iso).getTime();
  if (diff < 60000) return "ahora";
  if (diff < 3600000) return `hace ${Math.floor(diff / 60000)} min`;
  return fmtTime(iso);
}

function setPill(id, label, state) {
  const el = document.getElementById(id);
  if (!el) return;
  el.textContent = label;
  el.dataset.state = state;
}

function renderSummary(data) {
  const s = data.summary || {};
  const el = (id, val) => {
    const node = document.getElementById(id);
    if (node) node.textContent = val;
  };

  el("heval-m-responses", s.responses_confirmed != null ? `${s.responses_confirmed} / ${s.total_assigned || "—"}` : "—");
  el("heval-m-completion", fmtPct(s.completion_pct));
  el("heval-m-avg", fmtScore(s.avg_score));
  el("heval-m-active", s.active_evaluators != null ? String(s.active_evaluators) : "—");
  el("heval-m-hour", s.responses_last_hour != null ? String(s.responses_last_hour) : "—");

  setPill(
    "heval-app-status",
    data.eval_app_reachable ? "App evaluación: en línea" : "App evaluación: sin respuesta",
    data.eval_app_reachable ? "ok" : "warn",
  );
  setPill(
    "heval-db-status",
    data.success ? "Datos: conectados" : `Datos: ${data.error || "no disponibles"}`,
    data.success ? "ok" : "warn",
  );

  const updated = document.getElementById("heval-updated");
  if (updated) {
    updated.textContent = data.generated_at
      ? `Actualizado ${fmtTime(data.generated_at)} · cada ${Math.round(POLL_MS / 1000)} s`
      : "Actualizado: —";
  }
}

function renderGroups(groups) {
  const root = document.getElementById("heval-groups");
  if (!root) return;

  if (!groups?.length) {
    root.innerHTML = '<p class="control__hint">Sin grupos configurados.</p>';
    return;
  }

  root.innerHTML = groups
    .map((g) => {
      const active = g.active_evaluators || [];
      const activeHtml = active.length
        ? active
            .map(
              (a) =>
                `<span class="human-eval__active-chip" title="Última actividad ${fmtRelative(a.last_activity)}">${a.evaluator_code} · ${a.completed}/${a.total_assigned}</span>`,
            )
            .join("")
        : '<span class="human-eval__none-active">Nadie activo</span>';

      const progressPct = g.completion_pct || 0;

      return `<article class="human-eval__group-card" data-group="${g.group_code}">
        <header class="human-eval__group-head">
          <div>
            <span class="human-eval__group-code">${g.group_code.toUpperCase()}</span>
            <h3 class="human-eval__group-title">${g.group_name}</h3>
          </div>
          <a class="btn btn--ghost btn--sm human-eval__open" href="${g.public_url}" target="_blank" rel="noopener">Abrir link</a>
        </header>
        <div class="human-eval__group-stats">
          <span>${g.responses_confirmed}/${g.expected_responses} resp.</span>
          <span>·</span>
          <span>${fmtPct(progressPct)}</span>
          <span>·</span>
          <span>μ ${fmtScore(g.avg_score)}</span>
        </div>
        <div class="human-eval__bar" aria-hidden="true"><span style="width:${Math.min(100, progressPct)}%"></span></div>
        <div class="human-eval__active-row">
          <span class="human-eval__active-label">Activos (${active.length})</span>
          <div class="human-eval__active-list">${activeHtml}</div>
        </div>
      </article>`;
    })
    .join("");
}

function renderRecent(items) {
  const root = document.getElementById("heval-recent");
  if (!root) return;

  if (!items?.length) {
    root.innerHTML = '<p class="control__hint">Aún no hay calificaciones confirmadas.</p>';
    return;
  }

  root.innerHTML = `<ul class="human-eval__recent-list">${items
    .map((r) => {
      const scoreLabel =
        r.description_1_score != null && r.description_2_score != null
          ? `${r.description_1_score} / ${r.description_2_score}`
          : r.semantic_quality_score ?? "—";
      const audit =
        r.description_1_source && r.description_2_source
          ? `D1=${r.description_1_source} · D2=${r.description_2_source}`
          : "";
      return `<li class="human-eval__recent-item">
        <span class="human-eval__recent-score">${scoreLabel}</span>
        <span class="human-eval__recent-body">
          <strong>${r.evaluator_code}</strong>
          <span class="human-eval__recent-meta">${r.group_code.toUpperCase()} · ${r.video_label || "—"}${audit ? ` · ${audit}` : ""}</span>
        </span>
        <time class="human-eval__recent-time">${fmtRelative(r.submitted_at)}</time>
      </li>`;
    })
    .join("")}</ul>`;
}

function renderDashboard(data) {
  if (!data) return;
  lastPayload = data;
  renderSummary(data);
  renderGroups(data.groups);
  renderRecent(data.recent_responses);
}

function fetchDashboard() {
  return fetch("/human-eval/dashboard")
    .then((r) => (r.ok ? r.json() : null))
    .then((data) => {
      if (data) renderDashboard(data);
    })
    .catch(() => {
      setPill("heval-db-status", "Datos: error de conexión", "warn");
    });
}

function stopHumanEvalPolling() {
  if (pollTimer) {
    clearInterval(pollTimer);
    pollTimer = null;
  }
}

export function loadHumanEvalDashboard(force = false) {
  if (force || !lastPayload) fetchDashboard();
  stopHumanEvalPolling();
  pollTimer = setInterval(fetchDashboard, POLL_MS);
}

export function unloadHumanEvalDashboard() {
  stopHumanEvalPolling();
}
