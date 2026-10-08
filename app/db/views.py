"""Vistas SQL del backend unificado.

- v_active_ai_results: resultado vigente por (video, lote), dando prioridad a la
  variante activa (overlay) sobre el resultado base.
- v_evaluator_progress: progreso por evaluador calculado en vivo.
"""
from sqlalchemy import text

from app.db.session import engine

VIEW_ACTIVE_AI_RESULTS = """
CREATE OR REPLACE VIEW v_active_ai_results AS
SELECT ar.*
FROM ai_results ar
INNER JOIN batches b ON ar.batch_id = b.id
LEFT JOIN batch_variants bv ON ar.batch_variant_id = bv.id
WHERE
    (ar.batch_variant_id IS NOT NULL AND bv.is_active_for_eval = TRUE)
    OR
    (ar.batch_variant_id IS NULL AND NOT EXISTS (
        SELECT 1 FROM ai_results ar2
        INNER JOIN batch_variants bv2 ON ar2.batch_variant_id = bv2.id
        WHERE ar2.video_id = ar.video_id
          AND ar2.batch_id = ar.batch_id
          AND bv2.is_active_for_eval = TRUE
    ));
"""

VIEW_EVALUATOR_PROGRESS = """
CREATE OR REPLACE VIEW v_evaluator_progress AS
SELECT
    e.id AS evaluator_id,
    e.evaluator_code,
    eg.group_number,
    eg.name AS group_name,
    COUNT(va.id) AS total_assigned,
    COUNT(sr.id) FILTER (WHERE sr.status = 'confirmed') AS completed,
    COUNT(sr.id) FILTER (WHERE sr.status = 'in_progress') AS in_progress,
    COUNT(sr.id) FILTER (WHERE sr.status = 'pending' OR sr.id IS NULL) AS pending
FROM evaluators e
JOIN evaluator_groups eg ON e.group_id = eg.id
LEFT JOIN video_assignments va ON va.evaluator_id = e.id
LEFT JOIN semantic_ratings sr ON sr.assignment_id = va.id
GROUP BY e.id, e.evaluator_code, eg.group_number, eg.name;
"""

ALL_VIEWS = [VIEW_ACTIVE_AI_RESULTS, VIEW_EVALUATOR_PROGRESS]


def create_views() -> None:
    with engine.begin() as conn:
        for ddl in ALL_VIEWS:
            conn.execute(text(ddl))
    print("Vistas creadas/actualizadas correctamente.")


if __name__ == "__main__":
    create_views()
