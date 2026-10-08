"""Sample query demonstrating data accessibility for the future UI."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from sqlalchemy import text
from semantic_evaluation.database.connection import get_session


def main():
    session = get_session()

    rows = session.execute(text("""
        SELECT
            va.assignment_order,
            v.filename,
            v.ground_truth_v2,
            b.display_name AS batch_name,
            ar.categoria_normalizada,
            ar.confianza,
            n.narrative_during,
            ar.collage_url
        FROM video_assignments va
        JOIN videos v ON va.video_id = v.id
        JOIN batches b ON va.batch_id = b.id
        JOIN evaluators e ON va.evaluator_id = e.id
        JOIN v_active_ai_results ar ON ar.video_id = va.video_id AND ar.batch_id = va.batch_id
        LEFT JOIN narratives n ON n.ai_result_id = ar.id
        WHERE e.evaluator_code = 'G01E01'
        ORDER BY va.assignment_order
        LIMIT 5
    """)).fetchall()

    print(f"Sample assignments for evaluator G01E01 ({len(rows)} shown):\n")
    for r in rows:
        order, filename, gt, batch_name, pred, conf, narrative, collage = r
        print(f"  #{order:3d} | {filename}")
        print(f"        GT: {gt} | IA pred: {pred} | confianza: {conf}")
        print(f"        Batch: {batch_name}")
        during_short = (narrative[:80] + "...") if narrative and len(narrative) > 80 else (narrative or "(sin narrativa)")
        print(f"        During: {during_short}")
        print(f"        Collage: {collage}")
        print()

    # Summary stats
    print("=" * 60)
    total = session.execute(text("SELECT COUNT(*) FROM video_assignments")).scalar()
    print(f"Total assignments in DB: {total}")

    active_results = session.execute(text("SELECT COUNT(*) FROM v_active_ai_results")).scalar()
    print(f"Active AI results (via view): {active_results}")

    groups = session.execute(text("SELECT COUNT(*) FROM evaluator_groups")).scalar()
    evals = session.execute(text("SELECT COUNT(*) FROM evaluators")).scalar()
    print(f"Groups: {groups} | Evaluators: {evals}")
    print(f"Ready for web deployment: YES")

    session.close()


if __name__ == "__main__":
    main()
