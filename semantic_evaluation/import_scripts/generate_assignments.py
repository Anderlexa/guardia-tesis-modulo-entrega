"""Generate deterministic video assignments for all evaluators.

Strategy:
- All 600 videos (300 lote 3 + 300 lote 4) are ordered by (batch_id, index_in_batch).
- For each group, the 600 videos are split into 6 blocks of 100.
- Evaluator at position 1 gets block 1, position 2 gets block 2, etc.
- Every group sees the same 600 videos, ensuring each video gets 15 evaluations total.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from sqlalchemy import text
from semantic_evaluation.config import VIDEOS_PER_EVALUATOR, LOTS
from semantic_evaluation.database.connection import get_session
from semantic_evaluation.database.models import (
    Batch, Video, AiResult, EvaluatorGroup, Evaluator,
    VideoAssignment, ProgressTracking,
)


def _get_ordered_video_batch_pairs(session) -> list[tuple[int, int]]:
    """Get all (video_id, batch_id) pairs ordered for assignment.

    Uses the active AI results view logic: for lote 4, prefer overlay results.
    Returns pairs sorted by (batch.lot_number, ai_result.index_in_batch).
    """
    pairs = []

    for lot_key in ["lote_3", "lote_4"]:
        lot_cfg = LOTS[lot_key]
        exp_id = lot_cfg["experiment_id"]

        batch = session.query(Batch).filter_by(experiment_id=exp_id).first()
        if not batch:
            raise ValueError(f"Batch not found: {exp_id}")

        # Get all distinct video_ids for this batch, ordered by index_in_batch
        # We need the base results (index ordering comes from there)
        results = (
            session.query(AiResult.video_id, AiResult.index_in_batch)
            .filter(AiResult.batch_id == batch.id, AiResult.batch_variant_id.is_(None))
            .order_by(AiResult.index_in_batch)
            .all()
        )

        for video_id, idx in results:
            pairs.append((video_id, batch.id))

    return pairs


def generate_assignments() -> dict:
    session = get_session()
    stats = {"assignments_created": 0, "skipped_groups": 0}

    try:
        # Check if assignments already exist
        existing_count = session.query(VideoAssignment).count()
        if existing_count > 0:
            print(f"Assignments already exist ({existing_count}). Use --force to recreate.")
            stats["skipped_groups"] = 15
            return stats

        # Get ordered (video_id, batch_id) pairs
        pairs = _get_ordered_video_batch_pairs(session)
        total_videos = len(pairs)
        print(f"Total video-batch pairs to assign: {total_videos}")

        if total_videos != 600:
            print(f"WARNING: Expected 600 pairs, got {total_videos}")

        # For each group, assign all 600 videos split into 6 blocks
        groups = (
            session.query(EvaluatorGroup)
            .order_by(EvaluatorGroup.group_number)
            .all()
        )

        for group in groups:
            evaluators = (
                session.query(Evaluator)
                .filter_by(group_id=group.id)
                .order_by(Evaluator.position_in_group)
                .all()
            )

            if len(evaluators) != 6:
                print(f"WARNING: Group {group.group_number} has {len(evaluators)} evaluators (expected 6)")
                continue

            # Split 600 videos into 6 blocks of 100
            block_size = VIDEOS_PER_EVALUATOR
            for eval_idx, evaluator in enumerate(evaluators):
                start = eval_idx * block_size
                end = start + block_size
                block = pairs[start:end]

                for order, (video_id, batch_id) in enumerate(block, start=1):
                    assignment = VideoAssignment(
                        evaluator_id=evaluator.id,
                        video_id=video_id,
                        batch_id=batch_id,
                        assignment_order=order,
                    )
                    session.add(assignment)

                # Update progress tracking
                progress = session.query(ProgressTracking).filter_by(
                    evaluator_id=evaluator.id
                ).first()
                if progress:
                    progress.total_assigned = len(block)

                stats["assignments_created"] += len(block)

            print(f"  Group {group.group_number:02d}: 6 evaluators x {block_size} videos assigned")

        session.commit()
        print(f"\nTotal assignments created: {stats['assignments_created']}")
        print(f"Expected: {15 * 6 * 100} = 9000")
    except Exception as e:
        session.rollback()
        raise
    finally:
        session.close()

    return stats


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--force", action="store_true", help="Delete existing assignments and recreate")
    args = parser.parse_args()

    if args.force:
        session = get_session()
        deleted = session.query(VideoAssignment).delete()
        session.commit()
        session.close()
        print(f"Deleted {deleted} existing assignments.")

    generate_assignments()
