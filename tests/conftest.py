"""Fixtures compartidas para tests de caracterización (comportamiento actual congelado)."""

from __future__ import annotations

import numpy as np
import pytest

from config import constants


@pytest.fixture
def v5_compact_gemini_payload() -> dict:
    """Payload v5 compacto representativo (prompt v5-incidentes-4clases-gemini31)."""
    return {
        constants.JSON_KEY_SENALES: {
            "colision": False,
            "llamas": True,
            "arma": False,
            "sustraccion": False,
            "golpes": False,
            "destello": True,
        },
        constants.JSON_KEY_PUNT: [3, 0, 0, 0],
        constants.JSON_KEY_CATEGORIA_PROBABLE: "combustion",
        constants.JSON_KEY_CATEGORIA_NORMALIZADA: "incendios",
        constants.JSON_KEY_CONFIANZA: 0.88,
        constants.JSON_KEY_JUSTIFICACION_BREVE: "Llamas y humo visibles.",
        constants.JSON_KEY_EVIDENCIAS_CLAVE: ["f2:llamas", "f3:humo"],
        constants.JSON_KEY_TRIGGER_FRAME_INDEX: 2,
    }


@pytest.fixture
def legacy_narrative_payload() -> dict:
    """Salida legacy con narrativa before/during/after (sin senales/punt)."""
    return {
        constants.JSON_KEY_CATEGORY: "Robbery",
        constants.JSON_KEY_TRIGGER_FRAME_INDEX: 2,
        constants.JSON_KEY_BEFORE: "Peatones caminando con normalidad.",
        constants.JSON_KEY_DURING: "Sujeto forcejea y sustrae un objeto.",
        constants.JSON_KEY_AFTER: "La escena queda estable.",
        constants.JSON_KEY_EVIDENCES: ["Frame 2: forcejeo", "f3:sustraccion"],
        constants.JSON_KEY_CONFIANZA: 0.72,
    }


@pytest.fixture
def synthetic_motion_frames() -> list[np.ndarray]:
    """30 frames 64×64; pico de movimiento alrededor del frame 15."""
    frames: list[np.ndarray] = []
    for i in range(30):
        img = np.zeros((64, 64, 3), dtype=np.uint8)
        if i in (14, 15, 16):
            img[20:44, 20:44] = (255, 255, 255)
        frames.append(img)
    return frames


@pytest.fixture
def sample_pipeline_metadata() -> dict:
    """Metadata académica mínima como la persiste pipeline_service."""
    return {
        "clip_id": "Robbery040_x264__20260531_120000_ab12",
        "n_requested": 3,
        "selected_indices": [12, 15, 18],
        "selected_timestamps_sec": [0.48, 0.6, 0.72],
        "motion_scores": [1.2, 3.4, 2.1],
        "selected_frame_timeline": [
            {"position": 1, "frame_index": 12, "timestamp_sec": 0.48, "motion_score": 1.2},
            {"position": 2, "frame_index": 15, "timestamp_sec": 0.6, "motion_score": 3.4},
            {"position": 3, "frame_index": 18, "timestamp_sec": 0.72, "motion_score": 2.1},
        ],
        "fallback_used": False,
        "selection_strategy": constants.FRAME_SELECTION_STRATEGY_STORAGE[
            constants.FRAME_SELECTION_STRATEGY_AUFM_GLOBAL
        ],
        "selection_strategy_id": constants.FRAME_SELECTION_STRATEGY_AUFM_GLOBAL,
        "fps": 25.0,
        "frame_count": 125,
        "duration_sec": 5.0,
        "width": 320,
        "height": 240,
        "processing_timings_sec": {"optical_flow_compute_sec": 0.42},
        "motion_timeline_png_path": None,
        "collage_path": "C:/fake/collages/clip.png",
        "metadata_path": "C:/fake/pipeline_metadata/clip.json",
    }
