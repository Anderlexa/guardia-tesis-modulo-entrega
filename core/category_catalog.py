"""Catálogo v2 (4 incidentes de seguridad) + mapeo legacy UCF para métricas y carpetas."""

from __future__ import annotations

import re
import unicodedata
from typing import Final

# ---------------------------------------------------------------------------
# Taxonomía v2 (salida del modelo y métricas de evaluación sobre 300 clips)
# ---------------------------------------------------------------------------

TAXONOMY_VERSION: Final[str] = "v2_incidentes_4clases"

CATEGORY_SLUG_INCENDIOS: Final[str] = "incendios"
CATEGORY_SLUG_ACCIDENTES: Final[str] = "accidentes_transito"
CATEGORY_SLUG_INCIDENTES_PEATONALES: Final[str] = "incidentes_peatonales"
CATEGORY_SLUG_SIN_INCIDENTES: Final[str] = "sin_incidentes"
CATEGORY_SLUG_INDETERMINADA: Final[str] = "indeterminada"

EVAL_CATEGORY_SLUGS: Final[tuple[str, ...]] = (
    CATEGORY_SLUG_INCENDIOS,
    CATEGORY_SLUG_ACCIDENTES,
    CATEGORY_SLUG_INCIDENTES_PEATONALES,
    CATEGORY_SLUG_SIN_INCIDENTES,
)

# Alias: lotes nuevos y contrato cerrado del modelo.
CANONICAL_CATEGORY_SLUGS: Final[tuple[str, ...]] = EVAL_CATEGORY_SLUGS

CATEGORY_LABELS_ES: Final[dict[str, str]] = {
    CATEGORY_SLUG_INCENDIOS: "incendios",
    CATEGORY_SLUG_ACCIDENTES: "accidentes de transito",
    CATEGORY_SLUG_INCIDENTES_PEATONALES: "incidentes peatonales",
    CATEGORY_SLUG_SIN_INCIDENTES: "sin incidentes catalogizados",
    CATEGORY_SLUG_INDETERMINADA: "indeterminada",
}

CLOSED_CATEGORY_LABELS_ES: Final[tuple[str, ...]] = tuple(
    CATEGORY_LABELS_ES[s] for s in EVAL_CATEGORY_SLUGS
)

# ---------------------------------------------------------------------------
# Slugs legacy (carpetas UCF + predicciones de lotes antiguos)
# ---------------------------------------------------------------------------

LEGACY_SLUG_DISPAROS: Final[str] = "disparos"
LEGACY_SLUG_INCENDIOS: Final[str] = "incendios_provocados"
LEGACY_SLUG_ACCIDENTES: Final[str] = "accidentes_transito"
LEGACY_SLUG_PELEAS: Final[str] = "peleas"
LEGACY_SLUG_ROBOS: Final[str] = "robos"

LEGACY_CATEGORY_SLUGS: Final[tuple[str, ...]] = (
    LEGACY_SLUG_DISPAROS,
    LEGACY_SLUG_INCENDIOS,
    LEGACY_SLUG_ACCIDENTES,
    LEGACY_SLUG_PELEAS,
    LEGACY_SLUG_ROBOS,
)

LEGACY_TO_EVAL_SLUG: Final[dict[str, str]] = {
    LEGACY_SLUG_DISPAROS: CATEGORY_SLUG_INCIDENTES_PEATONALES,
    LEGACY_SLUG_PELEAS: CATEGORY_SLUG_INCIDENTES_PEATONALES,
    LEGACY_SLUG_ROBOS: CATEGORY_SLUG_INCIDENTES_PEATONALES,
    LEGACY_SLUG_INCENDIOS: CATEGORY_SLUG_INCENDIOS,
    LEGACY_SLUG_ACCIDENTES: CATEGORY_SLUG_ACCIDENTES,
    CATEGORY_SLUG_SIN_INCIDENTES: CATEGORY_SLUG_SIN_INCIDENTES,
}

# Tabla explícita legacy → v2 (lectura humana + evaluación; no reemplazar por búsqueda ciega).
LEGACY_V2_COMPATIBILITY_TABLE: Final[tuple[dict[str, str], ...]] = (
    {
        "legacy_slug": LEGACY_SLUG_DISPAROS,
        "legacy_folder_hint": "Disparos",
        "v2_slug": CATEGORY_SLUG_INCIDENTES_PEATONALES,
        "v2_label_es": CATEGORY_LABELS_ES[CATEGORY_SLUG_INCIDENTES_PEATONALES],
        "mapping_reason": "agrupacion_peatonal_ucf",
        "eval_equivalent": "true",
    },
    {
        "legacy_slug": LEGACY_SLUG_PELEAS,
        "legacy_folder_hint": "Peleas",
        "v2_slug": CATEGORY_SLUG_INCIDENTES_PEATONALES,
        "v2_label_es": CATEGORY_LABELS_ES[CATEGORY_SLUG_INCIDENTES_PEATONALES],
        "mapping_reason": "agrupacion_peatonal_ucf",
        "eval_equivalent": "true",
    },
    {
        "legacy_slug": LEGACY_SLUG_ROBOS,
        "legacy_folder_hint": "Robos",
        "v2_slug": CATEGORY_SLUG_INCIDENTES_PEATONALES,
        "v2_label_es": CATEGORY_LABELS_ES[CATEGORY_SLUG_INCIDENTES_PEATONALES],
        "mapping_reason": "agrupacion_peatonal_ucf",
        "eval_equivalent": "true",
    },
    {
        "legacy_slug": LEGACY_SLUG_INCENDIOS,
        "legacy_folder_hint": "Incendios provocados",
        "v2_slug": CATEGORY_SLUG_INCENDIOS,
        "v2_label_es": CATEGORY_LABELS_ES[CATEGORY_SLUG_INCENDIOS],
        "mapping_reason": "renombre_slug_v2",
        "eval_equivalent": "true",
    },
    {
        "legacy_slug": LEGACY_SLUG_ACCIDENTES,
        "legacy_folder_hint": "Accidentes tránsito",
        "v2_slug": CATEGORY_SLUG_ACCIDENTES,
        "v2_label_es": CATEGORY_LABELS_ES[CATEGORY_SLUG_ACCIDENTES],
        "mapping_reason": "slug_igual_v2",
        "eval_equivalent": "true",
    },
    {
        "legacy_slug": CATEGORY_SLUG_SIN_INCIDENTES,
        "legacy_folder_hint": "Videos normales",
        "v2_slug": CATEGORY_SLUG_SIN_INCIDENTES,
        "v2_label_es": CATEGORY_LABELS_ES[CATEGORY_SLUG_SIN_INCIDENTES],
        "mapping_reason": "sin_cambio",
        "eval_equivalent": "true",
    },
)

_AMBIGUOUS_NONE: Final[frozenset[str]] = frozenset({
    "none", "ninguno", "normal", "no_event", "sin_evento",
    "illegal_entry", "camera_tampering", "public_urination",
    "accidental_fall", "sin_incidente",
})

_ALIAS_GROUPS: Final[dict[str, tuple[str, ...]]] = {
    CATEGORY_SLUG_INCENDIOS: (
        "incendios", "incendio", "incendios_provocados", "fuego",
        "fire", "arson", "flames", "burning", "fire_incident", "smoke_release",
    ),
    CATEGORY_SLUG_ACCIDENTES: (
        "accidentes_transito", "accidente", "accidentes",
        "accidente_de_trafico", "accidente_de_transito",
        "traffic_accident", "traffic", "crash", "collision", "transito",
        "car_accident", "road_accidents", "roadaccidents",
    ),
    CATEGORY_SLUG_INCIDENTES_PEATONALES: (
        "incidentes_peatonales", "incidente_peatonal", "peatonal",
        "disparos", "disparo", "shooting", "gunshot", "peleas", "pelea",
        "fighting", "fight", "robos", "robo", "robbery", "theft", "mugging",
        "assault", "brawl", "tiroteo", "balacera",
    ),
    CATEGORY_SLUG_SIN_INCIDENTES: (
        "sin_incidentes", "sin_incidentes_catalogizados",
        "sin incidentes catalogizados", "sin_incidente_catalogizado",
        "normal", "normales", "videos_normales", "no_incident",
        "routine", "sin_alerta",
    ),
}

_KEYWORD_HINTS: Final[dict[str, tuple[str, ...]]] = {
    CATEGORY_SLUG_INCENDIOS: (
        "incendio", "fuego", "llama", "quem", "arson", "humo denso", "fire",
    ),
    CATEGORY_SLUG_ACCIDENTES: (
        "colision", "choque", "vehiculo", "coche", "crash", "accidente", "transito",
    ),
    CATEGORY_SLUG_INCIDENTES_PEATONALES: (
        "disparo", "pistola", "pelea", "golpe", "robo", "hurto", "arma", "forcejeo",
        "robbery", "fighting", "shooting",
    ),
    CATEGORY_SLUG_SIN_INCIDENTES: (
        "sin incidente", "todo normal", "tranquilo", "sin alerta", "rutina",
        "peatones caminando", "sin agresion",
    ),
}


def _strip_accents(text: str) -> str:
    normalized = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in normalized if not unicodedata.combining(ch))


def _normalize_token(raw: str | None) -> str:
    if raw is None:
        return ""
    text = _strip_accents(str(raw).strip().lower())
    text = re.sub(r"[\s\-]+", "_", text)
    return re.sub(r"[^a-z0-9_]", "", text)


def _build_synonym_map() -> dict[str, str]:
    out: dict[str, str] = {}
    for slug, aliases in _ALIAS_GROUPS.items():
        for alias in aliases:
            out[_normalize_token(alias)] = slug
    for leg, ev in LEGACY_TO_EVAL_SLUG.items():
        out[_normalize_token(leg)] = ev
    return out


SYNONYM_TO_SLUG: Final[dict[str, str]] = _build_synonym_map()


def slug_to_spanish_label(slug: str | None) -> str:
    if slug is None:
        return CATEGORY_LABELS_ES[CATEGORY_SLUG_INDETERMINADA]
    ev = slug_to_eval_slug(slug)
    return CATEGORY_LABELS_ES.get(ev, CATEGORY_LABELS_ES[CATEGORY_SLUG_INDETERMINADA])


def spanish_label_to_slug(label: str | None) -> str | None:
    if not label:
        return None
    token = _normalize_token(label)
    if token in SYNONYM_TO_SLUG:
        return SYNONYM_TO_SLUG[token]
    for slug, spanish in CATEGORY_LABELS_ES.items():
        if slug == CATEGORY_SLUG_INDETERMINADA:
            continue
        if _normalize_token(spanish) == token:
            return slug
    return None


def slug_to_eval_slug(slug_or_label: str | None) -> str:
    """Mapea slug/etiqueta legacy o v2 al slug de evaluación v2."""
    if not slug_or_label:
        return CATEGORY_SLUG_INDETERMINADA
    token = _normalize_token(slug_or_label)
    if not token:
        return CATEGORY_SLUG_INDETERMINADA
    if token in LEGACY_TO_EVAL_SLUG:
        return LEGACY_TO_EVAL_SLUG[token]
    if token in SYNONYM_TO_SLUG:
        mapped = SYNONYM_TO_SLUG[token]
        if mapped in EVAL_CATEGORY_SLUGS:
            return mapped
        return LEGACY_TO_EVAL_SLUG.get(mapped, mapped)
    if token in EVAL_CATEGORY_SLUGS:
        return token
    slug_es = spanish_label_to_slug(slug_or_label)
    if slug_es and slug_es in EVAL_CATEGORY_SLUGS:
        return slug_es
    return CATEGORY_SLUG_INDETERMINADA


def normalize_to_slug(
    raw: str | None,
    *,
    context_text: str | None = None,
) -> tuple[str, bool, str | None]:
    """``(slug_v2, fue_corregida, motivo)`` — salida siempre en taxonomía v2."""
    token = _normalize_token(raw)
    if not token or token in _AMBIGUOUS_NONE:
        slug = _resolve_from_context(context_text)
        if slug:
            return slug, True, "inferida_por_contexto_semantico"
        return CATEGORY_SLUG_INDETERMINADA, True, "sin_categoria_valida"

    if token in SYNONYM_TO_SLUG:
        slug = slug_to_eval_slug(SYNONYM_TO_SLUG[token])
        corrected = slug_to_eval_slug(token) != slug or token != _normalize_token(slug)
        return slug, corrected, None if not corrected else "sinonimo_mapeado"

    if token in EVAL_CATEGORY_SLUGS:
        return token, False, None

    if token in LEGACY_CATEGORY_SLUGS:
        return LEGACY_TO_EVAL_SLUG[token], True, "legacy_mapeado_a_v2"

    slug_from_es = spanish_label_to_slug(raw)
    if slug_from_es and slug_from_es != CATEGORY_SLUG_INDETERMINADA:
        return slug_from_es, True, "etiqueta_espanol_mapeada"

    slug = _resolve_from_context(context_text)
    if slug:
        return slug, True, f"fuera_catalogo_por_contexto:{token}"

    return CATEGORY_SLUG_INDETERMINADA, True, f"fuera_catalogo:{token}"


def _resolve_from_context(context_text: str | None) -> str | None:
    if not context_text:
        return None
    hay = _strip_accents(context_text.lower())
    scores: dict[str, int] = {s: 0 for s in EVAL_CATEGORY_SLUGS}
    for slug, keywords in _KEYWORD_HINTS.items():
        for kw in keywords:
            if kw in hay:
                scores[slug] += 1
    best = max(scores, key=scores.get)
    if scores[best] > 0:
        return best
    return None


def category_from_folder_name(folder_name: str) -> str:
    """Slug legacy por carpeta (trazabilidad UCF)."""
    lowered = _strip_accents(folder_name.lower())
    if "normal" in lowered:
        return CATEGORY_SLUG_SIN_INCIDENTES
    hints = (
        ("disparo", LEGACY_SLUG_DISPAROS),
        ("incendio", LEGACY_SLUG_INCENDIOS),
        ("accidente", LEGACY_SLUG_ACCIDENTES),
        ("transito", LEGACY_SLUG_ACCIDENTES),
        ("trafico", LEGACY_SLUG_ACCIDENTES),
        ("pelea", LEGACY_SLUG_PELEAS),
        ("robo", LEGACY_SLUG_ROBOS),
    )
    for hint, slug in hints:
        if hint in lowered:
            return slug
    slug, _, _ = normalize_to_slug(folder_name)
    if slug in EVAL_CATEGORY_SLUGS:
        return slug
    return CATEGORY_SLUG_INDETERMINADA


def ground_truth_eval_from_folder(folder_name: str) -> str:
    """GT para métricas v2 (300 clips)."""
    return slug_to_eval_slug(category_from_folder_name(folder_name))


def canonicalize_for_metrics(label: str | None) -> str:
    """Slug v2 determinista para matriz de confusión y accuracy."""
    return slug_to_eval_slug(label)


def categories_match_canonical(ground_truth_slug: str, predicted: str | None) -> bool:
    expected = canonicalize_for_metrics(ground_truth_slug)
    got = canonicalize_for_metrics(predicted)
    if got == CATEGORY_SLUG_INDETERMINADA:
        return False
    return got == expected


def categories_match(ground_truth_slug: str, predicted: str | None) -> bool:
    return categories_match_canonical(ground_truth_slug, predicted)


# Alias legacy (post-proceso interno hasta migración total de category_disambiguation).
CATEGORY_SLUG_DISPAROS = LEGACY_SLUG_DISPAROS
CATEGORY_SLUG_PELEAS = LEGACY_SLUG_PELEAS
CATEGORY_SLUG_ROBOS = LEGACY_SLUG_ROBOS
