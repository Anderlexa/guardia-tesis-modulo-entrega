"""Create evaluator groups and placeholder evaluators."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from semantic_evaluation.config import NUM_GROUPS, EVALUATORS_PER_GROUP
from semantic_evaluation.database.connection import get_session
from semantic_evaluation.database.models import EvaluatorGroup, Evaluator, ProgressTracking


def setup_evaluators() -> dict:
    session = get_session()
    stats = {"groups_created": 0, "evaluators_created": 0, "skipped": 0}

    try:
        for g in range(1, NUM_GROUPS + 1):
            existing_group = session.query(EvaluatorGroup).filter_by(group_number=g).first()
            if existing_group:
                stats["skipped"] += 1
                continue

            group = EvaluatorGroup(
                group_number=g,
                name=f"Grupo {g:02d}",
            )
            session.add(group)
            session.flush()
            stats["groups_created"] += 1

            for pos in range(1, EVALUATORS_PER_GROUP + 1):
                code = f"G{g:02d}E{pos:02d}"
                evaluator = Evaluator(
                    group_id=group.id,
                    evaluator_code=code,
                    display_name=f"Evaluador {code}",
                    position_in_group=pos,
                    is_active=True,
                )
                session.add(evaluator)
                session.flush()

                progress = ProgressTracking(
                    evaluator_id=evaluator.id,
                    total_assigned=0,
                    completed=0,
                )
                session.add(progress)
                stats["evaluators_created"] += 1

        session.commit()
        print(f"Groups: {stats['groups_created']} created, {stats['skipped']} skipped")
        print(f"Evaluators: {stats['evaluators_created']} created")
    except Exception as e:
        session.rollback()
        raise
    finally:
        session.close()

    return stats


if __name__ == "__main__":
    setup_evaluators()
