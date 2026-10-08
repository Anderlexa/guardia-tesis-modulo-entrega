"""Normalización y persistencia de la salida JSON del modelo.

Wrapper delgado sobre ``core.validators.validate_anomaly_output_dict``.
La lógica de validación NO se duplica aquí; este módulo solo:

1. invoca el validador del núcleo;
2. opcionalmente persiste el JSON normalizado a disco;
3. registra la operación en logs.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from config import settings
from core import InvalidJSONOutputError, get_logger
from core.utils import ensure_dir, save_json
from core.validators import validate_anomaly_output_dict


_logger = get_logger(__name__)


def normalize_anomaly_output(
    parsed_json: Any,
    *,
    clip_id: str | None = None,
    persist: bool = True,
    n_frames: int | None = None,
) -> dict:
    """Valida la salida del modelo contra el contrato oficial y la persiste.

    Args:
        parsed_json: payload ya parseado a dict (típicamente la salida
            de ``extract_json_from_model_response``).
        clip_id: identificador del run para nombrar el archivo
            persistido. Si es ``None`` y ``persist=True``, se usa
            ``"unknown"``.
        persist: si ``True``, guarda el JSON normalizado en
            ``data/processed/gemini_json/<clip_id>__<timestamp>.json``.

    Returns:
        Diccionario validado y normalizado conforme a ``AnomalyOutputSchema``.

    Raises:
        InvalidJSONOutputError: si el payload no cumple el contrato JSON
            oficial (delegado a ``validate_anomaly_output_dict``).
    """
    normalized = validate_anomaly_output_dict(parsed_json, n_frames=n_frames)

    if persist:
        ensure_dir(settings.GEMINI_JSON_DIR)
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        name = clip_id or "unknown"
        target = (settings.GEMINI_JSON_DIR / f"{name}__{timestamp}.json").resolve()
        save_json(target, normalized)
        _logger.info(
            "JSON normalizado persistido: clip_id=%s path=%s",
            name, target,
        )
    else:
        _logger.info("JSON normalizado (no persistido): clip_id=%s", clip_id)

    return normalized
