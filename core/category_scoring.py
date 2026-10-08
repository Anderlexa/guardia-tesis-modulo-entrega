"""Resolución de clase desde puntuación y señales estructuradas (prompt v5 compacto)."""

from __future__ import annotations

from typing import Any

from config import constants
from core.category_catalog import (
    CANONICAL_CATEGORY_SLUGS,
    CATEGORY_LABELS_ES,
    CATEGORY_SLUG_ACCIDENTES,
    CATEGORY_SLUG_INCENDIOS,
    CATEGORY_SLUG_INCIDENTES_PEATONALES,
    CATEGORY_SLUG_INDETERMINADA,
    CATEGORY_SLUG_SIN_INCIDENTES,
    EVAL_CATEGORY_SLUGS,
    slug_to_spanish_label,
    spanish_label_to_slug,
)

# Señales canónicas (uso interno en post-proceso).
_CANONICAL_SIGNAL_KEYS: tuple[str, ...] = (
    "colision_vehicular",
    "llamas_o_combustion_sostenida",
    "arma_de_fuego_o_gesto_tiro",
    "sustraccion_de_bien",
    "golpes_o_forcejeo_sin_arma",
    "destello_aislado_sin_arma",
)

# Claves cortas en JSON Gemini (campo ``senales``).
_SHORT_SIGNAL_KEYS: tuple[str, ...] = (
    "colision",
    "llamas",
    "arma",
    "sustraccion",
    "golpes",
    "destello",
)

_SIGNAL_ALIASES: dict[str, str] = {
    "colision": "colision_vehicular",
    "colision_vehicular": "colision_vehicular",
    "llamas": "llamas_o_combustion_sostenida",
    "llamas_o_combustion_sostenida": "llamas_o_combustion_sostenida",
    "arma": "arma_de_fuego_o_gesto_tiro",
    "arma_de_fuego_o_gesto_tiro": "arma_de_fuego_o_gesto_tiro",
    "sustraccion": "sustraccion_de_bien",
    "sustraccion_de_bien": "sustraccion_de_bien",
    "golpes": "golpes_o_forcejeo_sin_arma",
    "golpes_o_forcejeo_sin_arma": "golpes_o_forcejeo_sin_arma",
    "destello": "destello_aislado_sin_arma",
    "destello_aislado_sin_arma": "destello_aislado_sin_arma",
}

# Orden fijo de ``punt``: [incendios, accidentes, incidentes peatonales, sin incidentes].
_PUNT_SLUG_ORDER: tuple[str, ...] = (
    CATEGORY_SLUG_INCENDIOS,
    CATEGORY_SLUG_ACCIDENTES,
    CATEGORY_SLUG_INCIDENTES_PEATONALES,
    CATEGORY_SLUG_SIN_INCIDENTES,
)

_SCORE_LABEL_ORDER: tuple[str, ...] = tuple(
    CATEGORY_LABELS_ES[s] for s in _PUNT_SLUG_ORDER
)


def _coerce_bool(value: Any) -> bool | None:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        low = value.strip().lower()
        if low in ("true", "si", "sí", "yes", "1"):
            return True
        if low in ("false", "no", "0"):
            return False
    return None


def _parse_score_value(value: Any) -> float | None:
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None
    return max(0.0, min(3.0, num))


def parse_senales_observadas(raw: Any) -> dict[str, bool] | None:
    """Acepta ``senales`` (claves cortas) o ``senales_observadas`` (legacy)."""
    if not isinstance(raw, dict):
        return None
    out: dict[str, bool] = {}
    for key, val in raw.items():
        canonical = _SIGNAL_ALIASES.get(str(key).strip())
        if not canonical:
            continue
        coerced = _coerce_bool(val)
        if coerced is not None:
            out[canonical] = coerced
    return out if len(out) >= 3 else None


def parse_puntuacion_clases(raw: Any) -> dict[str, float] | None:
    """Acepta ``punt`` (array[4] v5 o array[5] legacy) o ``puntuacion_clases`` (objeto)."""
    if isinstance(raw, list):
        if len(raw) < 4:
            return None
        scores: dict[str, float] = {}
        for slug, value in zip(_PUNT_SLUG_ORDER, raw[:4]):
            parsed = _parse_score_value(value)
            if parsed is not None:
                scores[CATEGORY_LABELS_ES[slug]] = parsed
        return scores if len(scores) >= 3 else None

    if not isinstance(raw, dict):
        return None

    scores = {}
    for label in _SCORE_LABEL_ORDER:
        val = _parse_score_value(raw.get(label))
        if val is not None:
            scores[label] = val
    if len(scores) >= 3:
        return scores

    # Dict con slugs cortos: {"disparos": 1, "incendios_provocados": 3, ...}
    for slug in _PUNT_SLUG_ORDER:
        val = _parse_score_value(raw.get(slug))
        if val is not None:
            scores[CATEGORY_LABELS_ES[slug]] = val
    return scores if len(scores) >= 3 else None


def get_structured_from_payload(payload: dict[str, Any]) -> tuple[dict[str, bool] | None, dict[str, float] | None]:
    senales_raw = (
        payload.get(constants.JSON_KEY_SENALES)
        or payload.get(constants.JSON_KEY_SENALES_OBSERVADAS)
    )
    punt_raw = (
        payload.get(constants.JSON_KEY_PUNT)
        or payload.get(constants.JSON_KEY_PUNTUACION_CLASES)
    )
    return parse_senales_observadas(senales_raw), parse_puntuacion_clases(punt_raw)


def fill_missing_gemini_raw_fields(payload: dict[str, Any]) -> dict[str, Any]:
    """Completa campos opcionales cuando el JSON v5 llega truncado pero clasificable."""
    data = dict(payload)
    cat = str(
        data.get(constants.JSON_KEY_CATEGORIA_NORMALIZADA)
        or data.get(constants.JSON_KEY_CATEGORIA_PROBABLE)
        or "indeterminada"
    ).strip()

    if constants.JSON_KEY_CATEGORIA_NORMALIZADA not in data:
        data[constants.JSON_KEY_CATEGORIA_NORMALIZADA] = cat
    if constants.JSON_KEY_CATEGORIA_PROBABLE not in data:
        data[constants.JSON_KEY_CATEGORIA_PROBABLE] = cat
    if constants.JSON_KEY_CONFIANZA not in data:
        data[constants.JSON_KEY_CONFIANZA] = 0.5
    if constants.JSON_KEY_JUSTIFICACION_BREVE not in data:
        data[constants.JSON_KEY_JUSTIFICACION_BREVE] = (
            f"Evento observado; clase {cat}."
        )
    trigger = data.get(constants.JSON_KEY_TRIGGER_FRAME_INDEX, 1)
    try:
        trigger = int(trigger)
    except (TypeError, ValueError):
        trigger = 1
    if constants.JSON_KEY_TRIGGER_FRAME_INDEX not in data:
        data[constants.JSON_KEY_TRIGGER_FRAME_INDEX] = trigger
    if constants.JSON_KEY_EVIDENCIAS_CLAVE not in data:
        data[constants.JSON_KEY_EVIDENCIAS_CLAVE] = [f"f{trigger}:evento principal"]
    return data


def normalize_gemini_raw_payload(payload: dict[str, Any]) -> dict[str, Any]:
    """Unifica aliases legacy → formato compacto v5.1."""
    data = dict(payload)

    senales_raw = data.pop(constants.JSON_KEY_SENALES_OBSERVADAS, None)
    if senales_raw is None:
        senales_raw = data.get(constants.JSON_KEY_SENALES)
    parsed_senales = parse_senales_observadas(senales_raw)
    if parsed_senales:
        data[constants.JSON_KEY_SENALES] = {
            short: parsed_senales[canonical]
            for short, canonical in zip(_SHORT_SIGNAL_KEYS, _CANONICAL_SIGNAL_KEYS)
        }

    punt_raw = data.pop(constants.JSON_KEY_PUNTUACION_CLASES, None)
    if punt_raw is None:
        punt_raw = data.get(constants.JSON_KEY_PUNT)
    parsed_punt = parse_puntuacion_clases(punt_raw)
    if parsed_punt:
        data[constants.JSON_KEY_PUNT] = [
            int(parsed_punt.get(label, 0)) for label in _SCORE_LABEL_ORDER
        ]

    data.pop(constants.JSON_KEY_ARBITRAJE_FINAL, None)
    return fill_missing_gemini_raw_fields(data)


def _slug_from_signals(
    senales: dict[str, bool],
    scores: dict[str, float] | None = None,
) -> str | None:
    arma = senales.get("arma_de_fuego_o_gesto_tiro", False)
    llamas = senales.get("llamas_o_combustion_sostenida", False)
    colision = senales.get("colision_vehicular", False)
    sustraccion = senales.get("sustraccion_de_bien", False)
    golpes = senales.get("golpes_o_forcejeo_sin_arma", False)
    destello = senales.get("destello_aislado_sin_arma", False)

    if arma:
        return CATEGORY_SLUG_INCIDENTES_PEATONALES
    if colision:
        return CATEGORY_SLUG_ACCIDENTES
    if llamas:
        return CATEGORY_SLUG_INCENDIOS
    if sustraccion and not arma:
        return CATEGORY_SLUG_INCIDENTES_PEATONALES

    if scores:
        ranked = _slug_scores_from_puntuacion(scores)
        if ranked:
            top_slug, top_score = ranked[0]
            second = ranked[1][1] if len(ranked) > 1 else 0.0
            if (
                top_slug == CATEGORY_SLUG_INCIDENTES_PEATONALES
                and top_score >= 1.0
                and (top_score - second) >= 0.5
            ):
                return CATEGORY_SLUG_INCIDENTES_PEATONALES
            if top_slug == CATEGORY_SLUG_INCENDIOS and top_score >= 1.0 and (top_score - second) >= 0.5:
                return CATEGORY_SLUG_INCENDIOS

    if golpes and not sustraccion and not arma:
        return CATEGORY_SLUG_INCIDENTES_PEATONALES
    if destello and not arma and not llamas and not golpes:
        return CATEGORY_SLUG_ACCIDENTES
    return None


def _slug_scores_from_puntuacion(scores: dict[str, float]) -> list[tuple[str, float]]:
    ranked: list[tuple[str, float]] = []
    for label, value in scores.items():
        slug = spanish_label_to_slug(label)
        if slug and slug in CANONICAL_CATEGORY_SLUGS:
            ranked.append((slug, value))
    ranked.sort(key=lambda x: (-x[1], x[0]))
    return ranked


def _punt_array_sum(punt_raw: Any) -> float:
    if not isinstance(punt_raw, list):
        return 0.0
    total = 0.0
    for value in punt_raw[:5]:
        try:
            total += float(value)
        except (TypeError, ValueError):
            continue
    return total


def repair_degenerate_structured_output(
    payload: dict[str, Any],
    slug: str,
    context: str,
) -> tuple[dict[str, Any], str, bool, str | None]:
    """Si punt=0 o clase indeterminada, infiere punt+slug desde narrativa (piloto v4.5+)."""
    from core.category_disambiguation import infer_dominant_slug_from_context

    data = dict(payload)
    punt_raw = data.get(constants.JSON_KEY_PUNT)
    degenerate = slug == CATEGORY_SLUG_INDETERMINADA or _punt_array_sum(punt_raw) <= 0.0
    if not degenerate or not (context or "").strip():
        return data, slug, False, None

    inferred_slug, inferred_punt, reason = infer_dominant_slug_from_context(context)
    if inferred_slug == CATEGORY_SLUG_INDETERMINADA or max(inferred_punt) <= 0:
        return data, slug, False, None

    data[constants.JSON_KEY_PUNT] = inferred_punt
    data[constants.JSON_KEY_CATEGORIA_NORMALIZADA] = slug_to_spanish_label(inferred_slug)
    data[constants.JSON_KEY_CATEGORIA_PROBABLE] = (
        data.get(constants.JSON_KEY_CATEGORIA_PROBABLE)
        or data[constants.JSON_KEY_CATEGORIA_NORMALIZADA]
    )
    return data, inferred_slug, True, reason


def resolve_slug_from_structured_analysis(
    payload: dict[str, Any],
    *,
    fallback_slug: str,
) -> tuple[str, bool, str | None]:
    senales, scores = get_structured_from_payload(payload)

    if senales:
        forced = _slug_from_signals(senales, scores)
        if forced and forced != fallback_slug:
            return forced, True, "senales_forzadas"

    if not scores:
        return fallback_slug, False, None

    ranked = _slug_scores_from_puntuacion(scores)
    if not ranked:
        return fallback_slug, False, None

    top_slug, top_score = ranked[0]
    second_score = ranked[1][1] if len(ranked) > 1 else 0.0
    margin = top_score - second_score

    if top_slug == fallback_slug:
        return fallback_slug, False, None

    if margin >= 1.0:
        return top_slug, True, "punt_margen_claro"

    if (
        fallback_slug in (CATEGORY_SLUG_INCIDENTES_PEATONALES, CATEGORY_SLUG_ACCIDENTES)
        and top_slug == CATEGORY_SLUG_INCENDIOS
        and margin >= 0.5
        and top_score >= 1.0
    ):
        return top_slug, True, "punt_incendio_sobre_agresion"

    if senales and margin >= 0.5:
        signal_slug = _slug_from_signals(senales, scores)
        if signal_slug and signal_slug == top_slug:
            return top_slug, True, "punt_con_senales"

    return fallback_slug, False, None
