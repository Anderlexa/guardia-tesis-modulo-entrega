"""Validadores base del sistema guardia_tic.

Validan entradas y salidas críticas del flujo:
- ruta del clip de video;
- valor de N;
- artefacto de collage;
- payload JSON de salida.

Todas las funciones lanzan excepciones del dominio
(`core.exceptions.*`) cuando encuentran problemas, para que el backend y
la HMI puedan distinguir errores de dominio de errores genéricos.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Final

from pydantic import ValidationError

from config import constants, settings
from core.exceptions import (
    ClipReadError,
    CollageBuildError,
    FrameSelectionError,
    InvalidJSONOutputError,
)
from core.schemas import AnomalyOutputSchema


VIDEO_EXTENSIONS: Final[frozenset[str]] = frozenset(
    {".mp4", ".mov", ".avi", ".mkv", ".webm"}
)
IMAGE_EXTENSIONS: Final[frozenset[str]] = frozenset({".png", ".jpg", ".jpeg"})


def validate_clip_path(clip_path: str | Path) -> Path:
    """Valida que ``clip_path`` apunte a un archivo de video aceptado.

    Returns:
        La misma ruta como ``Path`` absoluta resuelta.

    Raises:
        ClipReadError: si el archivo no existe, no es un archivo regular,
            o tiene una extensión no soportada.
    """
    path = Path(clip_path)

    if not path.exists():
        raise ClipReadError(f"Clip no encontrado: {path}")
    if not path.is_file():
        raise ClipReadError(f"La ruta no es un archivo regular: {path}")
    if path.suffix.lower() not in VIDEO_EXTENSIONS:
        raise ClipReadError(
            f"Extensión de video no soportada: '{path.suffix}'. "
            f"Permitidas: {sorted(VIDEO_EXTENSIONS)}"
        )

    return path.resolve()


def validate_n(n: int) -> int:
    """Valida que ``n`` sea uno de los valores soportados por la fase actual.

    Raises:
        FrameSelectionError: si ``n`` no es entero o no pertenece a
            ``settings.SUPPORTED_N``.
    """
    if isinstance(n, bool) or not isinstance(n, int):
        raise FrameSelectionError(
            f"N debe ser entero, recibido: {type(n).__name__}"
        )
    if n not in settings.SUPPORTED_N:
        raise FrameSelectionError(
            f"N={n} no soportado. Valores permitidos: {settings.SUPPORTED_N}"
        )
    return n


def validate_selection_strategy(strategy: str | None) -> str:
    """Normaliza el id de estrategia de selección de frames (HMI → pipeline)."""
    raw = (strategy or constants.FRAME_SELECTION_STRATEGY_DEFAULT).strip()
    if raw in constants.FRAME_SELECTION_STRATEGY_IDS:
        return raw
    for sid, storage in constants.FRAME_SELECTION_STRATEGY_STORAGE.items():
        if raw == storage:
            return sid
    raise FrameSelectionError(
        f"Estrategia de selección no soportada: {strategy!r}. "
        f"Use uno de: {list(constants.FRAME_SELECTION_STRATEGY_IDS)}"
    )


def validate_collage_artifact(collage_path: str | Path) -> Path:
    """Valida que el collage exista en disco y sea una imagen aceptada."""
    path = Path(collage_path)

    if not path.exists():
        raise CollageBuildError(f"Collage no encontrado: {path}")
    if not path.is_file():
        raise CollageBuildError(f"La ruta del collage no es un archivo: {path}")
    if path.suffix.lower() not in IMAGE_EXTENSIONS:
        raise CollageBuildError(
            f"Extensión de collage no soportada: '{path.suffix}'. "
            f"Permitidas: {sorted(IMAGE_EXTENSIONS)}"
        )

    return path.resolve()


def validate_gemini_raw_dict(payload: Any) -> dict:
    """Valida la salida cruda de Gemini (antes de normalización de categoría)."""
    from core.category_scoring import normalize_gemini_raw_payload

    if not isinstance(payload, dict):
        raise InvalidJSONOutputError(
            f"Payload no es dict, recibido: {type(payload).__name__}"
        )

    data = normalize_gemini_raw_payload(payload)
    # Requiere al menos señales + punt o categoría explícita (v5 / legacy).
    has_structure = (
        constants.JSON_KEY_SENALES in data
        and constants.JSON_KEY_PUNT in data
    ) or constants.JSON_KEY_CATEGORIA_NORMALIZADA in data
    if not has_structure:
        raise InvalidJSONOutputError(
            "Salida sin senales/punt ni categoria_normalizada reconocible."
        )
    missing = [key for key in constants.GEMINI_RAW_OUTPUT_KEYS if key not in data]
    if missing:
        raise InvalidJSONOutputError(
            f"Faltan claves obligatorias en la salida cruda de Gemini: {missing}"
        )
    return data


def validate_anomaly_output_dict(
    payload: Any,
    *,
    n_frames: int | None = None,
) -> dict:
    """Valida salida cruda, aplica normalización de catálogo y valida esquema final."""
    from core.category_normalizer import apply_category_normalization

    if not isinstance(payload, dict):
        raise InvalidJSONOutputError(
            f"Payload no es dict, recibido: {type(payload).__name__}"
        )

    has_compact = (
        constants.JSON_KEY_SENALES in payload
        and constants.JSON_KEY_PUNT in payload
        and constants.JSON_KEY_CATEGORIA_NORMALIZADA in payload
    )
    if has_compact:
        raw = validate_gemini_raw_dict(payload)
        enriched = apply_category_normalization(raw, n_frames=n_frames)
    elif constants.JSON_KEY_CATEGORIA_PROBABLE not in payload:
        legacy_missing = [
            k for k in (
                constants.JSON_KEY_CATEGORY,
                constants.JSON_KEY_TRIGGER_FRAME_INDEX,
                constants.JSON_KEY_BEFORE,
                constants.JSON_KEY_DURING,
                constants.JSON_KEY_AFTER,
                constants.JSON_KEY_EVIDENCES,
            )
            if k not in payload
        ]
        if legacy_missing:
            raise InvalidJSONOutputError(
                f"Faltan claves en salida del modelo: {legacy_missing}"
            )
        enriched = apply_category_normalization(payload, n_frames=n_frames)
    else:
        raw = validate_gemini_raw_dict(payload)
        enriched = apply_category_normalization(raw, n_frames=n_frames)

    missing = [key for key in constants.REQUIRED_OUTPUT_KEYS if key not in enriched]
    if missing:
        raise InvalidJSONOutputError(
            f"Faltan claves tras normalización: {missing}"
        )

    try:
        validated = AnomalyOutputSchema.model_validate(enriched)
    except ValidationError as exc:
        raise InvalidJSONOutputError(
            f"Salida del modelo no cumple AnomalyOutputSchema: {exc.errors()}"
        ) from exc

    return validated.model_dump()
