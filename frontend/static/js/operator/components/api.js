/** Cliente HTTP mínimo para endpoints del dashboard. */

export async function patchOperatorValidation(clipId, status, action) {
  const res = await fetch("/runs/" + encodeURIComponent(clipId) + "/validation", {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ status, action }),
  });
  if (!res.ok) {
    let detail = "No se pudo guardar la validación.";
    try {
      const err = await res.json();
      detail = err.detail || detail;
    } catch (_) { /* noop */ }
    throw new Error(detail);
  }
  return res.json();
}
