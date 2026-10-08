"""Configuración central del backend unificado (PostgreSQL).

Fuente única de configuración para la capa de datos: conexión, rutas a
fuentes de datos en disco y flags de migración. Lee variables desde el
`.env` de la raíz sin pisar valores ya definidos en el sistema operativo.
"""
from __future__ import annotations

import os
from pathlib import Path
from dataclasses import dataclass, field

try:
    from dotenv import dotenv_values
except Exception:  # pragma: no cover
    dotenv_values = None  # type: ignore

BASE_DIR: Path = Path(__file__).resolve().parent.parent.parent

# Mapeo carpeta legacy UCF -> ground truth v2 (idéntico al usado por la app 8100,
# para consistencia entre `guardia_tic_eval` y la base unificada).
FOLDER_TO_GT_V2: dict[str, str] = {
    "clips Accidentes de transito": "accidentes_transito",
    "clips Disparos": "incidentes_peatonales",
    "clips Incendios provocados": "incendios",
    "clips Peleas": "incidentes_peatonales",
    "clips robos": "incidentes_peatonales",
    "clips videos normales": "sin_incidentes",
}


def _load_dotenv() -> dict[str, str]:
    env_path = BASE_DIR / ".env"
    if dotenv_values is None or not env_path.exists():
        return {}
    return {k: v for k, v in dotenv_values(env_path).items() if v is not None}


_DOTENV = _load_dotenv()


def _get(key: str, default: str) -> str:
    # Prioridad: variable del sistema > .env > default
    if key in os.environ and os.environ[key] != "":
        return os.environ[key]
    if key in _DOTENV and _DOTENV[key] != "":
        return _DOTENV[key]
    return default


@dataclass(frozen=True)
class Settings:
    # --- Base de datos PostgreSQL (fuente principal) ---
    pg_host: str = field(default_factory=lambda: _get("PG_HOST", "127.0.0.1"))
    pg_port: str = field(default_factory=lambda: _get("PG_PORT", "5432"))
    pg_user: str = field(default_factory=lambda: _get("PG_USER", "postgres"))
    pg_password: str = field(default_factory=lambda: _get("PG_PASSWORD", ""))
    pg_database: str = field(default_factory=lambda: _get("PG_DATABASE", "guardia_tic"))

    # --- Rutas a fuentes de datos en disco ---
    base_dir: Path = BASE_DIR
    data_dir: Path = BASE_DIR / "data"
    raw_clips_dir: Path = BASE_DIR / "data" / "raw_clips" / "clips 5 segundos"
    processed_dir: Path = BASE_DIR / "data" / "processed"
    collages_dir: Path = BASE_DIR / "data" / "processed" / "collages"
    pipeline_metadata_dir: Path = BASE_DIR / "data" / "processed" / "pipeline_metadata"
    motion_timelines_dir: Path = BASE_DIR / "data" / "processed" / "motion_timelines"
    experiments_dir: Path = BASE_DIR / "data" / "evaluation" / "experiments"
    metadata_dir: Path = BASE_DIR / "data" / "metadata"
    staging_dir: Path = BASE_DIR / "app" / "data_staging"

    @property
    def database_url(self) -> str:
        """SQLAlchemy URL (psycopg v3). Sin password si está vacío (modo trust)."""
        if self.pg_password:
            auth = f"{self.pg_user}:{self.pg_password}"
        else:
            auth = self.pg_user
        return f"postgresql+psycopg://{auth}@{self.pg_host}:{self.pg_port}/{self.pg_database}"

    @property
    def admin_database_url(self) -> str:
        """URL a la base 'postgres' para crear/eliminar la base del proyecto."""
        if self.pg_password:
            auth = f"{self.pg_user}:{self.pg_password}"
        else:
            auth = self.pg_user
        return f"postgresql+psycopg://{auth}@{self.pg_host}:{self.pg_port}/postgres"


settings = Settings()
