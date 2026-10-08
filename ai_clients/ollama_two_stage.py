"""Inferencia Ollama en dos etapas (clasificación + interpretación).

Qwen2.5-VL en Ollama degrada con prompts largos o JSON muy grande.
Este flujo replica la intención de Gemini v4.3 compacto:
1) Clasificar con ``senales`` + ``punt`` + etiqueta cerrada.
2) Narrar ``before``/``during``/``after`` con la clase ya fijada.
"""

from __future__ import annotations

import json
from typing import Any

from config import settings
from core import get_logger
from core.prompts import (
    build_ollama_classify_prompt,
    build_ollama_interpret_prompt,
)

from .ollama_schemas import build_ollama_classify_schema, build_ollama_interpret_schema
from .ollama_client import analyze_collage_with_ollama
from .response_parser import extract_json_from_model_response


_logger = get_logger(__name__)


def _merge_stage_payloads(
    classify: dict[str, Any],
    interpret: dict[str, Any],
) -> dict[str, Any]:
    merged = dict(classify)
    for key in (
        "justificacion_breve",
        "before",
        "during",
        "after",
        "evidencias_clave",
        "evidences",
        "categoria_probable",
    ):
        if key in interpret and interpret[key] not in (None, "", []):
            merged[key] = interpret[key]
    cat = merged.get("categoria_normalizada")
    if cat:
        merged["categoria_probable"] = merged.get("categoria_probable") or str(cat)
    return merged


def analyze_collage_ollama_two_stage(
    collage_path: str,
    *,
    n_frames: int,
    clip_id: str | None = None,
    persist: bool = True,
) -> str:
    """Dos llamadas a Ollama; devuelve JSON crudo unificado (str)."""
    classify_prompt = build_ollama_classify_prompt(n_frames)
    classify_raw = analyze_collage_with_ollama(
        collage_path,
        classify_prompt,
        clip_id=clip_id,
        persist=persist,
        schema_json=build_ollama_classify_schema(),
        use_ollama_json_mode=True,
    )
    classify_json = extract_json_from_model_response(classify_raw)

    cat = str(
        classify_json.get("categoria_normalizada")
        or classify_json.get("category")
        or "indeterminada"
    ).strip()
    classify_json.setdefault(
        "categoria_probable",
        classify_json.get("categoria_probable") or cat,
    )
    try:
        conf = float(classify_json.get("confianza", 0.5))
    except (TypeError, ValueError):
        conf = 0.5
    try:
        trigger = int(classify_json.get("trigger_frame_index", 1))
    except (TypeError, ValueError):
        trigger = 1
    trigger = max(1, min(trigger, n_frames))

    senales_raw = classify_json.get("senales") or {}
    senales_short: dict[str, bool] = {}
    if isinstance(senales_raw, dict):
        for key in ("colision", "llamas", "arma", "sustraccion", "golpes", "destello"):
            val = senales_raw.get(key)
            if isinstance(val, bool):
                senales_short[key] = val
    punt_raw = classify_json.get("punt")
    punt_list: list[int] | None = None
    if isinstance(punt_raw, list) and len(punt_raw) >= 5:
        try:
            punt_list = [int(float(x)) for x in punt_raw[:5]]
        except (TypeError, ValueError):
            punt_list = None

    interpret_prompt = build_ollama_interpret_prompt(
        n_frames,
        categoria_normalizada=cat,
        confianza=conf,
        trigger_frame_index=trigger,
        senales=senales_short or None,
        punt=punt_list,
    )
    interpret_raw = analyze_collage_with_ollama(
        collage_path,
        interpret_prompt,
        clip_id=clip_id,
        persist=False,
        schema_json=build_ollama_interpret_schema(),
        use_ollama_json_mode=False,
    )
    interpret_json = extract_json_from_model_response(interpret_raw)
    merged = _merge_stage_payloads(classify_json, interpret_json)

    _logger.info(
        "Ollama two-stage OK: clip=%s categoria=%s conf=%.2f trigger=%d",
        clip_id or collage_path,
        cat,
        conf,
        trigger,
    )
    return json.dumps(merged, ensure_ascii=False)
