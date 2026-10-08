"""Extracción tolerante de JSON desde respuestas de modelos generativos.

Los modelos generativos a veces devuelven JSON envuelto en bloques
fenced (``` ```), con texto explicativo antes/después, o con varios
objetos concatenados. Este módulo intenta extraer el PRIMER objeto JSON
válido siguiendo una estrategia ordenada:

1. Bloque ```json ... ```.
2. Bloque ``` ... ``` genérico que contenga un dict.
3. La respuesta completa, si ya es JSON puro.
4. El mejor objeto ``{...}`` balanceado (evita confundir ``senales`` anidado con la raíz).
5. Reparación v5 compacto / legacy si el JSON está truncado.

NO valida contra ``AnomalyOutputSchema``. Esa es responsabilidad de
``ai_clients.json_normalizer``.
"""

from __future__ import annotations

import json
import re
from typing import Final

from config import constants
from core import InvalidJSONOutputError


_FENCED_JSON_PATTERNS: Final[tuple[re.Pattern[str], ...]] = (
    re.compile(r"```json\s*(\{.*?\})\s*```", re.DOTALL | re.IGNORECASE),
    re.compile(r"```\s*(\{.*?\})\s*```", re.DOTALL),
)


def _parse_or_raise(candidate: str) -> dict:
    """Intenta parsear ``candidate`` como dict JSON. Lanza si falla."""
    try:
        parsed = json.loads(candidate)
    except json.JSONDecodeError as exc:
        raise InvalidJSONOutputError(f"JSON no parseable: {exc}") from exc

    if not isinstance(parsed, dict):
        raise InvalidJSONOutputError(
            f"El JSON parseado no es un objeto (dict), sino "
            f"{type(parsed).__name__}."
        )
    return parsed


_SIGNAL_ONLY_KEYS: Final[frozenset[str]] = frozenset({
    "colision", "llamas", "arma", "sustraccion", "golpes", "destello",
    "colision_vehicular", "llamas_o_combustion_sostenida",
    "arma_de_fuego_o_gesto_tiro", "sustraccion_de_bien",
    "golpes_o_forcejeo_sin_arma", "destello_aislado_sin_arma",
})


def _find_balanced_objects(text: str) -> list[str]:
    """Lista todos los ``{...}`` balanceados en ``text``."""
    objects: list[str] = []
    cursor = text.find("{")
    while cursor != -1:
        depth = 0
        in_string = False
        escape = False
        for i in range(cursor, len(text)):
            ch = text[i]
            if escape:
                escape = False
                continue
            if in_string:
                if ch == "\\":
                    escape = True
                elif ch == '"':
                    in_string = False
                continue
            if ch == '"':
                in_string = True
                continue
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    objects.append(text[cursor : i + 1])
                    break
        cursor = text.find("{", cursor + 1)
    return objects


def _score_payload_candidate(parsed: dict) -> int:
    """Prioriza el objeto raíz del collage (no el dict interno de ``senales``)."""
    if not parsed:
        return 0
    keys = set(parsed.keys())
    if keys and keys <= _SIGNAL_ONLY_KEYS:
        return 0
    score = 0
    if "categoria_normalizada" in parsed:
        score += 10
    if "senales" in parsed or "senales_observadas" in parsed:
        score += 6
    if "punt" in parsed or "puntuacion_clases" in parsed:
        score += 6
    if "categoria_probable" in parsed:
        score += 2
    if "justificacion_breve" in parsed:
        score += 2
    if "evidencias_clave" in parsed:
        score += 1
    return score


def _pick_best_balanced_object(text: str) -> dict | None:
    best: dict | None = None
    best_score = 0
    for candidate in _find_balanced_objects(text):
        try:
            parsed = _parse_or_raise(candidate)
        except InvalidJSONOutputError:
            continue
        score = _score_payload_candidate(parsed)
        if score > best_score:
            best_score = score
            best = parsed
    return best


def _strip_generation_artifacts(raw_text: str) -> str:
    """Elimina tokens de control y texto posterior a un JSON de Ollama."""
    text = raw_text.strip()
    im_end = "<|" + "im_end|>"
    im_start = "<|" + "im_start|>"
    for marker in ("<|endoftext|>", im_end, im_start):
        if marker in text:
            text = text.split(marker, 1)[0].strip()
    return text


def extract_json_from_model_response(raw_text: str) -> dict:
    """Extrae el primer dict JSON razonable desde la respuesta del modelo.

    Args:
        raw_text: texto crudo devuelto por el modelo.

    Returns:
        Diccionario JSON parseado. NO validado contra ningún schema.

    Raises:
        InvalidJSONOutputError: si la entrada está vacía, no es string,
            o no contiene ningún objeto JSON parseable.
    """
    if not isinstance(raw_text, str):
        raise InvalidJSONOutputError(
            f"raw_text debe ser str, recibido {type(raw_text).__name__}"
        )
    if not raw_text.strip():
        raise InvalidJSONOutputError("Respuesta del modelo vacía.")

    raw_text = _strip_generation_artifacts(raw_text)

    for pattern in _FENCED_JSON_PATTERNS:
        match = pattern.search(raw_text)
        if match:
            try:
                return _parse_or_raise(match.group(1))
            except InvalidJSONOutputError:
                continue

    try:
        return _parse_or_raise(raw_text.strip())
    except InvalidJSONOutputError:
        pass

    best = _pick_best_balanced_object(raw_text)
    if best is not None:
        return best

    repaired = _repair_truncated_v5_compact(raw_text)
    if repaired is not None:
        return repaired

    repaired = _repair_truncated_anomaly_object(raw_text)
    if repaired is not None:
        return repaired

    repaired = _repair_truncated_array_field(raw_text, "evidencias_clave")
    if repaired is not None:
        return repaired
    repaired = _repair_truncated_array_field(raw_text, "evidences")
    if repaired is not None:
        return repaired

    raise InvalidJSONOutputError(
        "No se encontró ningún objeto JSON parseable en la respuesta del modelo."
    )


_MAX_QUOTED_FIELD_CHARS: int = 1400
"""Límite blando para campos string extraídos de JSON truncado.

Se sube respecto al valor histórico para permitir mejor explicación
semántica (before/during/after) sin inflar demasiado la reparación.
"""


def _extract_quoted_field(text: str, key: str) -> str | None:
    """Lee un campo string, incluso si la comilla de cierre falta (JSON truncado)."""
    closed = re.search(
        rf'"{re.escape(key)}"\s*:\s*"((?:[^"\\]|\\.)*)"',
        text,
        re.DOTALL,
    )
    if closed:
        return closed.group(1).strip()
    open_ = re.search(rf'"{re.escape(key)}"\s*:\s*"(.*)$', text, re.DOTALL)
    if not open_:
        return None
    raw = open_.group(1)
    for stop in ('",\n', '",', '"\n', '"'):
        if stop in raw:
            raw = raw.split(stop, 1)[0]
    return raw.strip()[:_MAX_QUOTED_FIELD_CHARS] or None


def _extract_number_field(text: str, key: str) -> float | int | None:
    match = re.search(rf'"{re.escape(key)}"\s*:\s*([0-9]+(?:\.[0-9]+)?)', text)
    if not match:
        return None
    value = match.group(1)
    return int(value) if "." not in value else float(value)


def _repair_truncated_v5_compact(text: str) -> dict | None:
    """Reconstruye salida v5.1 truncada (sin cierre ``}`` o sin evidencias)."""
    if '"senales"' not in text and '"senales_observadas"' not in text:
        return None

    punt: list[int] | None = None
    punt_match = re.search(r'"punt"\s*:\s*\[([0-9,\s]+)\]', text)
    if punt_match:
        try:
            punt = [int(x.strip()) for x in punt_match.group(1).split(",") if x.strip()]
        except ValueError:
            punt = None

    cat_norm = _extract_quoted_field(text, "categoria_normalizada")
    if (not cat_norm or len(cat_norm) < 3) and punt and len(punt) >= 4:
        v2_labels = constants.PUNT_V2_CLASS_LABELS
        idx = max(range(min(4, len(punt))), key=lambda i: punt[i])
        cat_norm = v2_labels[idx]
    elif (not cat_norm or len(cat_norm) < 3) and punt and len(punt) >= 5:
        labels = (
            "disparos",
            "incendios provocados",
            "accidentes de transito",
            "peleas",
            "robos",
        )
        cat_norm = labels[max(range(5), key=lambda i: punt[i])]

    if not cat_norm or len(cat_norm) < 3:
        return None

    senales: dict[str, bool] | None = None
    senales_match = re.search(
        r'"(?:senales|senales_observadas)"\s*:\s*(\{[^{}]+\})',
        text,
    )
    if senales_match:
        try:
            raw_senales = json.loads(senales_match.group(1))
            if isinstance(raw_senales, dict):
                senales = {str(k): bool(v) for k, v in raw_senales.items()}
        except json.JSONDecodeError:
            senales = None

    cat_prob = _extract_quoted_field(text, "categoria_probable") or cat_norm
    conf_raw = _extract_number_field(text, "confianza")
    confianza = float(conf_raw) if conf_raw is not None else 0.5
    justif = (
        _extract_quoted_field(text, "justificacion_breve")
        or f"Incidente clasificado como {cat_norm}."
    )
    trigger_raw = _extract_number_field(text, "trigger_frame_index")
    trigger = int(trigger_raw) if trigger_raw is not None else 1

    evidences: list[str] = []
    arr_match = re.search(r'"evidencias_clave"\s*:\s*\[', text)
    if arr_match:
        body = text[arr_match.end() :]
        for item_match in re.finditer(r'"((?:[^"\\]|\\.)*)"', body):
            item = item_match.group(1).strip()
            if not item or len(item) > 220:
                break
            evidences.append(item)
            if len(evidences) >= 4:
                break
    if not evidences:
        evidences = [f"f{trigger}:incidente principal"]

    payload: dict = {
        "categoria_probable": cat_prob,
        "categoria_normalizada": cat_norm,
        "confianza": confianza,
        "justificacion_breve": justif,
        "evidencias_clave": evidences,
        "trigger_frame_index": trigger,
    }
    if senales:
        payload["senales"] = senales
    if punt and len(punt) >= 4:
        payload["punt"] = punt[:4] if len(punt) < 5 else punt[:5]
    return payload


def _repair_truncated_anomaly_object(text: str) -> dict | None:
    """Reconstruye JSON de Gemini cortado por ``max_output_tokens`` u otra causa."""
    if '"categoria_normalizada"' not in text or not text.lstrip().startswith("{"):
        return None

    cat_norm = _extract_quoted_field(text, "categoria_normalizada")
    if not cat_norm or len(cat_norm) < 3:
        return None

    cat_prob = _extract_quoted_field(text, "categoria_probable") or cat_norm
    conf_raw = _extract_number_field(text, "confianza")
    confianza = float(conf_raw) if conf_raw is not None else 0.5
    justif = (
        _extract_quoted_field(text, "justificacion_breve")
        or "Evento visible en el collage."
    )
    trigger_raw = _extract_number_field(text, "trigger_frame_index")
    trigger = int(trigger_raw) if trigger_raw is not None else 1
    before = _extract_quoted_field(text, "before") or "Sin evento destacado."
    during = _extract_quoted_field(text, "during") or justif
    after = _extract_quoted_field(text, "after") or during

    evidences: list[str] = []
    arr_match = re.search(r'"evidencias_clave"\s*:\s*\[', text)
    if arr_match:
        body = text[arr_match.end() :]
        for item_match in re.finditer(r'"((?:[^"\\]|\\.)*)"', body):
            item = item_match.group(1).strip()
            if not item or len(item) > 260:
                break
            evidences.append(item)
            if len(evidences) >= 6:
                break
    if not evidences:
        evidences = [f"Evento en fotograma {trigger}"]

    slug = cat_norm.lower().replace(" ", "_")
    return {
        "category": cat_norm,
        "category_slug": slug,
        "categoria_probable": cat_prob,
        "categoria_normalizada": cat_norm,
        "confianza": confianza,
        "justificacion_breve": justif,
        "trigger_frame_index": trigger,
        "before": before,
        "during": during,
        "after": after,
        "evidences": evidences,
        "evidencias_clave": evidences,
        "normalization_corrected": False,
        "normalization_reason": None,
    }


def _repair_truncated_array_field(text: str, array_key: str) -> dict | None:
    """Cierra JSON truncado en un array (``evidences`` / ``evidencias_clave``)."""
    if f'"{array_key}"' not in text:
        return None
    match = re.search(rf'\s*"{re.escape(array_key)}"\s*:\s*\[', text)
    if not match:
        return None
    prefix = text[: match.start()].rstrip().rstrip(",")
    if not prefix.startswith("{"):
        return None

    arr_body = text[match.end() :]
    items: list[str] = []
    for item_match in re.finditer(r'"((?:[^"\\]|\\.)*)"', arr_body):
        item = item_match.group(1).strip()
        if not item or len(item) > 260:
            break
        if items and item == items[-1]:
            break
        items.append(item)
        if len(items) >= 6:
            break
    if not items:
        return None

    tail = (
        f', "{array_key}": {json.dumps(items, ensure_ascii=False)}, '
        f'"evidencias_clave": {json.dumps(items, ensure_ascii=False)}, '
        '"evidences": '
        f"{json.dumps(items, ensure_ascii=False)}, "
        '"normalization_corrected": false, "normalization_reason": null}'
    )
    if array_key == "evidences":
        tail = (
            f', "evidences": {json.dumps(items, ensure_ascii=False)}, '
            f'"evidencias_clave": {json.dumps(items, ensure_ascii=False)}, '
            '"normalization_corrected": false, "normalization_reason": null}'
        )
    try:
        return json.loads(prefix + tail)
    except json.JSONDecodeError:
        return None


def _repair_ollama_truncated_object(text: str) -> dict | None:
    """Cierra JSON truncado típico de Qwen (``evidences`` sin ``]``/``}``)."""
    return _repair_truncated_array_field(text, "evidences")
