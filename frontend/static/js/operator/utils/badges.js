/** Sistema visual de chips: severidad, estado, proveedor, validación. */

export const PROVIDER_META = {
  gemini: { name: "Gemini", sub: "remoto" },
  local:  { name: "IA Local", sub: "Qwen2.5-VL" },
};

const SEVERITY_BY_SLUG = {
  incendios: { level: "critical", label: "Crítica" },
  accidentes_transito: { level: "high", label: "Alta" },
  incidentes_peatonales: { level: "critical", label: "Crítica" },
  sin_incidentes: { level: "low", label: "Baja" },
  indeterminada: { level: "unknown", label: "Sin clasificar" },
};

const LEGACY_SEVERITY_RULES = [
  { level: "critical", keywords: ["pelea", "asalto", "arma", "disparo", "agresión", "agresion", "incendio", "fuego"] },
  { level: "high", keywords: ["robo", "vandalismo", "persecución", "persecucion", "hurto", "accidente", "colision"] },
  { level: "medium", keywords: ["alteración", "alteracion", "disturbio", "sospech", "incidente"] },
  { level: "low", keywords: ["normal", "sin incidente", "todo normal", "tranquilo"] },
];

export function inferSeverity(category, categorySlug) {
  if (categorySlug && SEVERITY_BY_SLUG[categorySlug]) {
    return { ...SEVERITY_BY_SLUG[categorySlug], source: "taxonomy_v2_slug" };
  }
  const text = String(category || "").toLowerCase();
  if (!text || text === "—") {
    return { level: "unknown", label: "Sin clasificar", source: "unknown" };
  }
  for (const rule of LEGACY_SEVERITY_RULES) {
    if (rule.keywords.some((kw) => text.includes(kw))) {
      const labels = {
        critical: "Crítica",
        high: "Alta",
        medium: "Media",
        low: "Baja",
        unknown: "Sin clasificar",
      };
      return { level: rule.level, label: labels[rule.level], source: "legacy_keyword_label" };
    }
  }
  return { level: "medium", label: "Media", source: "legacy_keyword_label" };
}

export function inferConfidence(modelOutput, pipelineSummary) {
  if (modelOutput && typeof modelOutput.confianza === "number") {
    const c = Number(modelOutput.confianza);
    if (Number.isFinite(c)) {
      const value = Math.max(0.0, Math.min(1.0, c));
      return {
        value,
        origin: "model_confianza",
        displayPercent: Math.round(value * 100),
        label: Math.round(value * 100) + "% conf. (modelo)",
      };
    }
  }
  let score = 0.72;
  if (pipelineSummary?.fallback_used) score -= 0.12;
  const scores = pipelineSummary?.motion_scores || [];
  if (scores.length >= 2) {
    const avg = scores.reduce((a, b) => a + b, 0) / scores.length;
    const spread = Math.max(...scores) - Math.min(...scores);
    score += Math.min(0.15, avg * 0.05);
    score += Math.min(0.08, spread * 0.02);
  }
  const evCount = (modelOutput?.evidences || modelOutput?.evidencias_clave || []).length;
  if (evCount >= 3) score += 0.05;
  const value = Math.max(0.35, Math.min(0.98, score));
  return {
    value,
    origin: "heuristic_motion",
    displayPercent: Math.round(value * 100),
    label: Math.round(value * 100) + "% conf. (estimada)",
  };
}

export function recommendedAction(severityLevel) {
  const map = {
    critical: "Escalar de inmediato y revisar clip en vivo si la cámara sigue activa.",
    high:     "Confirmar incidente y notificar al supervisor de turno.",
    medium:   "Revisar evidencia visual antes de escalar.",
    low:      "Registrar como observación; no requiere escalamiento.",
    unknown:  "Esperar confirmación del operador tras revisar evidencia.",
  };
  return map[severityLevel] || map.unknown;
}

export function applyProviderTag(el, provider, providerMeta) {
  if (!el) return;
  el.classList.remove("provider-tag--gemini", "provider-tag--local", "provider-tag--unknown");
  const prov = providerMeta?.provider || provider;
  const name = providerMeta?.display_name
    || (prov === "gemini" ? "Gemini" : prov === "local" ? "IA Local" : "Sin huella");
  const sub = providerMeta?.display_sub || providerMeta?.model_id || "";
  if (prov === "gemini") {
    el.classList.add("provider-tag--gemini");
  } else if (prov === "local") {
    el.classList.add("provider-tag--local");
  } else {
    el.classList.add("provider-tag--unknown");
  }
  el.textContent = sub ? name + " · " + sub : name;
  el.title = providerMeta?.model_label || sub || name;
  el.hidden = false;
}

export function applySeverityChip(el, severity) {
  if (!el) return;
  el.hidden = false;
  el.className = "chip chip--severity chip--severity-" + (severity?.level || "unknown");
  el.textContent = severity?.label || "Sin clasificar";
}

export function applyStatusChip(el, state, label) {
  if (!el) return;
  el.className = "chip chip--status chip--status-" + state;
  el.textContent = label;
}

export function applyValidationChip(el, validation) {
  if (!el) return;
  const map = {
    pending:     { cls: "chip--validation-pending", text: "Pendiente" },
    confirmed:   { cls: "chip--validation-confirmed", text: "Confirmado" },
    false_alarm: { cls: "chip--validation-false", text: "Falsa alarma" },
    ambiguous:   { cls: "chip--validation-ambiguous", text: "Ambiguo" },
  };
  const item = map[validation] || map.pending;
  el.className = "chip chip--validation " + item.cls;
  el.textContent = item.text;
}
