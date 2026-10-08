"""Aplicación FastAPI del sistema guardia_tic.

Punto de entrada del backend. Mantiene esta capa mínima:
- crea la instancia ``FastAPI``;
- monta archivos estáticos (HMI + collages generados);
- registra el router de ``backend.routes``.

NO contiene lógica de negocio. La orquestación vive en
``backend.services``; las rutas, en ``backend.routes``; los controllers,
en ``backend.controllers``.

Ejecución local (puerto desde ``APP_PORT`` en ``.env``; vLLM en otro puerto, p. ej. 8001):

    .\\scripts\\start_backend.ps1

    # o manual:
    uvicorn backend.app:app --reload --host 127.0.0.1 --port 8000
"""

from __future__ import annotations

import os

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from config import constants, settings

# Antes de importar rutas que abren la BD de evaluación humana.
os.environ.setdefault("SEMANTIC_EVAL_DATABASE_URL", settings.SEMANTIC_EVAL_DATABASE_URL)

from backend.routes import router
from core import get_logger


_logger = get_logger(__name__)


# Asegurar que existan TODAS las carpetas requeridas ANTES de montar
# StaticFiles, porque ``StaticFiles`` valida la existencia del directorio
# en el momento de instanciación.
settings.ensure_directories()


app = FastAPI(
    title=f"{constants.APP_DISPLAY_NAME} — backend",
    description=constants.APP_SUBTITLE,
    version="0.4.0",
)


app.mount(
    settings.STATIC_URL_PATH,
    StaticFiles(directory=str(settings.STATIC_DIR)),
    name="static",
)


app.mount(
    f"{settings.ARTIFACTS_URL_PATH}/collages",
    StaticFiles(directory=str(settings.COLLAGES_DIR)),
    name="collages",
)


app.mount(
    f"{settings.ARTIFACTS_URL_PATH}/metadata",
    StaticFiles(directory=str(settings.PIPELINE_METADATA_DIR)),
    name="metadata",
)


app.mount(
    f"{settings.ARTIFACTS_URL_PATH}/clips",
    StaticFiles(directory=str(settings.RAW_CLIPS_DIR)),
    name="clips",
)


app.mount(
    f"{settings.ARTIFACTS_URL_PATH}/motion-timelines",
    StaticFiles(directory=str(settings.MOTION_TIMELINES_DIR)),
    name="motion_timelines",
)

settings.BATCH_EVAL_DIR.mkdir(parents=True, exist_ok=True)
settings.BATCH_EXPERIMENTS_DIR.mkdir(parents=True, exist_ok=True)
app.mount(
    f"{settings.ARTIFACTS_URL_PATH}/evaluation",
    StaticFiles(directory=str(settings.BATCH_EVAL_DIR)),
    name="batch_evaluation",
)
app.mount(
    f"{settings.ARTIFACTS_URL_PATH}/experiments",
    StaticFiles(directory=str(settings.BATCH_EXPERIMENTS_DIR)),
    name="batch_experiments",
)

_resultados_dir = settings.BASE_DIR / "resultados"
_resultados_dir.mkdir(parents=True, exist_ok=True)
app.mount(
    "/resultados",
    StaticFiles(directory=str(_resultados_dir)),
    name="resultados",
)


app.include_router(router)


_logger.info(
    "FastAPI inicializada: app=%s host=%s port=%d active_model=%s",
    constants.APP_NAME, settings.APP_HOST, settings.APP_PORT, settings.ACTIVE_MODEL,
)
