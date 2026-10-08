"""Numeración visible y consistente de los frames seleccionados.

Quinto eslabón del pipeline. Añade un badge ``1..N`` en la esquina
superior izquierda de cada frame. La numeración corresponde al **slot
del collage**, NO al ``frame_index`` original del clip; esto es lo que
Gemini usará después como ``trigger_frame_index``.

Convenciones
------------
- El número 1 corresponde al primer frame del collage (más antiguo
  cronológicamente);
- El número N corresponde al último frame del collage (más reciente
  cronológicamente);
- El orden cronológico ya viene garantizado por la Fase 2A.

Salida
------
``data/processed/numbered_frames/<clip_id>/frame_<slot:02d>.png``
donde ``slot`` va de 1 a N (numeración del collage).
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


_NUMBERED_FRAMES_SUBDIR: Final[str] = "numbered_frames"
"""Subcarpeta de ``settings.PROCESSED_DIR``. Promover a `config/settings.py`
en Fase 2C cuando se permita modificar configuración."""

_CLIP_ID_PATTERN: Final[re.Pattern[str]] = re.compile(r"^[A-Za-z0-9._-]+$")

_FONT: Final[int] = cv2.FONT_HERSHEY_SIMPLEX
_BADGE_BG: Final[tuple[int, int, int]] = (0, 0, 0)
_BADGE_BORDER: Final[tuple[int, int, int]] = (255, 255, 255)
_BADGE_TEXT: Final[tuple[int, int, int]] = (255, 255, 255)


def _numbered_dir_for_clip(clip_id: str) -> Path:
    if not isinstance(clip_id, str) or not clip_id.strip():
        raise FrameSelectionError(f"clip_id vacío o no string: {clip_id!r}")
    if not _CLIP_ID_PATTERN.match(clip_id):
        raise FrameSelectionError(
            f"clip_id contiene caracteres no permitidos: {clip_id!r}"
        )

    base = ensure_dir(settings.PROCESSED_DIR / _NUMBERED_FRAMES_SUBDIR)
    return ensure_dir(base / clip_id)


def _draw_number_badge(image: np.ndarray, number: int) -> np.ndarray:
    """Dibuja un badge sólido con ``number`` en la esquina superior izquierda.

    Tamaños proporcionales al ancho del frame para que el badge sea
    legible tanto en clips de baja resolución como en HD.
    """
    height, width = image.shape[:2]

    badge_side = max(48, width // 12)
    inner_pad = max(6, badge_side // 8)
    font_scale = badge_side / 48.0
    thickness = max(2, int(round(font_scale * 2)))

    text = str(number)
    (text_w, text_h), baseline = cv2.getTextSize(text, _FONT, font_scale, thickness)

    rect_w = max(badge_side, text_w + 2 * inner_pad)
    rect_h = max(badge_side, text_h + baseline + 2 * inner_pad)

    cv2.rectangle(image, (0, 0), (rect_w, rect_h), _BADGE_BG, thickness=-1)
    cv2.rectangle(image, (0, 0), (rect_w, rect_h), _BADGE_BORDER, thickness=2)

    text_x = (rect_w - text_w) // 2
    text_y = rect_h - inner_pad - baseline // 2
    cv2.putText(
        image,
        text,
        (text_x, text_y),
        _FONT,
        font_scale,
        _BADGE_TEXT,
        thickness,
        cv2.LINE_AA,
    )
    return image


def overlay_frame_numbers(frame_paths: list[str], clip_id: str) -> list[str]:
    """Genera copias numeradas de los frames extraídos.

    Args:
        frame_paths: rutas de los frames seleccionados, ya en orden
            cronológico (típicamente el output de
            ``extract_selected_frames``).
        clip_id: mismo identificador del clip (se usa como subcarpeta).

    Returns:
        Lista de rutas absolutas a las imágenes numeradas, en el MISMO
        orden de entrada. La función no reordena.

    Raises:
        FrameSelectionError: si las entradas no son consistentes o si
            alguna imagen no se puede leer.
        OSError: si OpenCV no puede escribir alguna imagen numerada.
    """
    if not frame_paths:
        raise FrameSelectionError("frame_paths vacío: nada que numerar.")

    out_dir = _numbered_dir_for_clip(clip_id)

    written: list[str] = []
    for slot_one_based, path_str in enumerate(frame_paths, start=1):
        src = Path(path_str)
        image = cv2.imread(str(src))
        if image is None:
            raise FrameSelectionError(f"No se pudo leer el frame para numerar: {src}")

        numbered = _draw_number_badge(image, slot_one_based)

        out_path = out_dir / f"frame_{slot_one_based:02d}.png"
        success = cv2.imwrite(str(out_path), numbered)
        if not success:
            raise OSError(
                f"OpenCV no pudo escribir el frame numerado {slot_one_based} en {out_path}"
            )
        written.append(str(out_path.resolve()))

    _logger.info(
        "Frames numerados para clip_id=%s: %d archivos en %s",
        clip_id, len(written), out_dir,
    )
    return written
