"""Cálculo de flujo óptico denso (Farneback) y scores de movimiento.

Segundo eslabón del pipeline oficial. Recibe frames ya cargados en memoria
y devuelve magnitudes de movimiento, sin tomar decisiones de selección.

Decisiones de diseño:
- Se usa exclusivamente ``cv2.calcOpticalFlowFarneback`` (flujo denso).
- El score de movimiento es la magnitud euclídea media del campo de flujo.
- Los frames pueden entrar en BGR (OpenCV nativo) o en escala de grises;
  la conversión a gris se hace internamente.

Este módulo NO selecciona frames, NO guarda nada en disco y NO conoce N.
"""

from __future__ import annotations

from typing import Final

import cv2
import numpy as np

from core import get_logger


_logger = get_logger(__name__)


_FARNEBACK_PARAMS: Final[dict[str, float | int]] = {
    "pyr_scale": 0.5,
    "levels": 3,
    "winsize": 15,
    "iterations": 3,
    "poly_n": 5,
    "poly_sigma": 1.2,
    "flags": 0,
}
"""Parámetros canónicos de Farneback recomendados por la documentación de
OpenCV. Se mantienen constantes para asegurar reproducibilidad entre runs."""


def _to_gray(frame: np.ndarray) -> np.ndarray:
    """Convierte un frame BGR a escala de grises; si ya es gris, lo devuelve."""
    if frame.ndim == 2:
        return frame
    if frame.ndim == 3 and frame.shape[2] == 3:
        return cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    raise ValueError(
        f"Frame con shape no soportado por optical_flow: {frame.shape}"
    )


def compute_dense_optical_flow(
    prev_frame: np.ndarray,
    next_frame: np.ndarray,
) -> np.ndarray:
    """Calcula el campo de flujo óptico denso entre dos frames consecutivos.

    Usa el algoritmo de Farneback con parámetros canónicos
    (``_FARNEBACK_PARAMS``).

    Returns:
        Matriz ``np.ndarray`` con shape ``(H, W, 2)`` y dtype ``float32``,
        donde la última dimensión contiene los componentes ``(fx, fy)``
        del vector de flujo por píxel.
    """
    prev_gray = _to_gray(prev_frame)
    next_gray = _to_gray(next_frame)

    flow = cv2.calcOpticalFlowFarneback(
        prev_gray,
        next_gray,
        None,
        _FARNEBACK_PARAMS["pyr_scale"],
        _FARNEBACK_PARAMS["levels"],
        _FARNEBACK_PARAMS["winsize"],
        _FARNEBACK_PARAMS["iterations"],
        _FARNEBACK_PARAMS["poly_n"],
        _FARNEBACK_PARAMS["poly_sigma"],
        _FARNEBACK_PARAMS["flags"],
    )
    return flow


def compute_motion_score(
    prev_frame: np.ndarray,
    next_frame: np.ndarray,
) -> float:
    """Devuelve un score escalar de movimiento entre dos frames.

    Score = magnitud euclídea media del vector de flujo denso de Farneback
    sobre todos los píxeles del cuadro.

    Es un valor ``>= 0``. Frames idénticos o estáticos producen scores
    cercanos a 0; cambios bruscos en la escena producen scores altos.
    """
    flow = compute_dense_optical_flow(prev_frame, next_frame)
    magnitude = np.linalg.norm(flow, axis=2)
    return float(magnitude.mean())


def compute_motion_scores(frames: list[np.ndarray]) -> list[float]:
    """Calcula scores de movimiento para todas las transiciones consecutivas.

    Convención del módulo: ``scores[i]`` corresponde al movimiento entre
    ``frames[i]`` y ``frames[i+1]``.

    Args:
        frames: lista de frames del clip en orden cronológico.

    Returns:
        Lista de longitud ``len(frames) - 1`` con los scores por
        transición. Si ``len(frames) < 2``, devuelve lista vacía
        (decisión documentada; la selección se encarga de validar que
        haya suficientes transiciones).
    """
    if len(frames) < 2:
        _logger.warning(
            "compute_motion_scores recibió %d frames; se requieren al menos 2.",
            len(frames),
        )
        return []

    scores: list[float] = []
    for i in range(len(frames) - 1):
        scores.append(compute_motion_score(frames[i], frames[i + 1]))

    _logger.info(
        "Scores de movimiento calculados: transiciones=%d min=%.4f max=%.4f mean=%.4f",
        len(scores),
        float(np.min(scores)),
        float(np.max(scores)),
        float(np.mean(scores)),
    )
    return scores
