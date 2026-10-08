"""Genera asignaciones v2: cada evaluador recibe los 20 items de su grupo."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from semantic_evaluation.config import EVAL_ITEMS_PER_GROUP, SAMPLE_CODE
from semantic_evaluation.database.connection import get_session
from semantic_evaluation.database.models import (
    AiResult,
    EvaluationItem,
    EvaluationResponse,
    EvaluationSample,
    Evaluator,
    EvaluatorGroup,
    ProgressTracking,
    VideoAssignment,
)
from semantic_evaluation.sampling.strata import EVAL_STRATA


def generate_assignments_v2(*, force: bool = False, sample_code: str | None = None) -> dict:
    session = get_session()
    code = sample_code or SAMPLE_CODE
    stats = {"assignments": 0, "evaluators": 0}

    try:
        sample = session.query(EvaluationSample).filter_by(sample_code=code).first()
        if not sample:
            raise RuntimeError(f"Muestra '{code}' no encontrada. Ejecuta build_sample_eval.py primero.")

        if force:
            session.query(EvaluationResponse).filter(
                EvaluationResponse.assignment_id.isnot(None)
            ).delete(synchronize_session=False)
            session.query(VideoAssignment).filter(
                VideoAssignment.evaluation_item_id.isnot(None)
            ).delete(synchronize_session=False)
            session.flush()

        for stratum in EVAL_STRATA:
            group = session.query(EvaluatorGroup).filter_by(group_number=stratum.group_number).first()
            if not group:
                raise RuntimeError(f"Grupo {stratum.group_number} no configurado")

            items = (
                session.query(EvaluationItem)
                .filter_by(sample_id=sample.id, group_id=group.id)
                .order_by(EvaluationItem.order_index)
                .all()
            )
            if len(items) != EVAL_ITEMS_PER_GROUP:
                raise RuntimeError(
                    f"Grupo {stratum.group_number}: {len(items)} items (esperados {EVAL_ITEMS_PER_GROUP})"
                )

            evaluators = (
                session.query(Evaluator)
                .filter_by(group_id=group.id, is_active=True)
                .order_by(Evaluator.position_in_group)
                .all()
            )

            for evaluator in evaluators:
                stats["evaluators"] += 1
                order = 0
                for item in items:
                    order += 1
                    exists = session.query(VideoAssignment).filter_by(
                        evaluator_id=evaluator.id,
                        evaluation_item_id=item.id,
                    ).first()
                    if exists:
                        continue

                    ai_row = session.query(AiResult).filter_by(id=item.local_result_id).first()
                    if not ai_row:
                        raise RuntimeError(f"local_result {item.local_result_id} missing")

                    session.add(VideoAssignment(
                        evaluator_id=evaluator.id,
                        video_id=item.base_video_id,
                        batch_id=item.source_batch_id,
                        evaluation_item_id=item.id,
                        assignment_order=order,
                    ))
                    stats["assignments"] += 1

                prog = session.query(ProgressTracking).filter_by(evaluator_id=evaluator.id).first()
                if prog:
                    prog.total_assigned = EVAL_ITEMS_PER_GROUP
                    prog.completed = 0

        session.commit()
        print(f"Asignaciones v2: {stats['assignments']} creadas para {stats['evaluators']} evaluadores")
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()

    return stats


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--sample-code", default=None)
    args = parser.parse_args()
    generate_assignments_v2(force=args.force, sample_code=args.sample_code)
