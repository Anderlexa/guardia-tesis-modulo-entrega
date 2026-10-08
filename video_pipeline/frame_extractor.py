"""Persistencia en disco de los frames seleccionados por flujo óptico.

Cuarto eslabón del pipeline. NO selecciona, NO numera y NO arma collage.
Solo escribe a disco los frames que vengan ya seleccionados (en orden
cronológico) y devuelve las rutas absolutas resultantes.

Convención de nombres
---------------------
Los archivos se nombran con el ÍNDICE ORIGINAL del clip
(``frame_<original_idx>.png``) para preservar trazabilidad temporal.
La numeración visible que verá Gemini (1..N, slot del collage) se
agrega en ``overlay_numbering.py``, NO aquí.

Estructura de salida
--------------------
``data/processed/extracted_frames/<clip_id>/frame_<idx:04d>.png``
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Final

import cv2
import numpy as np

from config import settings
from core import FrameSelectionError, get_logger
from core.utils import ensure_dir


_logger = get_logger(__name__)


_CLIP_ID_PATTERN: Final[re.Pattern[str]] = re.compile(r"^[A-Za-z0-9._-]+$")
"""``clip_id`` debe ser seguro como nombre de carpeta (sin separadores)."""


def _validate_clip_id(clip_id: str) -> str:
    """Valida que ``clip_id`` sea utilizable como segmento de ruta."""
    if not isinstance(clip_id, str) or not clip_id.strip():
        raise FrameSelectionError(f"clip_id vacío o no string: {clip_id!r}")
    if not _CLIP_ID_PATTERN.match(clip_id):
        raise FrameSelectionError(
            f"clip_id contiene caracteres no permitidos: {clip_id!r}. "
            f"Solo se admiten letras, dígitos, '.', '_' y '-'."
        )
    return clip_id


def _validate_indices_against_frames(
    frames: list[np.ndarray],
    selected_indices: list[int],
) -> None:
    """Valida que los índices sean usables: no vacíos, únicos y en rango."""
    if not frames:
        raise FrameSelectionError("Lista de frames vacía: nada que extraer.")
    if not selected_indices:
        raise FrameSelectionError("selected_indices vacío: nada que extraer.")
    if len(set(selected_indices)) != len(selected_indices):
        raise FrameSelectionError(
            f"selected_indices contiene duplicados: {selected_indices}"
        )
    total = len(frames)
    out_of_range = [i for i in selected_indices if i < 0 or i >= total]
    if out_of_range:
        raise FrameSelectionError(
            f"selected_indices fuera de rango [0, {total}): {out_of_range}"
        )


def extract_selected_frames(
    frames: list[np.ndarray],
    selected_indices: list[int],
    clip_id: str,
) -> list[str]:
    """Guarda en disco los frames seleccionados y devuelve sus rutas.

    Args:
        frames: lista completa de frames del clip (orden cronológico, BGR).
        selected_indices: índices originales del clip a persistir, en el
            mismo orden cronológico que devolvió ``select_significant_frames``.
        clip_id: identificador del clip (se usa como nombre de subcarpeta).

    Returns:
        Lista de rutas absolutas (como string) en el MISMO orden que
        ``selected_indices``. La función NO reordena.

    Raises:
        FrameSelectionError: si las entradas no son consistentes.
        OSError: si OpenCV no puede escribir alguna imagen en disco.
    """
    clip_id = _validate_clip_id(clip_id)
    _validate_indices_against_frames(frames, selected_indices)

    ensure_dir(settings.EXTRACTED_FRAMES_DIR)
    clip_dir = ensure_dir(settings.EXTRACTED_FRAMES_DIR / clip_id)

    written_paths: list[str] = []
    for original_idx in selected_indices:
        out_path = clip_dir / f"frame_{original_idx:04d}.png"
        success = cv2.imwrite(str(out_path), frames[original_idx])
        if not success:
            raise OSError(
                f"OpenCV no pudo escribir el frame {original_idx} en {out_path}"
            )
        written_paths.append(str(out_path.resolve()))

    _logger.info(
        "Frames extraídos para clip_id=%s: %d archivos en %s",
        clip_id, len(written_paths), clip_dir,
    )
    return written_paths
