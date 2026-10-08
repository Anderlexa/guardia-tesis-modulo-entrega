"""Post-import integrity validation for the semantic evaluation database."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from sqlalchemy import func, text
from semantic_evaluation.database.connection import get_session
from semantic_evaluation.database.models import (
    Video, Batch, BatchVariant, AiResult, Narrative, Evidence,
    EvaluatorGroup, Evaluator, VideoAssignment, ProgressTracking,
)


class ValidationResult:
    def __init__(self):
        self.checks = []
        self.passed = 0
        self.failed = 0

    def check(self, name: str, actual, expected, op="=="):
        if op == "==":
            ok = actual == expected
        elif op == ">=":
            ok = actual >= expected
        elif op == ">":
            ok = actual > expected
        else:
            ok = actual == expected

        status = "PASS" if ok else "FAIL"
        if ok:
            self.passed += 1
        else:
            self.failed += 1
        self.checks.append((status, name, actual, expected))
        icon = "[OK]" if ok else "[!!]"
        print(f"  {icon} {name}: {actual} (expected {op} {expected})")

    def summary(self):
        total = self.passed + self.failed
        print(f"\n{'='*60}")
        print(f"VALIDATION: {self.passed}/{total} passed, {self.failed} failed")
        if self.failed == 0:
            print("ALL CHECKS PASSED")
        else:
            print("FAILURES:")
            for status, name, actual, expected in self.checks:
                if status == "FAIL":
                    print(f"  - {name}: got {actual}, expected {expected}")
        print(f"{'='*60}")
        return self.failed == 0


def validate():
    session = get_session()
    v = ValidationResult()

    print("=" * 60)
    print("POST-IMPORT INTEGRITY VALIDATION")
    print("=" * 60)

    # --- Videos ---
    print("\n[Videos]")
    total_videos = session.query(Video).count()
    v.check("Total videos", total_videos, 300)

    gt_counts = (
        session.query(Video.ground_truth_v2, func.count(Video.id))
        .group_by(Video.ground_truth_v2)
        .all()
    )
    gt_dict = dict(gt_counts)
    v.check("Videos accidentes_transito", gt_dict.get("accidentes_transito", 0), 50)
    v.check("Videos incendios", gt_dict.get("incendios", 0), 50)
    v.check("Videos incidentes_peatonales", gt_dict.get("incidentes_peatonales", 0), 150)
    v.check("Videos sin_incidentes", gt_dict.get("sin_incidentes", 0), 50)

    # --- Batches ---
    print("\n[Batches]")
    total_batches = session.query(Batch).count()
    v.check("Total batches", total_batches, 2)

    lote3 = session.query(Batch).filter_by(experiment_id="n6_local_lot_03").first()
    lote4 = session.query(Batch).filter_by(experiment_id="n9_lot_04").first()
    v.check("Lote 3 exists", lote3 is not None, True)
    v.check("Lote 4 exists", lote4 is not None, True)
    v.check("Lote 3 N=6", lote3.n_frames if lote3 else 0, 6)
    v.check("Lote 4 N=9", lote4.n_frames if lote4 else 0, 9)
    v.check("Lote 3 provider=local", lote3.model_provider if lote3 else "", "local")
    v.check("Lote 4 provider=gemini", lote4.model_provider if lote4 else "", "gemini")

    # --- Variants ---
    print("\n[Variants]")
    variant = session.query(BatchVariant).filter_by(batch_id=lote4.id if lote4 else 0).first()
    v.check("Lote 4 variant exists", variant is not None, True)
    if variant:
        v.check("Variant is_active_for_eval", variant.is_active_for_eval, True)
        v.check("Variant accuracy 97.33%", float(variant.variant_accuracy), 97.33)
        v.check("Variant recovered=17", variant.recovered, 17)
        v.check("Variant regressed=0", variant.regressed, 0)

    # --- AI Results ---
    print("\n[AI Results]")
    total_results = session.query(AiResult).count()
    v.check("Total AI results", total_results, 625)

    lote3_base = session.query(AiResult).filter(
        AiResult.batch_id == (lote3.id if lote3 else 0),
        AiResult.batch_variant_id.is_(None),
    ).count()
    v.check("Lote 3 base results", lote3_base, 300)

    lote4_base = session.query(AiResult).filter(
        AiResult.batch_id == (lote4.id if lote4 else 0),
        AiResult.batch_variant_id.is_(None),
    ).count()
    v.check("Lote 4 base results", lote4_base, 300)

    lote4_overlay = session.query(AiResult).filter(
        AiResult.batch_id == (lote4.id if lote4 else 0),
        AiResult.batch_variant_id.isnot(None),
    ).count()
    v.check("Lote 4 overlay results", lote4_overlay, 25)

    # --- Active results view ---
    print("\n[Active Results View]")
    active_lote4 = session.execute(
        text("SELECT COUNT(*) FROM v_active_ai_results WHERE batch_id = :bid"),
        {"bid": lote4.id if lote4 else 0},
    ).scalar()
    v.check("Active results lote 4 (via view)", active_lote4, 300)

    # Recalculate accuracy for lote 4 using active view
    correct_lote4 = session.execute(
        text("""
            SELECT COUNT(*) FROM v_active_ai_results
            WHERE batch_id = :bid AND category_match_canonical = TRUE
        """),
        {"bid": lote4.id if lote4 else 0},
    ).scalar()
    # Expected: 275 base correct + 17 recovered = 292 (97.33% of 300)
    v.check("Lote 4 active correct (should be ~292)", correct_lote4, 292, op=">=")

    # --- Narratives ---
    print("\n[Narratives]")
    total_narratives = session.query(Narrative).count()
    v.check("Total narratives", total_narratives, 625, op=">=")

    narratives_with_content = session.query(Narrative).filter(
        Narrative.narrative_during.isnot(None)
    ).count()
    v.check("Narratives with during content", narratives_with_content, 600, op=">=")

    # --- Evidences ---
    print("\n[Evidences]")
    total_evidences = session.query(Evidence).count()
    v.check("Total evidence entries", total_evidences, 1000, op=">=")

    results_with_evidence = (
        session.query(func.count(func.distinct(Evidence.ai_result_id)))
        .scalar()
    )
    v.check("Results with at least 1 evidence", results_with_evidence, 600, op=">=")

    # --- Evaluator Structure ---
    print("\n[Evaluators]")
    total_groups = session.query(EvaluatorGroup).count()
    v.check("Total groups", total_groups, 15)

    total_evaluators = session.query(Evaluator).count()
    v.check("Total evaluators", total_evaluators, 90)

    # Check each group has exactly 6
    for g_num in range(1, 16):
        group = session.query(EvaluatorGroup).filter_by(group_number=g_num).first()
        if group:
            count = session.query(Evaluator).filter_by(group_id=group.id).count()
            if count != 6:
                v.check(f"Group {g_num} evaluator count", count, 6)

    # --- Assignments ---
    print("\n[Assignments]")
    total_assignments = session.query(VideoAssignment).count()
    v.check("Total assignments", total_assignments, 9000)

    # Each evaluator should have exactly 100
    eval_assignment_counts = (
        session.query(VideoAssignment.evaluator_id, func.count(VideoAssignment.id))
        .group_by(VideoAssignment.evaluator_id)
        .all()
    )
    all_100 = all(count == 100 for _, count in eval_assignment_counts)
    v.check("All evaluators have 100 assignments", all_100, True)

    # Each (video, batch) pair should appear in exactly 15 assignments (once per group)
    pair_assignment_counts = session.execute(text("""
        SELECT COUNT(*) FROM (
            SELECT video_id, batch_id, COUNT(*) as cnt
            FROM video_assignments
            GROUP BY video_id, batch_id
            HAVING COUNT(*) != 15
        ) bad_pairs
    """)).scalar()
    v.check("Video-batch pairs with != 15 assignments", pair_assignment_counts, 0)

    # --- Uniqueness constraints ---
    print("\n[Uniqueness]")
    # No duplicate (evaluator, video, batch) in assignments
    dup_assignments = session.execute(text("""
        SELECT COUNT(*) FROM (
            SELECT evaluator_id, video_id, batch_id, COUNT(*)
            FROM video_assignments
            GROUP BY evaluator_id, video_id, batch_id
            HAVING COUNT(*) > 1
        ) dups
    """)).scalar()
    v.check("Duplicate assignments", dup_assignments, 0)

    # --- Summary ---
    session.close()
    return v.summary()


if __name__ == "__main__":
    success = validate()
    sys.exit(0 if success else 1)
