"""Create SQL views for the semantic evaluation database."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from sqlalchemy import text
from semantic_evaluation.database.connection import engine

VIEW_ACTIVE_AI_RESULTS = """
CREATE OR REPLACE VIEW v_active_ai_results AS
SELECT ar.*
FROM ai_results ar
INNER JOIN batches b ON ar.batch_id = b.id
LEFT JOIN batch_variants bv ON ar.batch_variant_id = bv.id
WHERE
    -- Case 1: result from an active variant (overlay takes priority)
    (ar.batch_variant_id IS NOT NULL AND bv.is_active_for_eval = TRUE)
    OR
    -- Case 2: base result where no active overlay exists for this video+batch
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


def create_views():
    with engine.begin() as conn:
        conn.execute(text(VIEW_ACTIVE_AI_RESULTS))
        conn.execute(text(VIEW_EVALUATOR_PROGRESS))
    print("Views created successfully.")


if __name__ == "__main__":
    create_views()
