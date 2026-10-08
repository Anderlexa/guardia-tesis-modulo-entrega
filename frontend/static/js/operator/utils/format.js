/** Utilidades de formato para la HMI. */

export function formatSeconds(value) {
  const num = Number(value);
  if (!Number.isFinite(num)) return "—";
  return num.toFixed(num >= 10 ? 1 : 2) + " s";
}

export function formatDate(iso) {
  if (!iso) return "";
  try {
    const d = new Date(iso);
    if (isNaN(d.getTime())) return iso;
    return d.toLocaleString(undefined, {
      year: "numeric", month: "short", day: "2-digit",
      hour: "2-digit", minute: "2-digit",
    });
  } catch (_) {
    return iso;
  }
}

export function shortClipId(clipId) {
  if (!clipId) return "";
  return clipId.length > 32 ? clipId.slice(0, 14) + "…" + clipId.slice(-14) : clipId;
}

export function formatPercent(value) {
  const num = Number(value);
  if (!Number.isFinite(num)) return "—";
  return Math.round(num * 100) + "%";
}

export function formatConfidence(score) {
  const num = Number(score);
  if (!Number.isFinite(num)) return "—";
  return Math.round(num * 100) + "% conf.";
}
