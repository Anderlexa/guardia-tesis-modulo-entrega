"""Configuration for the semantic evaluation module."""
import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent

# Base de datos configurable por entorno (transición reversible a la base
# unificada). Default = guardia_tic_eval, por lo que sin variable nada cambia.
# Para apuntar a la base unificada:
#   $env:SEMANTIC_EVAL_DATABASE_URL = "postgresql+psycopg://postgres@127.0.0.1:5432/guardia_tic"
_DEFAULT_DB_URL = "postgresql+psycopg://postgres@127.0.0.1:5432/guardia_tic"
DATABASE_URL = os.environ.get("SEMANTIC_EVAL_DATABASE_URL", _DEFAULT_DB_URL)
DATABASE_URL_SYNC = DATABASE_URL

# Data sources
DATA_ROOT = PROJECT_ROOT / "data"
RAW_CLIPS_DIR = DATA_ROOT / "raw_clips" / "clips 5 segundos"
EXPERIMENTS_DIR = DATA_ROOT / "evaluation" / "experiments"
COLLAGES_DIR = DATA_ROOT / "processed" / "collages"

# Lot definitions for semantic evaluation
LOTS = {
    "lote_3": {
        "experiment_id": "n6_local_lot_03",
        "lot_number": 3,
        "n_frames": 6,
        "model_provider": "local",
        "model_name": "Qwen/Qwen2.5-VL-72B-Instruct",
        "prompt_version": "v5-incidentes-4clases-vllm72b-v3",
        "variant_id": None,
    },
    "lote_4": {
        "experiment_id": "n9_lot_04",
        "lot_number": 4,
        "n_frames": 9,
        "model_provider": "gemini",
        "model_name": "gemini-3.1-pro-preview",
        "prompt_version": "v5-incidentes-4clases-gemini31",
        "variant_id": "aufm_equal_windows",
        "variant_accuracy_pct": 97.33,
    },
}

# Evaluation structure — v3 (comparación ciega dual: local vs nube en la misma pantalla)
NUM_GROUPS = 6
EVALUATORS_PER_GROUP = 15
VIDEOS_PER_STRATUM = 10
EVAL_ITEMS_PER_GROUP = 10  # 10 videos comparativos por grupo (1 item = 2 descripciones)
ITEMS_PER_EVALUATOR = EVAL_ITEMS_PER_GROUP
TOTAL_SAMPLE_VIDEOS = VIDEOS_PER_STRATUM * NUM_GROUPS  # 60 videos base
TOTAL_EVALUATION_ITEMS = TOTAL_SAMPLE_VIDEOS  # 60 items comparativos (1 por video base)
TOTAL_EVALUATORS = NUM_GROUPS * EVALUATORS_PER_GROUP  # 90

# Semilla fija para muestreo reproducible (configurable por entorno)
SAMPLE_SEED = int(os.environ.get("EVAL_SAMPLE_SEED", "20260415"))
SAMPLE_CODE = os.environ.get("EVAL_SAMPLE_CODE", "thesis_stratified_v1")
RUBRIC_VERSION = "v3_blind_dual_score_1_10"

RUBRIC_INSTRUCTION = (
    "Califique cada descripción considerando de forma integral la interpretación "
    "semántica completa del evento observado en el video (antes, durante y después)."
)

# Compatibilidad con código que aún referencia RUBRIC_QUESTION
RUBRIC_QUESTION = RUBRIC_INSTRUCTION

# Rutas de reportes metodológicos
REPORTS_DIR = PROJECT_ROOT / "reports"
SAMPLE_REPORT_PATH = REPORTS_DIR / "sample_selection_report.md"
BLIND_EVAL_REPORT_PATH = REPORTS_DIR / "blind_evaluation_protocol.md"

# Lotes comparados: IA local (lote 3) vs nube/Gemini (lote 4)
LOCAL_LOT_KEY = "lote_3"
CLOUD_LOT_KEY = "lote_4"

# Legacy (v1 — deprecado, solo referencia)
LEGACY_NUM_GROUPS = 15
LEGACY_EVALUATORS_PER_GROUP = 6
LEGACY_VIDEOS_PER_EVALUATOR = 100
LEGACY_TOTAL_VIDEOS = 600

# UCF folder -> ground truth v2 mapping
FOLDER_TO_GT_V2 = {
    "clips Accidentes de transito": "accidentes_transito",
    "clips Disparos": "incidentes_peatonales",
    "clips Incendios provocados": "incendios",
    "clips Peleas": "incidentes_peatonales",
    "clips robos": "incidentes_peatonales",
    "clips videos normales": "sin_incidentes",
}
