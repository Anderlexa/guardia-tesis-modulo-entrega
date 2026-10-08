"""DDL incremental para evaluación humana v3 (comparación ciega dual)."""
from __future__ import annotations

from sqlalchemy import inspect, text

from semantic_evaluation.database.connection import engine
from semantic_evaluation.database.models import Base


def migrate_eval_v3_blind() -> None:
    """Aplica columnas v3 y relaja restricciones legacy v2."""
    from semantic_evaluation.database.migrate_eval_v2 import migrate_eval_v2

    migrate_eval_v2()
    Base.metadata.create_all(engine)

    insp = inspect(engine)

    if "evaluation_items" in insp.get_table_names():
        cols = {c["name"] for c in insp.get_columns("evaluation_items")}
        with engine.begin() as conn:
            additions = {
                "cloud_result_id": "INTEGER REFERENCES ai_results(id)",
                "local_result_id": "INTEGER REFERENCES ai_results(id)",
                "description_1_narrative": "JSONB",
                "description_2_narrative": "JSONB",
                "description_1_source": "VARCHAR(20)",
                "description_2_source": "VARCHAR(20)",
                "ui_presentation_mode": "VARCHAR(50) DEFAULT 'blind_dual_alternating_v1'",
                "rubric_version": "VARCHAR(50)",
                "is_active": "BOOLEAN DEFAULT TRUE",
            }
            for name, ddl in additions.items():
                if name not in cols:
                    conn.execute(text(f"ALTER TABLE evaluation_items ADD COLUMN {name} {ddl}"))

            conn.execute(text(
                "ALTER TABLE evaluation_items DROP CONSTRAINT IF EXISTS uq_item_group_video_mode"
            ))
            conn.execute(text(
                "ALTER TABLE evaluation_items DROP CONSTRAINT IF EXISTS uq_item_group_video"
            ))

            has_dupes = conn.execute(text("""
                SELECT 1
                FROM evaluation_items
                GROUP BY sample_id, group_id, base_video_id
                HAVING COUNT(*) > 1
                LIMIT 1
            """)).fetchone()
            if has_dupes:
                conn.execute(text("DELETE FROM evaluation_responses"))
                conn.execute(text(
                    "DELETE FROM video_assignments WHERE evaluation_item_id IS NOT NULL"
                ))
                conn.execute(text("DELETE FROM evaluation_items"))
                print("  Limpieza v2: items duplicados eliminados (reconstruir con build_sample_eval).")

            conn.execute(text("""
                DO $$ BEGIN
                    IF NOT EXISTS (
                        SELECT 1 FROM pg_constraint WHERE conname = 'uq_item_group_video'
                    ) THEN
                        ALTER TABLE evaluation_items
                        ADD CONSTRAINT uq_item_group_video
                        UNIQUE (sample_id, group_id, base_video_id);
                    END IF;
                END $$;
            """))
            conn.execute(text(
                "ALTER TABLE evaluation_items ALTER COLUMN ai_mode DROP NOT NULL"
            ))
            conn.execute(text(
                "ALTER TABLE evaluation_items ALTER COLUMN ai_result_id DROP NOT NULL"
            ))
            conn.execute(text(
                "ALTER TABLE evaluation_items DROP CONSTRAINT IF EXISTS ck_description_1_source"
            ))
            conn.execute(text(
                "ALTER TABLE evaluation_items DROP CONSTRAINT IF EXISTS ck_description_2_source"
            ))
            conn.execute(text(
                "ALTER TABLE evaluation_items ADD CONSTRAINT ck_description_1_source "
                "CHECK (description_1_source IS NULL OR description_1_source IN ('cloud', 'local'))"
            ))
            conn.execute(text(
                "ALTER TABLE evaluation_items ADD CONSTRAINT ck_description_2_source "
                "CHECK (description_2_source IS NULL OR description_2_source IN ('cloud', 'local'))"
            ))

    if "evaluation_responses" in insp.get_table_names():
        cols = {c["name"] for c in insp.get_columns("evaluation_responses")}
        with engine.begin() as conn:
            if "description_1_score" not in cols:
                conn.execute(text(
                    "ALTER TABLE evaluation_responses ADD COLUMN description_1_score SMALLINT"
                ))
            if "description_2_score" not in cols:
                conn.execute(text(
                    "ALTER TABLE evaluation_responses ADD COLUMN description_2_score SMALLINT"
                ))

            conn.execute(text(
                "ALTER TABLE evaluation_responses ALTER COLUMN semantic_quality_score DROP NOT NULL"
            ))
            conn.execute(text(
                "ALTER TABLE evaluation_responses DROP CONSTRAINT IF EXISTS ck_semantic_quality_score"
            ))
            conn.execute(text(
                "ALTER TABLE evaluation_responses ADD CONSTRAINT ck_semantic_quality_score "
                "CHECK (semantic_quality_score IS NULL OR "
                "(semantic_quality_score >= 1 AND semantic_quality_score <= 10))"
            ))
            conn.execute(text(
                "ALTER TABLE evaluation_responses DROP CONSTRAINT IF EXISTS ck_description_1_score"
            ))
            conn.execute(text(
                "ALTER TABLE evaluation_responses DROP CONSTRAINT IF EXISTS ck_description_2_score"
            ))
            conn.execute(text(
                "ALTER TABLE evaluation_responses ADD CONSTRAINT ck_description_1_score "
                "CHECK (description_1_score IS NULL OR "
                "(description_1_score >= 1 AND description_1_score <= 10))"
            ))
            conn.execute(text(
                "ALTER TABLE evaluation_responses ADD CONSTRAINT ck_description_2_score "
                "CHECK (description_2_score IS NULL OR "
                "(description_2_score >= 1 AND description_2_score <= 10))"
            ))

    print("Migración eval v3 (comparación ciega dual) aplicada.")


if __name__ == "__main__":
    migrate_eval_v3_blind()
