"""Carga de clips de video y extracción de metadata básica.

Primer eslabón del pipeline oficial ``video -> frames -> optical flow -> ...``.
Solo se encarga de:
- validar el archivo de entrada;
- abrirlo con OpenCV;
- exponer metadata útil para etapas posteriores;
- devolver todos los frames en orden cronológico.

No hace selección, no calcula flujo óptico, no guarda en disco y no toca
ningún recurso de backend, frontend ni IA generativa.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import cv2
import numpy as np

from core import ClipReadError, get_logger
from core.validators import validate_clip_path


_logger = get_logger(__name__)


def get_video_metadata(clip_path: str | Path) -> dict[str, Any]:
    """Devuelve metadata básica del clip sin cargar todos sus frames.

    Returns:
        Diccionario con:
            - ``fps``: cuadros por segundo (float).
            - ``frame_count``: número estimado de frames totales (int).
            - ``duration_sec``: duración estimada en segundos (float).
            - ``width``: ancho del frame en píxeles (int).
            - ``height``: alto del frame en píxeles (int).
            - ``clip_path``: ruta absoluta del clip como string.

    Raises:
        ClipReadError: si el clip no se puede abrir o si los metadatos
            esenciales son inválidos.
    """
    path = validate_clip_path(clip_path)

    capture = cv2.VideoCapture(str(path))
    if not capture.isOpened():
        raise ClipReadError(f"OpenCV no pudo abrir el clip: {path}")

    try:
        fps = float(capture.get(cv2.CAP_PROP_FPS))
        frame_count = int(capture.get(cv2.CAP_PROP_FRAME_COUNT))
        width = int(capture.get(cv2.CAP_PROP_FRAME_WIDTH))
        height = int(capture.get(cv2.CAP_PROP_FRAME_HEIGHT))
    finally:
        capture.release()

    if fps <= 0:
        raise ClipReadError(f"fps inválido reportado por OpenCV ({fps}) en {path}")
    if frame_count <= 0:
        raise ClipReadError(f"frame_count inválido ({frame_count}) en {path}")
    if width <= 0 or height <= 0:
        raise ClipReadError(f"resolución inválida ({width}x{height}) en {path}")

    duration_sec = frame_count / fps

    metadata: dict[str, Any] = {
        "fps": fps,
        "frame_count": frame_count,
        "duration_sec": duration_sec,
        "width": width,
        "height": height,
        "clip_path": str(path),
    }

    _logger.info(
        "Metadata del clip leída: %s | fps=%.3f frames=%d res=%dx%d duración=%.3fs",
        path.name,
        fps,
        frame_count,
        width,
        height,
        duration_sec,
    )

    return metadata


def read_all_frames(clip_path: str | Path) -> list[np.ndarray]:
    """Lee todos los frames del clip en orden cronológico (formato BGR).

    Returns:
        Lista de ``np.ndarray`` con shape ``(H, W, 3)`` y dtype ``uint8``,
        en el mismo orden en que aparecen en el clip.

    Raises:
        ClipReadError: si el clip no se puede abrir o si no contiene frames
            válidos.
    """
    path = validate_clip_path(clip_path)

    capture = cv2.VideoCapture(str(path))
    if not capture.isOpened():
        raise ClipReadError(f"OpenCV no pudo abrir el clip: {path}")

    frames: list[np.ndarray] = []
    try:
        while True:
            ok, frame = capture.read()
            if not ok or frame is None:
                break
            frames.append(frame)
    finally:
        capture.release()

    if not frames:
        raise ClipReadError(f"El clip no contiene frames legibles: {path}")

    _logger.info("Frames cargados desde %s: total=%d", path.name, len(frames))
    return frames
