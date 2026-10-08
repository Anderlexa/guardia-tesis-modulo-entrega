"""Post-proceso de la salida Gemini: catálogo cerrado en español."""

from __future__ import annotations

from typing import Any

from config import constants
from core.category_catalog import (
    CATEGORY_SLUG_INDETERMINADA,
    CATEGORY_SLUG_SIN_INCIDENTES,
    CANONICAL_CATEGORY_SLUGS,
    CLOSED_CATEGORY_LABELS_ES,
    slug_to_spanish_label,
    normalize_to_slug,
    spanish_label_to_slug,
)
from core.category_disambiguation import disambiguate_slug_from_context
from core.category_scoring import (
    repair_degenerate_structured_output,
    resolve_slug_from_structured_analysis,
)


def _clamp_confidence(value: Any) -> float:
    try:
        num = float(value)
    except (TypeError, ValueError):
        return 0.5
    return max(0.0, min(1.0, num))


def _build_context_text(payload: dict[str, Any]) -> str:
    parts: list[str] = []
    for key in (
        constants.JSON_KEY_JUSTIFICACION_BREVE,
        constants.JSON_KEY_DURING,
        constants.JSON_KEY_BEFORE,
        constants.JSON_KEY_AFTER,
        constants.JSON_KEY_CATEGORY,
        "categoria_probable",
    ):
        val = payload.get(key)
        if isinstance(val, str) and val.strip():
            parts.append(val)
    ev = payload.get(constants.JSON_KEY_EVIDENCIAS_CLAVE) or payload.get(
        constants.JSON_KEY_EVIDENCES
    )
    if isinstance(ev, list):
        parts.extend(str(x) for x in ev if x)
    return " ".join(parts)


def _coerce_evidences(payload: dict[str, Any]) -> list[str]:
    raw = payload.get(constants.JSON_KEY_EVIDENCIAS_CLAVE)
    if raw is None:
        raw = payload.get(constants.JSON_KEY_EVIDENCES)
    if not isinstance(raw, list):
        return []
    return [str(x).strip() for x in raw if x and str(x).strip()]


def apply_category_normalization(
    payload: dict[str, Any],
    *,
    n_frames: int | None = None,
) -> dict[str, Any]:
    """Enriquece y restringe la salida del modelo al catálogo oficial.

    - ``category`` / ``categoria_normalizada`` → etiqueta española cerrada.
    - ``category_slug`` → slug interno para métricas batch.
    - Registra si hubo corrección respecto a ``categoria_probable``.
    """
    data = dict(payload)
    context = _build_context_text(data)

    raw_probable = (
        data.get(constants.JSON_KEY_CATEGORIA_PROBABLE)
        or data.get(constants.JSON_KEY_CATEGORY)
        or ""
    )
    raw_probable = str(raw_probable).strip()

    # Prioridad: categoria_normalizada del modelo si pertenece al catálogo cerrado.
    pre_normalized = data.get(constants.JSON_KEY_CATEGORIA_NORMALIZADA)
    if isinstance(pre_normalized, str) and pre_normalized.strip():
        slug_hint = spanish_label_to_slug(pre_normalized)
        if slug_hint and slug_hint in CANONICAL_CATEGORY_SLUGS:
            slug = slug_hint
            corrected = _normalize_token_label(raw_probable) != _normalize_token_label(
                pre_normalized
            )
            reason = None if not corrected else "probable_distinto_de_normalizada"
        else:
            slug, corrected, reason = normalize_to_slug(
                pre_normalized, context_text=context
            )
    else:
        slug, corrected, reason = normalize_to_slug(
            raw_probable, context_text=context
        )

    data, slug, repaired, repair_reason = repair_degenerate_structured_output(
        data, slug, context
    )
    if repaired:
        corrected = True
        reason = repair_reason or reason

    slug, scored, score_reason = resolve_slug_from_structured_analysis(
        data, fallback_slug=slug
    )
    if scored:
        corrected = True
        reason = score_reason or reason

    senales_raw = data.get(constants.JSON_KEY_SENALES) or data.get(
        constants.JSON_KEY_SENALES_OBSERVADAS
    )
    slug, disamb, disamb_reason = disambiguate_slug_from_context(
        slug, context, senales_raw=senales_raw
    )
    if disamb:
        corrected = True
        reason = disamb_reason or reason

    if slug == CATEGORY_SLUG_SIN_INCIDENTES:
        from core.category_scoring import parse_puntuacion_clases

        punt_scores = parse_puntuacion_clases(data.get(constants.JSON_KEY_PUNT))
        if punt_scores:
            ranked = sorted(punt_scores.items(), key=lambda x: (-x[1], x[0]))
            top_slug, top_val = ranked[0]
            second_val = ranked[1][1] if len(ranked) > 1 else 0.0
            if (
                top_slug != CATEGORY_SLUG_SIN_INCIDENTES
                and top_val >= 2
                and (top_val - second_val) >= 1.0
            ):
                slug = top_slug
                corrected = True
                reason = reason or "punt_contradice_sin_incidentes"

    spanish_label = slug_to_spanish_label(slug)
    if spanish_label not in CLOSED_CATEGORY_LABELS_ES and slug != CATEGORY_SLUG_INDETERMINADA:
        spanish_label = slug_to_spanish_label(slug)

    confianza = _clamp_confidence(
        data.get(constants.JSON_KEY_CONFIANZA, data.get("confidence", 0.5))
    )

    justificacion = data.get(constants.JSON_KEY_JUSTIFICACION_BREVE)
    if not isinstance(justificacion, str) or not justificacion.strip():
        justificacion = str(data.get("explanation") or "").strip()
    if not isinstance(justificacion, str) or not justificacion.strip():
        justificacion = str(data.get(constants.JSON_KEY_DURING) or "").strip()
    if not justificacion:
        semantic = str(data.get("semantic_summary") or "").strip()
        justificacion = semantic[:280] if semantic else "Evento observado en el collage."

    evidences = _coerce_evidences(data)
    if not evidences:
        evidences = ["Secuencia visual analizada en el collage numerado."]

    trigger = data.get(constants.JSON_KEY_TRIGGER_FRAME_INDEX, 1)
    try:
        trigger = int(trigger)
    except (TypeError, ValueError):
        trigger = 1
    if n_frames is not None:
        trigger = max(1, min(n_frames, trigger))

    semantic = str(data.get("semantic_summary") or "").strip()
    before = str(data.get(constants.JSON_KEY_BEFORE) or "Sin actividad relevante previa.").strip()
    during = str(data.get(constants.JSON_KEY_DURING) or justificacion).strip()
    after = str(
        data.get(constants.JSON_KEY_AFTER)
        or (semantic if semantic and semantic != during else "")
        or "La escena queda estable tras el evento."
    ).strip()

    if raw_probable and _normalize_token_label(raw_probable) != _normalize_token_label(spanish_label):
        corrected = True
        if not reason:
            reason = "sinonimo_o_idioma_corregido"

    out: dict[str, Any] = {
        constants.JSON_KEY_CATEGORY: spanish_label,
        constants.JSON_KEY_CATEGORY_SLUG: slug,
        constants.JSON_KEY_CATEGORIA_PROBABLE: raw_probable or spanish_label,
        constants.JSON_KEY_CATEGORIA_NORMALIZADA: spanish_label,
        constants.JSON_KEY_CONFIANZA: confianza,
        constants.JSON_KEY_JUSTIFICACION_BREVE: justificacion,
        constants.JSON_KEY_NORMALIZATION_CORRECTED: bool(corrected),
        constants.JSON_KEY_NORMALIZATION_REASON: reason,
        constants.JSON_KEY_TRIGGER_FRAME_INDEX: trigger,
        constants.JSON_KEY_BEFORE: before,
        constants.JSON_KEY_DURING: during,
        constants.JSON_KEY_AFTER: after,
        constants.JSON_KEY_EVIDENCES: evidences,
        constants.JSON_KEY_EVIDENCIAS_CLAVE: evidences,
    }
    if constants.JSON_KEY_SENALES in data:
        out[constants.JSON_KEY_SENALES] = data[constants.JSON_KEY_SENALES]
    if constants.JSON_KEY_PUNT in data:
        out[constants.JSON_KEY_PUNT] = data[constants.JSON_KEY_PUNT]
    return out


def _normalize_token_label(label: str) -> str:
    from core.category_catalog import _normalize_token
    return _normalize_token(label)
