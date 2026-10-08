"""DDL incremental para evaluación humana v2 (tablas nuevas + columnas en grupos)."""
from __future__ import annotations

from sqlalchemy import inspect, text

from semantic_evaluation.database.connection import engine
from semantic_evaluation.database.models import Base


def migrate_eval_v2() -> None:
    """Crea tablas nuevas vía ORM y añade columnas opcionales a evaluator_groups."""
    Base.metadata.create_all(engine)

    insp = inspect(engine)
    if "evaluator_groups" in insp.get_table_names():
        cols = {c["name"] for c in insp.get_columns("evaluator_groups")}
        with engine.begin() as conn:
            if "group_code" not in cols:
                conn.execute(text("ALTER TABLE evaluator_groups ADD COLUMN group_code VARCHAR(10)"))
            if "category_slug" not in cols:
                conn.execute(text("ALTER TABLE evaluator_groups ADD COLUMN category_slug VARCHAR(100)"))
            if "subcategory_slug" not in cols:
                conn.execute(text("ALTER TABLE evaluator_groups ADD COLUMN subcategory_slug VARCHAR(100)"))

    if "video_assignments" in insp.get_table_names():
        cols = {c["name"] for c in insp.get_columns("video_assignments")}
        with engine.begin() as conn:
            if "evaluation_item_id" not in cols:
                conn.execute(text(
                    "ALTER TABLE video_assignments ADD COLUMN evaluation_item_id INTEGER "
                    "REFERENCES evaluation_items(id)"
                ))

    if "evaluation_responses" in insp.get_table_names():
        cols = {c["name"] for c in insp.get_columns("evaluation_responses")}
        with engine.begin() as conn:
            if "semantic_quality_score" not in cols:
                conn.execute(text(
                    "ALTER TABLE evaluation_responses ADD COLUMN semantic_quality_score SMALLINT"
                ))
                conn.execute(text(
                    "UPDATE evaluation_responses SET semantic_quality_score = during_score "
                    "WHERE semantic_quality_score IS NULL AND during_score IS NOT NULL"
                ))
            for ck in ("ck_before_score", "ck_during_score", "ck_after_score"):
                conn.execute(text(
                    f"ALTER TABLE evaluation_responses DROP CONSTRAINT IF EXISTS {ck}"
                ))
            conn.execute(text(
                "ALTER TABLE evaluation_responses ALTER COLUMN before_score DROP NOT NULL"
            ))
            conn.execute(text(
                "ALTER TABLE evaluation_responses ALTER COLUMN during_score DROP NOT NULL"
            ))
            conn.execute(text(
                "ALTER TABLE evaluation_responses ALTER COLUMN after_score DROP NOT NULL"
            ))
            conn.execute(text(
                "ALTER TABLE evaluation_responses DROP CONSTRAINT IF EXISTS ck_semantic_quality_score"
            ))
            conn.execute(text(
                "ALTER TABLE evaluation_responses ADD CONSTRAINT ck_semantic_quality_score "
                "CHECK (semantic_quality_score >= 1 AND semantic_quality_score <= 10)"
            ))

    print("Migración eval v2 aplicada (create_all + columnas opcionales).")


if __name__ == "__main__":
    migrate_eval_v2()
