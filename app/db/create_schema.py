r"""Crea (o recrea) el esquema completo de la base unificada `guardia_tic`.

Seguro por defecto: solo crea tablas faltantes (create_all es idempotente y NO
borra datos). Para recrear desde cero usar --drop (destructivo, requiere
confirmación explícita).

Uso:
    $env:PYTHONIOENCODING = "utf-8"
    .\.venv\Scripts\python.exe -m app.db.create_schema
    .\.venv\Scripts\python.exe -m app.db.create_schema --drop   # destructivo
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from sqlalchemy import inspect

from app.db.base import Base
from app.db.session import engine
from app.db.views import create_views
import app.models  # noqa: F401  (registra todos los modelos en Base.metadata)


def create_all() -> None:
    Base.metadata.create_all(bind=engine)
    create_views()
    insp = inspect(engine)
    tables = sorted(insp.get_table_names())
    print(f"Esquema listo. Tablas ({len(tables)}):")
    for t in tables:
        print(f"  - {t}")


def drop_all() -> None:
    # Eliminar vistas dependientes antes de las tablas
    from sqlalchemy import text
    with engine.begin() as conn:
        conn.execute(text("DROP VIEW IF EXISTS v_active_ai_results CASCADE"))
        conn.execute(text("DROP VIEW IF EXISTS v_evaluator_progress CASCADE"))
    Base.metadata.drop_all(bind=engine)
    print("Todas las tablas y vistas fueron eliminadas.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Gestiona el esquema de guardia_tic")
    parser.add_argument("--drop", action="store_true",
                        help="Elimina TODAS las tablas antes de crear (DESTRUCTIVO)")
    parser.add_argument("--yes", action="store_true",
                        help="Confirma el drop sin preguntar")
    args = parser.parse_args()

    if args.drop:
        if not args.yes:
            resp = input("Esto ELIMINA todas las tablas de 'guardia_tic'. Escribe 'SI': ")
            if resp.strip() != "SI":
                print("Cancelado.")
                return
        drop_all()

    create_all()


if __name__ == "__main__":
    main()
