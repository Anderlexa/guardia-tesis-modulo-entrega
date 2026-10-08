"""Construcción del collage numerado con layout fijo por N.

Sexto eslabón del pipeline. Toma las rutas de los frames YA numerados
y produce un único PNG con celdas homogéneas en una grilla fija
definida por N.

Layouts oficiales (no negociables)
----------------------------------
- N=3 → (1, 3) → 1 fila × 3 columnas
- N=6 → (2, 3) → 2 filas × 3 columnas
- N=9 → (3, 3) → 3 filas × 3 columnas

Reglas
------
- El orden de ``frame_paths`` se preserva: primer frame → celda superior
  izquierda, último frame → celda inferior derecha (lectura
  occidental, izquierda-derecha, arriba-abajo).
- Todas las celdas se redimensionan al tamaño del primer frame para
  garantizar homogeneidad.
- El collage se guarda como PNG; cualquier otra extensión es error.
"""

from __future__ import annotations

from pathlib import Path
from typing import Final

import cv2
import numpy as np

from config import settings
from core import CollageBuildError, get_logger
from core.utils import ensure_dir
from core.validators import validate_n


_logger = get_logger(__name__)


_GRID_LAYOUTS: Final[dict[int, tuple[int, int]]] = {
    3: (1, 3),
    6: (2, 3),
    9: (3, 3),
}
"""Tabla oficial de layouts. Coincide con `ARCHITECTURE_GUIDE.md` §4.3."""


def compute_grid_layout(n: int) -> tuple[int, int]:
    """Devuelve ``(rows, cols)`` para el layout oficial de N.

    Raises:
        CollageBuildError: si ``n`` no es soportado por la fase actual.
    """
    if n not in _GRID_LAYOUTS:
        raise CollageBuildError(
            f"N={n} no soporta layout de collage. Valores permitidos: "
            f"{sorted(_GRID_LAYOUTS.keys())}"
        )
    return _GRID_LAYOUTS[n]


def _read_cell_image(path: str | Path) -> np.ndarray:
    image = cv2.imread(str(path))
    if image is None:
        raise CollageBuildError(f"No se pudo leer la imagen del collage: {path}")
    return image


def build_collage(
    frame_paths: list[str],
    n: int,
    output_path: str | Path,
) -> str:
    """Compone un collage numerado a partir de ``frame_paths``.

    Args:
        frame_paths: rutas de los frames numerados, en el orden exacto
            en que deben aparecer en el collage (cronológico).
        n: número de celdas del collage; debe ser uno de los valores
            soportados (`settings.SUPPORTED_N`).
        output_path: ruta absoluta o relativa donde guardar el PNG.
            Debe terminar en ``.png``. Carpetas faltantes se crean.

    Returns:
        Ruta absoluta del collage generado como string.

    Raises:
        CollageBuildError: ante cualquier inconsistencia (N inválido,
            número de frames distinto a N, imagen ilegible, extensión
            inválida o fallo de escritura).
    """
    try:
        n = validate_n(n)
    except Exception as exc:
        raise CollageBuildError(f"N inválido para collage: {exc}") from exc

    if len(frame_paths) != n:
        raise CollageBuildError(
            f"Cantidad de frames inconsistente: se esperaban {n}, "
            f"se recibieron {len(frame_paths)}"
        )

    rows, cols = compute_grid_layout(n)

    output = Path(output_path)
    if output.suffix.lower() != ".png":
        raise CollageBuildError(
            f"El collage debe guardarse como .png, recibido: '{output.suffix}'"
        )

    ensure_dir(settings.COLLAGES_DIR)
    ensure_dir(output.parent)

    images = [_read_cell_image(p) for p in frame_paths]

    cell_h, cell_w = images[0].shape[:2]
    if cell_h <= 0 or cell_w <= 0:
        raise CollageBuildError(
            f"Tamaño de celda inválido derivado del primer frame: {cell_w}x{cell_h}"
        )

    normalized: list[np.ndarray] = []
    for index, image in enumerate(images):
        if image.shape[:2] != (cell_h, cell_w):
            image = cv2.resize(image, (cell_w, cell_h), interpolation=cv2.INTER_AREA)
        if image.ndim == 2:
            image = cv2.cvtColor(image, cv2.COLOR_GRAY2BGR)
        if image.shape[2] != 3:
            raise CollageBuildError(
                f"Frame con canales inesperados en posición {index}: shape={image.shape}"
            )
        normalized.append(image)

    canvas = np.zeros((rows * cell_h, cols * cell_w, 3), dtype=np.uint8)
    for index, image in enumerate(normalized):
        r, c = divmod(index, cols)
        y0, x0 = r * cell_h, c * cell_w
        canvas[y0 : y0 + cell_h, x0 : x0 + cell_w] = image

    success = cv2.imwrite(str(output), canvas)
    if not success:
        raise CollageBuildError(f"OpenCV no pudo escribir el collage: {output}")

    absolute = str(output.resolve())
    _logger.info(
        "Collage generado: n=%d layout=%dx%d size=%dx%d path=%s",
        n, rows, cols, cols * cell_w, rows * cell_h, absolute,
    )
    return absolute
