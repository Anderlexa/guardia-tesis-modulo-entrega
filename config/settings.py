"""Configuración global del sistema guardia_tic.

Fuente única de verdad para:
- rutas absolutas del proyecto y de los artefactos generados;
- valores soportados de N y N por defecto;
- host y puerto del backend local;
- modelo activo (Gemini en esta fase, VLM local en la siguiente);
- lectura segura de variables desde `.env`.

Este módulo NO debe contener lógica de negocio. Solo configuración
reutilizable e idempotente.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Iterable

# ---------------------------------------------------------------------------
# Carga de variables de entorno
# ---------------------------------------------------------------------------

BASE_DIR: Path = Path(__file__).resolve().parent.parent
"""Raíz del repositorio. Todas las rutas absolutas se derivan de aquí."""


def _load_project_dotenv() -> None:
    """Carga ``.env`` sin pisar variables ya definidas (p. ej. API key del sistema).

    Las entradas vacías en ``.env`` (``GEMINI_API_KEY=``) se ignoran para no
    anular ``GEMINI_API_KEY`` / ``GOOGLE_API_KEY`` del entorno de Windows.
    """
    path = BASE_DIR / ".env"
    if not path.is_file():
        return
    from dotenv import dotenv_values

    for key, value in dotenv_values(path).items():
        if value is None or not str(value).strip():
            continue
        if os.environ.get(key, "").strip():
            continue
        os.environ[key] = str(value).strip()


_load_project_dotenv()


# ---------------------------------------------------------------------------
# Helpers internos para leer variables de entorno con tipos seguros
# ---------------------------------------------------------------------------

def _get_env(name: str, default: str) -> str:
    """Devuelve la variable de entorno `name` o `default` si está vacía o ausente."""
    value = os.getenv(name)
    if value is None or value.strip() == "":
        return default
    return value.strip()


def _resolve_secret_env(*names: str) -> str:
    """Primera variable no vacía entre ``names`` (sistema o proceso)."""
    for name in names:
        value = os.getenv(name)
        if value is not None and value.strip():
            return value.strip()
    return ""


def _get_int_env(name: str, default: int) -> int:
    """Devuelve la variable de entorno `name` como entero, con fallback seguro."""
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        return int(raw.strip())
    except ValueError:
        return default


def _get_float_env(name: str, default: float) -> float:
    """Devuelve la variable de entorno `name` como float, con fallback seguro."""
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        return float(raw.strip())
    except ValueError:
        return default


# ---------------------------------------------------------------------------
# Rutas absolutas del proyecto
# ---------------------------------------------------------------------------

DATA_DIR: Path = BASE_DIR / "data"

RAW_CLIPS_DIR: Path = DATA_DIR / "raw_clips"
PROCESSED_DIR: Path = DATA_DIR / "processed"
EXTRACTED_FRAMES_DIR: Path = PROCESSED_DIR / "extracted_frames"
COLLAGES_DIR: Path = PROCESSED_DIR / "collages"
GEMINI_RAW_DIR: Path = PROCESSED_DIR / "gemini_raw"
GEMINI_JSON_DIR: Path = PROCESSED_DIR / "gemini_json"
OLLAMA_RAW_DIR: Path = PROCESSED_DIR / "ollama_raw"
PIPELINE_METADATA_DIR: Path = PROCESSED_DIR / "pipeline_metadata"
MOTION_TIMELINES_DIR: Path = PROCESSED_DIR / "motion_timelines"
LOGS_DIR: Path = PROCESSED_DIR / "logs"
NUMBERED_FRAMES_DIR: Path = PROCESSED_DIR / "numbered_frames"
METADATA_DIR: Path = DATA_DIR / "metadata"
TEMP_DIR: Path = DATA_DIR / "temp"

# Gráfica AUFM: generación en paralelo al resto del pipeline visual (sigue visible en HMI).
MOTION_TIMELINE_PARALLEL: bool = _get_env("MOTION_TIMELINE_PARALLEL", "true").lower() in (
    "1",
    "true",
    "yes",
    "on",
)

# Dataset de evaluación masiva (300 clips en 6 subcarpetas de categoría).
BATCH_CLIPS_FOLDER_NAME: str = _get_env(
    "BATCH_CLIPS_FOLDER",
    "clips 5 segundos",
)
BATCH_CLIPS_ROOT: Path = RAW_CLIPS_DIR / BATCH_CLIPS_FOLDER_NAME
BATCH_EVAL_CLIP_COUNT: int = _get_int_env("BATCH_EVAL_CLIP_COUNT", 300)
"""Clips planificados por lote completo (6 carpetas × 50)."""
BATCH_EVAL_DIR: Path = DATA_DIR / "evaluation" / "batch"
BATCH_EXPERIMENTS_DIR: Path = DATA_DIR / "evaluation" / "experiments"
BATCH_COMPARISON_DIR: Path = DATA_DIR / "evaluation" / "comparison"

FRONTEND_DIR: Path = BASE_DIR / "frontend"
TEMPLATES_DIR: Path = FRONTEND_DIR / "templates"
STATIC_DIR: Path = FRONTEND_DIR / "static"


# ---------------------------------------------------------------------------
# Rutas públicas servidas por FastAPI
# ---------------------------------------------------------------------------

STATIC_URL_PATH: str = "/static"
"""Prefijo URL bajo el cual se monta ``STATIC_DIR`` (CSS, JS, img de la HMI)."""

ARTIFACTS_URL_PATH: str = "/artifacts"
"""Prefijo URL bajo el cual se exponen artefactos generados servibles
(p. ej. ``{ARTIFACTS_URL_PATH}/collages/<file>.png``)."""


# ---------------------------------------------------------------------------
# Parámetros del pipeline visual
# ---------------------------------------------------------------------------

SUPPORTED_N: list[int] = [3, 6, 9]
"""Valores permitidos de N para selección de frames y layout de collage."""

_FALLBACK_DEFAULT_N: int = 6

_raw_default_n: int = _get_int_env("DEFAULT_N", _FALLBACK_DEFAULT_N)
DEFAULT_N: int = _raw_default_n if _raw_default_n in SUPPORTED_N else _FALLBACK_DEFAULT_N
"""N por defecto. Si el valor del entorno no es soportado, se corrige al fallback."""

RECOMMENDED_BATCH_N: int = 6
"""N recomendado para la próxima corrida baseline Gemini (evaluación 300 clips).

Sigue admitiéndose N=3 y N=9; este valor solo documenta la recomendación académica
sin eliminar las demás opciones."""


# ---------------------------------------------------------------------------
# Parámetros del servidor local
# ---------------------------------------------------------------------------

APP_HOST: str = _get_env("APP_HOST", "127.0.0.1")
APP_PORT: int = _get_int_env("APP_PORT", 8000)

# Evaluación humana semántica (app 8100 + panel HMI 8000)
EVAL_PUBLIC_BASE_URL: str = _get_env("EVAL_PUBLIC_BASE_URL", "https://eval.guardiatic.xyz")
"""URL pública de la app de calificación."""

EVAL_APP_LOCAL_URL: str = _get_env("EVAL_APP_LOCAL_URL", "http://127.0.0.1:8100")
"""URL local para comprobar si la app 8100 responde."""

SEMANTIC_EVAL_DATABASE_URL: str = _get_env(
    "SEMANTIC_EVAL_DATABASE_URL",
    "postgresql+psycopg://postgres@127.0.0.1:5432/guardia_tic",
)
"""PostgreSQL compartido con la app de evaluación semántica (8100)."""

EVAL_ACTIVE_WINDOW_MINUTES: int = _get_int_env("EVAL_ACTIVE_WINDOW_MINUTES", 10)
"""Ventana para considerar un evaluador «activo» según last_activity."""


# ---------------------------------------------------------------------------
# Modelo activo y credenciales
# ---------------------------------------------------------------------------

ACTIVE_MODEL: str = _get_env("ACTIVE_MODEL", "local_vlm")
"""Identificador del modelo activo: ``local_vlm`` o ``gemini``."""

GEMINI_API_KEY: str = _resolve_secret_env("GEMINI_API_KEY", "GOOGLE_API_KEY")
"""Clave Gemini: ``.env``, variables de usuario/sistema Windows o ``GOOGLE_API_KEY``."""

GEMINI_MODEL_NAME: str = _get_env("GEMINI_MODEL_NAME", "gemini-3.1-pro-preview")
"""Modelo Gemini multimodal por defecto. Configurable vía ``.env``."""

GEMINI_SAFETY_MODE: str = _get_env("GEMINI_SAFETY_MODE", "surveillance").lower()
"""Umbrales de seguridad para análisis de CCTV (collages con eventos violentos).

Valores:
- ``surveillance`` (default): ``BLOCK_ONLY_HIGH``; si aún bloquea, reintento con ``none``.
- ``none``: sin bloqueo por categoría (solo para evaluación controlada en tesis).
- ``default``: política estricta del SDK (suele fallar en disparos/peleas/robos).
"""

GEMINI_MAX_RETRIES: int = _get_int_env("GEMINI_MAX_RETRIES", 3)
"""Reintentos por llamada en ``gemini_client`` ante 429/red."""

BATCH_GEMINI_MAX_RETRIES: int = _get_int_env("BATCH_GEMINI_MAX_RETRIES", 5)
"""Reintentos por clip en lote batch (incluye esperas largas si hay cuota 429)."""

BATCH_GEMINI_INTER_CLIP_DELAY_SEC: float = _get_float_env(
    "BATCH_GEMINI_INTER_CLIP_DELAY_SEC", 2.0
)
BATCH_GEMINI_RETRY_DELAY_SEC: float = _get_float_env("BATCH_GEMINI_RETRY_DELAY_SEC", 8.0)
BATCH_GEMINI_QUOTA_RETRY_DELAY_SEC: float = _get_float_env(
    "BATCH_GEMINI_QUOTA_RETRY_DELAY_SEC", 90.0
)
BATCH_GEMINI_QUOTA_RETRY_MAX_SEC: float = _get_float_env(
    "BATCH_GEMINI_QUOTA_RETRY_MAX_SEC", 300.0
)
BATCH_GEMINI_COOLDOWN_EVERY_N: int = _get_int_env("BATCH_GEMINI_COOLDOWN_EVERY_N", 15)
BATCH_GEMINI_COOLDOWN_SEC: float = _get_float_env("BATCH_GEMINI_COOLDOWN_SEC", 30.0)

GEMINI_TEMPERATURE: float = _get_float_env("GEMINI_TEMPERATURE", 0.05)
"""Temperatura de generación (0.0–1.0). Baja = clasificación cerrada más estable."""

GEMINI_TOP_P: float = _get_float_env("GEMINI_TOP_P", 0.80)
"""Nucleus sampling para Gemini. Valores moderados reducen variabilidad léxica."""

GEMINI_MAX_OUTPUT_TOKENS: int = _get_int_env("GEMINI_MAX_OUTPUT_TOKENS", 4096)
"""Límite de tokens de salida (3.1 Pro puede truncar JSON corto si el límite es bajo). 0 = sin límite."""


# ---------------------------------------------------------------------------
# Proveedor activo
# ---------------------------------------------------------------------------

ACTIVE_MODEL_PROVIDER: str = _get_env("ACTIVE_MODEL_PROVIDER", "local")
"""Selector de proveedor consumido por ``ai_clients.local_adapter``.

Valores válidos:
- ``"local"``  → servicio local compatible con vLLM u Ollama.
- ``"gemini"`` → API remota Gemini (comparación experimental).

Cualquier otro valor provoca ``ConfigurationError`` en el adaptador.
"""

LOCAL_INFERENCE_BACKEND: str = _get_env("LOCAL_INFERENCE_BACKEND", "vllm").lower()
"""``vllm`` usa API compatible con OpenAI; ``ollama`` usa API Ollama local."""

VLLM_BASE_URL: str = _get_env("VLLM_BASE_URL", "http://127.0.0.1:8001/v1")
VLLM_API_KEY: str = _get_env("VLLM_API_KEY", "")
VLLM_MODEL: str = _get_env("VLLM_MODEL", "Qwen/Qwen2.5-VL-72B-Instruct")
VLLM_TEMPERATURE: float = _get_float_env("VLLM_TEMPERATURE", 0.0)
VLLM_TOP_P: float = _get_float_env("VLLM_TOP_P", 0.85)
VLLM_MAX_TOKENS: int = _get_int_env("VLLM_MAX_TOKENS", 1536)
VLLM_SEED: int = _get_int_env("VLLM_SEED", 42)
VLLM_ADDENDUM_VERSION: int = _get_int_env("VLLM_ADDENDUM_VERSION", 3)
"""Anexo visual VLLM (1–3). Calibración iter_06–09: v3 + temp 0 / top_p 0.85."""

_DEFAULT_OLLAMA_MODEL = "qwen2.5vl:7b"

OLLAMA_SERVICE_PORT: int = _get_int_env("OLLAMA_SERVICE_PORT", 11435)

OLLAMA_BASE_URL: str = (
    _get_env("OLLAMA_BASE_URL", "")
    or _get_env("OLLAMA_URL", f"http://127.0.0.1:{OLLAMA_SERVICE_PORT}")
)
"""Base URL del servicio Ollama."""

OLLAMA_URL: str = OLLAMA_BASE_URL
"""Alias retrocompatible de ``OLLAMA_BASE_URL``."""

OLLAMA_MODEL: str = (
    _get_env("OLLAMA_MODEL", "")
    or _get_env("DEFAULT_OLLAMA_MODEL", _DEFAULT_OLLAMA_MODEL)
)

OLLAMA_READ_TIMEOUT_SEC: float = _get_float_env("OLLAMA_READ_TIMEOUT_SEC", 600.0)
"""Timeout de lectura HTTP hacia Ollama (segundos)."""

OLLAMA_NUM_CTX: int = _get_int_env("OLLAMA_NUM_CTX", 8192)
"""Contexto máximo por petición (evitar 128k: deja poco espacio en GPU)."""

OLLAMA_NUM_PREDICT: int = _get_int_env("OLLAMA_NUM_PREDICT", 2048)
"""Tokens máximos de salida por inferencia (JSON estructurado del collage)."""

OLLAMA_TEMPERATURE: float = _get_float_env("OLLAMA_TEMPERATURE", 0.05)
"""Temperatura Ollama (alineada a Gemini conservador)."""

OLLAMA_UNIFIED_STAGE: bool = _get_env("OLLAMA_UNIFIED_STAGE", "false").lower() in (
    "1",
    "true",
    "yes",
    "on",
)
"""Si True, una sola llamada con prompt compacto tipo Gemini (recomendado tras piloto v4.6)."""

OLLAMA_TWO_STAGE: bool = _get_env("OLLAMA_TWO_STAGE", "true").lower() in (
    "1",
    "true",
    "yes",
    "on",
)
"""Si True y UNIFIED=false: clasificación + interpretación en dos llamadas."""

DEFAULT_OLLAMA_MODEL: str = OLLAMA_MODEL
"""Alias retrocompatible de ``OLLAMA_MODEL``."""


# ---------------------------------------------------------------------------
# Batch evaluación — IA local
# ---------------------------------------------------------------------------

BATCH_LOCAL_INTER_CLIP_DELAY_SEC: float = _get_float_env(
    "BATCH_LOCAL_INTER_CLIP_DELAY_SEC", 3.0
)
"""Pausa entre clips para liberar GPU y evitar colas en Ollama."""

BATCH_LOCAL_COOLDOWN_EVERY_N: int = _get_int_env("BATCH_LOCAL_COOLDOWN_EVERY_N", 10)
"""Cada N clips, pausa larga adicional."""

BATCH_LOCAL_COOLDOWN_SEC: float = _get_float_env("BATCH_LOCAL_COOLDOWN_SEC", 20.0)

BATCH_LOCAL_MAX_RETRIES: int = _get_int_env("BATCH_LOCAL_MAX_RETRIES", 2)

BATCH_LOCAL_RETRY_DELAY_SEC: float = _get_float_env("BATCH_LOCAL_RETRY_DELAY_SEC", 15.0)

BATCH_LOCAL_ESTIMATED_SEC_PER_CLIP: float = _get_float_env(
    "BATCH_LOCAL_ESTIMATED_SEC_PER_CLIP", 90.0
)
"""Estimación para UI (2 inferencias Ollama + pipeline)."""


# ---------------------------------------------------------------------------
# Directorios que el sistema necesita disponibles al arrancar
# ---------------------------------------------------------------------------

_REQUIRED_DIRECTORIES: tuple[Path, ...] = (
    RAW_CLIPS_DIR,
    BATCH_CLIPS_ROOT,
    BATCH_EVAL_DIR,
    BATCH_EXPERIMENTS_DIR,
    BATCH_COMPARISON_DIR,
    PROCESSED_DIR,
    EXTRACTED_FRAMES_DIR,
    COLLAGES_DIR,
    NUMBERED_FRAMES_DIR,
    GEMINI_RAW_DIR,
    GEMINI_JSON_DIR,
    OLLAMA_RAW_DIR,
    PIPELINE_METADATA_DIR,
    MOTION_TIMELINES_DIR,
    LOGS_DIR,
    METADATA_DIR,
    TEMP_DIR,
)


def ensure_directories(directories: Iterable[Path] = _REQUIRED_DIRECTORIES) -> None:
    """Crea idempotentemente los directorios necesarios para la ejecución.

    Pensado para invocarse al arrancar el backend o el pipeline visual.
    No falla si los directorios ya existen.
    """
    for directory in directories:
        directory.mkdir(parents=True, exist_ok=True)


def is_supported_n(n: int) -> bool:
    """Indica si ``n`` está dentro de los valores soportados (``SUPPORTED_N``)."""
    return n in SUPPORTED_N
