"""Entorno Alembic del backend unificado guardia_tic.

La URL de conexión y la metadata se toman de la app (`app.config.settings` y
`app.models.Base`), no del `sqlalchemy.url` del .ini, para evitar duplicar
configuración y secretos.
"""
import sys
from logging.config import fileConfig
from pathlib import Path

from sqlalchemy import engine_from_config, pool

from alembic import context

# Permitir importar el paquete `app` al ejecutar alembic desde la raíz.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from app.config.settings import settings  # noqa: E402
import app.models  # noqa: E402,F401  (registra todas las tablas)
from app.db.base import Base  # noqa: E402

config = context.config

# Inyectar la URL real (permite override por PG_DATABASE para base temporal).
config.set_main_option("sqlalchemy.url", settings.database_url)

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
