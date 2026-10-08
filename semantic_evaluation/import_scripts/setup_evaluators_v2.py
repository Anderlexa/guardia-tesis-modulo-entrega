"""Crea 6 grupos temáticos × 15 evaluadores (v2)."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from semantic_evaluation.config import EVALUATORS_PER_GROUP, NUM_GROUPS
from semantic_evaluation.database.connection import get_session
from semantic_evaluation.database.models import (
    Evaluator,
    EvaluatorGroup,
    EvaluationItem,
    EvaluationResponse,
    ProgressTracking,
    SemanticRating,
    VideoAssignment,
)
from semantic_evaluation.sampling.strata import EVAL_STRATA


def setup_evaluators_v2(*, force: bool = False) -> dict:
    session = get_session()
    stats = {"groups": 0, "evaluators": 0, "cleared_assignments": 0}

    try:
        if force:
            session.query(EvaluationResponse).delete()
            session.query(SemanticRating).delete()
            session.query(VideoAssignment).delete()
            session.query(ProgressTracking).delete()
            session.query(Evaluator).delete()
            session.query(EvaluatorGroup).delete()
            session.flush()
            stats["cleared_assignments"] = 1

        for stratum in EVAL_STRATA:
            group = session.query(EvaluatorGroup).filter_by(group_number=stratum.group_number).first()
            if not group:
                group = EvaluatorGroup(group_number=stratum.group_number, name=stratum.group_name)
                session.add(group)
                session.flush()
                stats["groups"] += 1
            else:
                group.name = stratum.group_name

            group.group_code = stratum.group_code
            group.category_slug = stratum.category_slug
            group.subcategory_slug = stratum.subcategory_slug

            for pos in range(1, EVALUATORS_PER_GROUP + 1):
                code = f"G{stratum.group_number}E{pos:02d}"
                ev = session.query(Evaluator).filter_by(evaluator_code=code).first()
                if not ev:
                    ev = Evaluator(
                        group_id=group.id,
                        evaluator_code=code,
                        display_name=f"Evaluador {code}",
                        position_in_group=pos,
                        is_active=True,
                    )
                    session.add(ev)
                    session.flush()
                    stats["evaluators"] += 1
                else:
                    ev.group_id = group.id
                    ev.position_in_group = pos
                    ev.is_active = True

                prog = session.query(ProgressTracking).filter_by(evaluator_id=ev.id).first()
                if not prog:
                    session.add(ProgressTracking(evaluator_id=ev.id, total_assigned=0, completed=0))

        session.commit()
        print(f"Grupos v2: {stats['groups']} nuevos | Evaluadores: {stats['evaluators']} nuevos")
        print(f"Estructura: {NUM_GROUPS} grupos × {EVALUATORS_PER_GROUP} evaluadores = {NUM_GROUPS * EVALUATORS_PER_GROUP}")
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()

    return stats


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--force", action="store_true", help="Elimina grupos/evaluadores previos")
    args = parser.parse_args()
    setup_evaluators_v2(force=args.force)
