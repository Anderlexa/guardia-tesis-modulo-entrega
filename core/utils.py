"""Utilidades pequeñas y reutilizables del sistema guardia_tic.

Este módulo contiene helpers genéricos que NO dependen de OpenCV,
FastAPI, ni de Gemini. Su único propósito es evitar duplicar código
entre `video_pipeline/`, `ai_clients/` y `backend/`.
"""

from __future__ import annotations

import json
import logging
import uuid
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from time import perf_counter
from typing import Any, Iterator


# ---------------------------------------------------------------------------
# Sistema de archivos
# ---------------------------------------------------------------------------

def ensure_dir(path: str | Path) -> Path:
    """Asegura que el directorio exista y lo devuelve como ``Path``.

    Idempotente. Crea padres intermedios si hace falta.
    """
    directory = Path(path)
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def make_unique_name(
    prefix: str = "",
    suffix: str = "",
    ext: str = "",
) -> str:
    """Genera un nombre único con timestamp y UUID corto.

    Útil para nombrar collages, runs, carpetas por ``clip_id`` o
    artefactos intermedios.

    Args:
        prefix: prefijo opcional (por ejemplo ``"collage"`` o ``"clip"``).
        suffix: sufijo opcional.
        ext: extensión opcional, con o sin punto inicial.

    Returns:
        Cadena del tipo ``"prefix_YYYYMMDD_HHMMSS_abcdef_suffix.ext"``.
    """
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    short_uuid = uuid.uuid4().hex[:6]

    parts = [p for p in (prefix, timestamp, short_uuid, suffix) if p]
    name = "_".join(parts)

    if ext:
        normalized_ext = ext if ext.startswith(".") else f".{ext}"
        name = f"{name}{normalized_ext}"

    return name


# ---------------------------------------------------------------------------
# JSON
# ---------------------------------------------------------------------------

def save_json(path: str | Path, data: Any, *, indent: int = 2) -> Path:
    """Guarda ``data`` como JSON en ``path``, creando carpetas si hace falta.

    Usa ``ensure_ascii=False`` para preservar tildes y caracteres no-ASCII.
    """
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", encoding="utf-8") as handle:
        json.dump(data, handle, ensure_ascii=False, indent=indent)
    return target


def load_json(path: str | Path) -> Any:
    """Lee un archivo JSON. Lanza ``FileNotFoundError`` si no existe.

    Lanza ``json.JSONDecodeError`` si el archivo no es JSON válido.
    """
    source = Path(path)
    if not source.exists():
        raise FileNotFoundError(f"Archivo JSON no encontrado: {source}")
    with source.open("r", encoding="utf-8") as handle:
        return json.load(handle)


# ---------------------------------------------------------------------------
# Medición de tiempo
# ---------------------------------------------------------------------------

class TimedResult:
    """Resultado mutable expuesto por el context manager ``timed``."""

    __slots__ = ("elapsed",)

    def __init__(self) -> None:
        self.elapsed: float = 0.0


@contextmanager
def timed(
    label: str = "",
    logger: logging.Logger | None = None,
) -> Iterator[TimedResult]:
    """Context manager para medir el tiempo de un bloque de código.

    Ejemplo:
        with timed("pipeline visual", logger) as t:
            run_pipeline(...)
        print(t.elapsed)

    Si se pasa un logger, registra el tiempo en nivel ``INFO`` al salir.
    """
    result = TimedResult()
    start = perf_counter()
    try:
        yield result
    finally:
        result.elapsed = perf_counter() - start
        if logger is not None:
            tag = f" [{label}]" if label else ""
            logger.info("timed%s: %.4fs", tag, result.elapsed)
