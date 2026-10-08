"""Saneamiento de estructuras JSON para almacenarlas en columnas JSONB.

PostgreSQL JSONB no admite NaN ni Infinity (no son JSON válidos). Varios
`pipeline_metadata` contienen NaN (p. ej. en `selected_prominences`). Estas
utilidades convierten recursivamente NaN/Inf en None preservando el resto.
"""
from __future__ import annotations

import math
from typing import Any


def clean_json(value: Any) -> Any:
    """Devuelve una copia con NaN/Inf -> None de forma recursiva."""
    if isinstance(value, float):
        if math.isnan(value) or math.isinf(value):
            return None
        return value
    if isinstance(value, dict):
        return {k: clean_json(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [clean_json(v) for v in value]
    return value


def safe_float(value: Any) -> float | None:
    """Convierte a float válido o None (descarta NaN/Inf y no numéricos)."""
    if value is None:
        return None
    try:
        f = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(f) or math.isinf(f):
        return None
    return f
