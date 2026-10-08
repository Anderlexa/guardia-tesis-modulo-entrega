"""Heurísticas de contexto para corregir confusiones frecuentes (disparos vs robos/incendios)."""

from __future__ import annotations

from typing import Any

from core.category_catalog import (
    CATEGORY_SLUG_ACCIDENTES,
    CATEGORY_SLUG_DISPAROS,
    CATEGORY_SLUG_INCENDIOS,
    CATEGORY_SLUG_INDETERMINADA,
    CATEGORY_SLUG_PELEAS,
    CATEGORY_SLUG_ROBOS,
    _KEYWORD_HINTS,
    _strip_accents,
)
from core.category_scoring import parse_senales_observadas

_SHOOTING_LEXICON: tuple[str, ...] = (
    "disparo", "disparos", "tiro", "tiros", "balacera", "tiroteo",
    "arma de fuego", "pistola", "rifle", "cartucho", "gunshot",
    "apuntar", "disparando",
)

_COLLISION_LEXICON: tuple[str, ...] = (
    "choque", "colision", "colisión", "vehiculo", "vehículo", "autobus",
    "camion", "volcad", "atropell", "impacto", "colision vehicular",
)

_HARD_GUN_PHRASES: tuple[str, ...] = (
    "pistola", "rifle", "apunt", "disparando", "cartucho", "muzzle", "gunshot", "balacera",
)

_THEFT_LEXICON: tuple[str, ...] = (
    "sustra", "arrebato", "hurto", "botin", "asalt", "theft", "mugging", "robando", "robado",
)

_THEFT_ACTION_PHRASES: tuple[str, ...] = (
    "arrebato", "hurto", "sustra", "robando", "asalt", "escapando", "huida", "arrebat",
    "mugging", "quitar", "arrebatar",
)


def _score_keywords(context: str, keywords: tuple[str, ...]) -> int:
    hay = _strip_accents(context.lower())
    return sum(1 for kw in keywords if kw in hay)


def _shooting_lexicon_score(context: str) -> int:
    return _score_keywords(context, _SHOOTING_LEXICON)


def _weapon_evidence_score(context: str) -> int:
    hay = _strip_accents(context.lower())
    if "sin arma" in hay and "arma de fuego" not in hay:
        weapon_phrases = (
            "pistola", "rifle", "disparo", "disparos", "gunshot", "balacera",
            "tiroteo", "apuntar", "muzzle",
        )
    else:
        weapon_phrases = (
            "arma visible", "arma de fuego", "pistola", "rifle", "disparo", "disparos",
            "gunshot", "balacera", "tiroteo", "apuntar", "muzzle",
        )
    return sum(1 for phrase in weapon_phrases if phrase in hay)


def _hard_gun_visible(context: str) -> bool:
    hay = _strip_accents(context.lower())
    return any(p in hay for p in _HARD_GUN_PHRASES)


_SHOOTING_NEGATION_PHRASES: tuple[str, ...] = (
    "sin dispar", "no dispar", "no hay dispar", "sin evidencia de dispar",
    "no hay evidencia de dispar", "sin arma", "no hay arma", "no hay pistola",
    "sin pistola", "sin rifle", "no se observa arma", "no se ve arma",
)


def _shooting_negated(context: str) -> bool:
    hay = _strip_accents(context.lower())
    return any(p in hay for p in _SHOOTING_NEGATION_PHRASES)


def _positive_shooting_cue(context: str) -> bool:
    """True solo con evidencia explícita de disparo (evita 'no hay ... disparos')."""
    if not context or not context.strip():
        return False
    if _shooting_negated(context):
        return False
    hay = _strip_accents(context.lower())
    if _hard_gun_visible(context):
        return True
    if any(p in hay for p in ("apunt", "disparando", "detonacion", "gesto de tiro", "balacera", "tiroteo")):
        return True
    if "disparo" in hay or "disparos" in hay:
        return True
    return _shooting_lexicon_score(context) >= 2 and _weapon_evidence_score(context) >= 1


def _flame_score(context: str) -> int:
    return _score_keywords(
        context,
        ("llama", "llamas", "combust", "quem", "fuego", "incendio", "humo denso", "propag", "ard"),
    )


def _strict_theft_score(context: str) -> int:
    """Robo con acción de sustracción/huida (no basta caja registradora sola)."""
    hay = _strip_accents(context.lower())
    return sum(1 for p in _THEFT_ACTION_PHRASES if p in hay)


def _fight_score(context: str) -> int:
    return _score_keywords(
        context,
        ("pelea", "golpe", "golpes", "empuja", "forcejeo", "peleando", "golpeando", "golpeandose"),
    )


def infer_dominant_slug_from_context(context: str) -> tuple[str, list[int], str | None]:
    """Infiere slug + punt[5] desde narrativa cuando el VLM devolvió punt=0 o indeterminada."""
    if not context or not context.strip():
        return CATEGORY_SLUG_INDETERMINADA, [0, 0, 0, 0], None

    hay = _strip_accents(context.lower())
    d = min(3, _shooting_lexicon_score(context) + _weapon_evidence_score(context))
    if _positive_shooting_cue(context):
        d = max(d, 2)
    elif _shooting_negated(context):
        d = 0
    i = min(3, _flame_score(context))
    collision_kw = _score_keywords(context, _COLLISION_LEXICON)
    vehicle_only = _score_keywords(context, ("motocicleta", "motocicletas", "vehiculo", "coche"))
    a = min(3, collision_kw + (vehicle_only if collision_kw > 0 or "choque" in hay else 0))
    p = min(3, _fight_score(context))
    r = min(3, _strict_theft_score(context))

    punt = [d, i, a, p, r]
    if max(punt) <= 0:
        return CATEGORY_SLUG_INDETERMINADA, punt, None

    order = (
        CATEGORY_SLUG_DISPAROS,
        CATEGORY_SLUG_INCENDIOS,
        CATEGORY_SLUG_ACCIDENTES,
        CATEGORY_SLUG_PELEAS,
        CATEGORY_SLUG_ROBOS,
    )
    values = [d, i, a, p, r]
    best_idx = max(range(5), key=lambda idx: (values[idx], -idx))
    slug = order[best_idx]
    if values[best_idx] < 1:
        return CATEGORY_SLUG_INDETERMINADA, punt, None
    return slug, punt, "inferencia_contexto_punt_degenerado"


def _apply_senales_overrides(
    slug: str,
    senales: dict[str, bool],
) -> tuple[str, bool, str | None]:
    arma = senales.get("arma_de_fuego_o_gesto_tiro", False)
    llamas = senales.get("llamas_o_combustion_sostenida", False)
    colision = senales.get("colision_vehicular", False)
    sustraccion = senales.get("sustraccion_de_bien", False)
    destello = senales.get("destello_aislado_sin_arma", False)

    if slug == CATEGORY_SLUG_DISPAROS and llamas and not arma:
        return CATEGORY_SLUG_INCENDIOS, True, "senales_incendio_sin_arma"

    if slug == CATEGORY_SLUG_DISPAROS and colision and not arma:
        return CATEGORY_SLUG_ACCIDENTES, True, "senales_accidente_sin_arma"

    if slug == CATEGORY_SLUG_DISPAROS and destello and not arma and not llamas:
        return CATEGORY_SLUG_ACCIDENTES, True, "senales_destello_sin_arma"

    if slug == CATEGORY_SLUG_DISPAROS and arma and llamas:
        return CATEGORY_SLUG_INCENDIOS, True, "senales_llamas_sobre_arma_dudosa"

    if slug == CATEGORY_SLUG_DISPAROS and arma and colision and not llamas:
        return CATEGORY_SLUG_ACCIDENTES, True, "senales_colision_sobre_arma_dudosa"

    if slug in (CATEGORY_SLUG_ROBOS, CATEGORY_SLUG_PELEAS) and arma:
        return CATEGORY_SLUG_DISPAROS, True, "senales_arma_sobre_agresion"

    if slug == CATEGORY_SLUG_PELEAS and sustraccion and not arma:
        return CATEGORY_SLUG_ROBOS, True, "senales_sustraccion_sobre_pelea"

    if slug == CATEGORY_SLUG_ROBOS and not sustraccion and senales.get(
        "golpes_o_forcejeo_sin_arma", False
    ) and not arma:
        return CATEGORY_SLUG_PELEAS, True, "senales_forcejeo_sin_sustraccion"

    if slug == CATEGORY_SLUG_PELEAS and llamas and not arma:
        return CATEGORY_SLUG_INCENDIOS, True, "senales_llamas_sobre_pelea"

    if (
        slug == CATEGORY_SLUG_PELEAS
        and destello
        and not colision
        and not arma
        and not llamas
    ):
        return CATEGORY_SLUG_DISPAROS, True, "senales_destello_sin_colision"

    return slug, False, None


def _recover_slug_from_indeterminada(context: str) -> tuple[str, bool, str | None]:
    """Rescata clase desde narrativa cuando el VLM eligió indeterminada por defecto."""
    if not context or not context.strip():
        return CATEGORY_SLUG_INDETERMINADA, False, None

    hay = _strip_accents(context.lower())
    theft_score = _score_keywords(context, _THEFT_LEXICON)
    shoot_score = _shooting_lexicon_score(context)
    gun_score = _weapon_evidence_score(context)
    flame_score = _flame_score(context)
    collision_score = _score_keywords(context, _COLLISION_LEXICON)
    fight_score = _fight_score(context)
    strict_theft = _strict_theft_score(context)

    if _positive_shooting_cue(context) or _hard_gun_visible(context):
        return CATEGORY_SLUG_DISPAROS, True, "recupera_disparo_desde_indeterminada"

    if flame_score >= 2 or any(p in hay for p in ("llama", "llamas", "incendio", "humo denso", "combust")):
        return CATEGORY_SLUG_INCENDIOS, True, "recupera_incendio_desde_indeterminada"

    if strict_theft >= 1 or any(p in hay for p in ("arrebato", "hurto", "robando", "escapando", "asalt")):
        return CATEGORY_SLUG_ROBOS, True, "recupera_robo_desde_indeterminada"

    if collision_score >= 2 or any(
        p in hay for p in ("choque", "colision", "colisión", "atropello", "motocicleta", "interseccion")
    ):
        if shoot_score < 1 and not any(p in hay for p in ("apunt", "dispar", "detonacion", "arma")):
            return CATEGORY_SLUG_ACCIDENTES, True, "recupera_accidente_desde_indeterminada"

    if fight_score >= 2 and strict_theft < 1 and shoot_score < 1:
        return CATEGORY_SLUG_PELEAS, True, "recupera_pelea_desde_indeterminada"

    return CATEGORY_SLUG_INDETERMINADA, False, None


def disambiguate_slug_from_context(
    slug: str,
    context: str,
    *,
    senales_raw: Any = None,
) -> tuple[str, bool, str | None]:
    """Ajusta slug usando señales estructuradas, texto narrativo y evidencias."""
    senales = parse_senales_observadas(senales_raw)
    if senales:
        slug, changed, reason = _apply_senales_overrides(slug, senales)
        if changed:
            return slug, True, reason

    if slug == CATEGORY_SLUG_INDETERMINADA:
        recovered, changed, reason = _recover_slug_from_indeterminada(context)
        if changed:
            return recovered, True, reason

    if not context or not context.strip():
        return slug, False, None

    if slug == CATEGORY_SLUG_DISPAROS and not _positive_shooting_cue(context) and not _hard_gun_visible(context):
        if _shooting_negated(context):
            inferred, _, _ = infer_dominant_slug_from_context(context)
            if inferred != CATEGORY_SLUG_DISPAROS:
                return inferred, True, "demote_disparo_negado_narrativa"
        flame_score = _flame_score(context)
        collision_score = _score_keywords(context, _COLLISION_LEXICON)
        strict_theft = _strict_theft_score(context)
        fight_score = _fight_score(context)
        if flame_score >= 2:
            return CATEGORY_SLUG_INCENDIOS, True, "demote_disparo_falso_incendio"
        if collision_score >= 2:
            return CATEGORY_SLUG_ACCIDENTES, True, "demote_disparo_falso_accidente"
        if strict_theft >= 1:
            return CATEGORY_SLUG_ROBOS, True, "demote_disparo_falso_robo"
        if fight_score >= 2:
            return CATEGORY_SLUG_PELEAS, True, "demote_disparo_falso_pelea"

    scores = {cat: _score_keywords(context, kws) for cat, kws in _KEYWORD_HINTS.items()}
    d_score = scores.get(CATEGORY_SLUG_DISPAROS, 0)
    r_score = scores.get(CATEGORY_SLUG_ROBOS, 0)
    p_score = scores.get(CATEGORY_SLUG_PELEAS, 0)
    a_score = scores.get(CATEGORY_SLUG_ACCIDENTES, 0)
    i_score = scores.get(CATEGORY_SLUG_INCENDIOS, 0)
    shoot_score = _shooting_lexicon_score(context)
    gun_score = _weapon_evidence_score(context)
    hard_gun = _hard_gun_visible(context)
    collision_score = _score_keywords(context, _COLLISION_LEXICON)
    flame_score = _flame_score(context)
    theft_score = _score_keywords(context, _THEFT_LEXICON)
    strict_theft = _strict_theft_score(context)

    if slug in (
        CATEGORY_SLUG_PELEAS,
        CATEGORY_SLUG_ROBOS,
        CATEGORY_SLUG_INDETERMINADA,
    ):
        if shoot_score >= 3 or (shoot_score >= 2 and hard_gun):
            return CATEGORY_SLUG_DISPAROS, True, "recupera_disparos_desde_agresion"
        if shoot_score >= 1 and gun_score >= 1:
            return CATEGORY_SLUG_DISPAROS, True, "recupera_disparos_lexico_leve"

    if slug == CATEGORY_SLUG_ROBOS and (
        (d_score >= 2 and d_score > r_score)
        or (shoot_score >= 2 and hard_gun)
    ):
        return CATEGORY_SLUG_DISPAROS, True, "contexto_prioriza_disparos_sobre_robo"

    if slug == CATEGORY_SLUG_PELEAS and (
        (d_score >= 2 and d_score >= p_score)
        or (shoot_score >= 2 and hard_gun)
        or (shoot_score >= 1 and gun_score >= 1)
        or (_hard_gun_visible(context) and shoot_score >= 1)
    ):
        return CATEGORY_SLUG_DISPAROS, True, "contexto_prioriza_disparos_sobre_pelea"

    if slug == CATEGORY_SLUG_ROBOS and p_score >= 2 and p_score > r_score and strict_theft < 1:
        return CATEGORY_SLUG_PELEAS, True, "contexto_prioriza_pelea_sobre_robo_falso"

    if slug == CATEGORY_SLUG_PELEAS and flame_score >= 2 and i_score >= flame_score:
        return CATEGORY_SLUG_INCENDIOS, True, "contexto_prioriza_incendio_sobre_pelea"

    # Incendio vs disparo: destello/combustión sin pistola/rifle visible.
    if slug == CATEGORY_SLUG_DISPAROS and flame_score >= 2 and not hard_gun:
        return CATEGORY_SLUG_INCENDIOS, True, "contexto_combustion_sin_arma_real"

    if slug == CATEGORY_SLUG_DISPAROS and i_score >= 2 and i_score > d_score and not hard_gun:
        return CATEGORY_SLUG_INCENDIOS, True, "contexto_prioriza_incendio_sobre_disparo"

    if slug == CATEGORY_SLUG_INCENDIOS and d_score >= 2 and d_score > i_score and flame_score < 1:
        return CATEGORY_SLUG_DISPAROS, True, "contexto_prioriza_disparo_sobre_incendio"

    if slug == CATEGORY_SLUG_ACCIDENTES and _positive_shooting_cue(context) and collision_score < 2:
        return CATEGORY_SLUG_DISPAROS, True, "contexto_apuntar_sin_choque_claro"

    if slug == CATEGORY_SLUG_DISPAROS and not hard_gun and shoot_score < 2:
        if collision_score >= 2 and a_score >= 2:
            return CATEGORY_SLUG_ACCIDENTES, True, "contexto_accidente_sin_arma_de_fuego"

    if slug == CATEGORY_SLUG_INCENDIOS and flame_score < 1 and i_score == 0:
        if a_score >= 3 and collision_score >= 2:
            return CATEGORY_SLUG_ACCIDENTES, True, "contexto_sin_llamas_claras"

    if slug == CATEGORY_SLUG_ACCIDENTES and i_score >= 2 and i_score > a_score:
        return CATEGORY_SLUG_INCENDIOS, True, "contexto_prioriza_incendio_sobre_accidente"

    if slug == CATEGORY_SLUG_PELEAS and r_score >= 2 and r_score > p_score and shoot_score < 2:
        return CATEGORY_SLUG_ROBOS, True, "contexto_prioriza_robo_sobre_pelea"

    if slug == CATEGORY_SLUG_ROBOS and p_score >= 2 and p_score > r_score and theft_score < 2:
        return CATEGORY_SLUG_PELEAS, True, "contexto_prioriza_pelea_sobre_robo"

    # v2: fuego por choque vehicular (chispa/humo corto en vía, no Arson en estructura).
    if slug == CATEGORY_SLUG_INCENDIOS and context and context.strip():
        hay = _strip_accents(context.lower())
        senales = parse_senales_observadas(senales_raw)
        colision_sig = bool(senales.get("colision_vehicular"))
        llamas_sig = bool(senales.get("llamas_o_combustion_sostenida"))
        destello_sig = bool(senales.get("destello_aislado_sin_arma"))
        collision_score = _score_keywords(context, _COLLISION_LEXICON)
        vehicle_kw = _score_keywords(
            context,
            ("vehiculo", "vehículo", "auto", "coche", "camion", "moto", "motocicleta", "carretera", "via", "trafico"),
        )
        sustained_fire = any(
            p in hay
            for p in ("propag", "ard en", "incendio en edificio", "combustion sostenida", "llamas sostenidas")
        )
        if (colision_sig or collision_score >= 2) and vehicle_kw >= 1 and not sustained_fire:
            return CATEGORY_SLUG_ACCIDENTES, True, "incendio_por_choque_vehicular_v2"
        crash_aftermath = any(
            p in hay for p in ("yace", "herida", "atropell", "volcad", "impacto", "choque")
        )
        if (
            llamas_sig
            and destello_sig
            and vehicle_kw >= 1
            and crash_aftermath
            and not sustained_fire
        ):
            return CATEGORY_SLUG_ACCIDENTES, True, "llamas_post_choque_vial_v2"

    return slug, False, None
