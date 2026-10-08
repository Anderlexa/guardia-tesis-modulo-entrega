"""Selección estratificada reproducible + items comparativos ciegos (v3)."""
from __future__ import annotations

import random
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from semantic_evaluation.config import (
    CLOUD_LOT_KEY,
    LOCAL_LOT_KEY,
    LOTS,
    RUBRIC_VERSION,
    SAMPLE_CODE,
    SAMPLE_SEED,
    VIDEOS_PER_STRATUM,
)
from semantic_evaluation.database.models import (
    AiResult,
    Batch,
    EvaluationItem,
    EvaluationSample,
    EvaluatorGroup,
    Narrative,
    SampledVideo,
    Video,
)
from semantic_evaluation.sampling.blind_presentation import (
    build_blind_narratives,
    narrative_phases_to_dict,
)
from semantic_evaluation.sampling.strata import EVAL_STRATA, EvalStratum


def _eligible_videos(session: Session, stratum: EvalStratum) -> list[Video]:
    q = session.query(Video).filter(Video.ground_truth_v2 == stratum.ground_truth_v2)
    if stratum.folder_names:
        q = q.filter(Video.folder_name_legacy.in_(stratum.folder_names))
    return q.order_by(Video.filename).all()


def _pick_stratum_sample(videos: list[Video], stratum: EvalStratum, seed: int) -> list[Video]:
    if len(videos) < VIDEOS_PER_STRATUM:
        raise ValueError(
            f"Estrato {stratum.slug}: solo {len(videos)} elegibles, se requieren {VIDEOS_PER_STRATUM}."
        )
    rng = random.Random(seed + hash(stratum.slug) % 100_000)
    pool = list(videos)
    rng.shuffle(pool)
    chosen = pool[:VIDEOS_PER_STRATUM]
    chosen.sort(key=lambda v: v.filename)
    return chosen


def _get_batch(session: Session, lot_key: str) -> Batch:
    lot = LOTS[lot_key]
    batch = session.query(Batch).filter_by(experiment_id=lot["experiment_id"]).first()
    if not batch:
        raise RuntimeError(f"Lote no importado: {lot['experiment_id']} ({lot_key})")
    return batch


def _resolve_ai_result(session: Session, video_id: int, batch_id: int) -> AiResult:
    row = (
        session.query(AiResult)
        .filter_by(video_id=video_id, batch_id=batch_id, batch_variant_id=None)
        .first()
    )
    if not row:
        raise RuntimeError(f"Sin ai_result base para video_id={video_id} batch_id={batch_id}")
    return row


def _load_narrative_dict(session: Session, ai_result_id: int) -> dict[str, str]:
    narr = session.query(Narrative).filter_by(ai_result_id=ai_result_id).first()
    if not narr:
        return narrative_phases_to_dict(None, None, None)
    return narrative_phases_to_dict(
        narr.narrative_before,
        narr.narrative_during,
        narr.narrative_after,
    )


def run_sample_selection(
    session: Session,
    *,
    force: bool = False,
    seed: int | None = None,
    sample_code: str | None = None,
) -> dict[str, Any]:
    """Ejecuta muestreo estratificado y materializa items comparativos ciegos (idempotente)."""
    code = sample_code or SAMPLE_CODE
    use_seed = seed if seed is not None else SAMPLE_SEED

    existing = session.query(EvaluationSample).filter_by(sample_code=code).first()
    if existing and not force:
        return {
            "sample_id": existing.id,
            "sample_code": code,
            "reused": True,
            "sampled_count": session.query(SampledVideo).filter_by(sample_id=existing.id).count(),
            "items_count": session.query(EvaluationItem).filter_by(sample_id=existing.id).count(),
        }

    if existing and force:
        session.query(EvaluationItem).filter_by(sample_id=existing.id).delete()
        session.query(SampledVideo).filter_by(sample_id=existing.id).delete()
        session.delete(existing)
        session.flush()

    local_batch = _get_batch(session, LOCAL_LOT_KEY)
    cloud_batch = _get_batch(session, CLOUD_LOT_KEY)

    sample = EvaluationSample(
        sample_code=code,
        experiment_name="Evaluación humana — muestra estratificada tesis (v3 ciega)",
        random_seed=use_seed,
        videos_per_stratum=VIDEOS_PER_STRATUM,
        local_lot_key=LOCAL_LOT_KEY,
        cloud_lot_key=CLOUD_LOT_KEY,
        metadata_json={
            "strata": [s.slug for s in EVAL_STRATA],
            "local_experiment_id": local_batch.experiment_id,
            "cloud_experiment_id": cloud_batch.experiment_id,
            "presentation_mode": "blind_dual_alternating_v1",
            "rubric_version": RUBRIC_VERSION,
            "generated_at": datetime.now(timezone.utc).isoformat(),
        },
    )
    session.add(sample)
    session.flush()

    stratum_stats: list[dict[str, Any]] = []
    items_created = 0
    blind_assignments: list[dict[str, Any]] = []

    for stratum in EVAL_STRATA:
        eligible = _eligible_videos(session, stratum)
        chosen = _pick_stratum_sample(eligible, stratum, use_seed)

        group = session.query(EvaluatorGroup).filter_by(group_number=stratum.group_number).first()
        if not group:
            raise RuntimeError(
                f"Grupo {stratum.group_number} no existe. Ejecuta setup_evaluators_v2 primero."
            )

        stratum_stats.append({
            "stratum_slug": stratum.slug,
            "eligible_count": len(eligible),
            "selected_count": len(chosen),
            "video_ids": [v.id for v in chosen],
            "filenames": [v.filename for v in chosen],
        })

        for idx, video in enumerate(chosen, start=1):
            base_key = f"{stratum.slug}:{video.filename}"
            sv = SampledVideo(
                sample_id=sample.id,
                stratum_slug=stratum.slug,
                category_slug=stratum.category_slug,
                subcategory_slug=stratum.subcategory_slug,
                video_id=video.id,
                selection_index=idx,
                stratum_eligible_count=len(eligible),
                base_video_key=base_key,
            )
            session.add(sv)

            local_result = _resolve_ai_result(session, video.id, local_batch.id)
            cloud_result = _resolve_ai_result(session, video.id, cloud_batch.id)
            local_narr = _load_narrative_dict(session, local_result.id)
            cloud_narr = _load_narrative_dict(session, cloud_result.id)
            blind = build_blind_narratives(
                order_index=idx,
                cloud_narrative=cloud_narr,
                local_narrative=local_narr,
            )

            item = EvaluationItem(
                sample_id=sample.id,
                group_id=group.id,
                category_slug=stratum.category_slug,
                subcategory_slug=stratum.subcategory_slug,
                base_video_id=video.id,
                source_batch_id=local_batch.id,
                video_label=video.filename,
                order_index=idx,
                cloud_result_id=cloud_result.id,
                local_result_id=local_result.id,
                description_1_source=blind["description_1_source"],
                description_2_source=blind["description_2_source"],
                description_1_narrative=blind["description_1_narrative"],
                description_2_narrative=blind["description_2_narrative"],
                ui_presentation_mode=blind["ui_presentation_mode"],
                rubric_version=RUBRIC_VERSION,
                is_active=True,
            )
            session.add(item)
            items_created += 1
            blind_assignments.append({
                "group_number": stratum.group_number,
                "order_index": idx,
                "base_video_id": video.id,
                "video_label": video.filename,
                "description_1_source": blind["description_1_source"],
                "description_2_source": blind["description_2_source"],
                "cloud_result_id": cloud_result.id,
                "local_result_id": local_result.id,
            })

    session.commit()
    return {
        "sample_id": sample.id,
        "sample_code": code,
        "reused": False,
        "seed": use_seed,
        "sampled_count": len(stratum_stats) * VIDEOS_PER_STRATUM,
        "items_count": items_created,
        "stratum_stats": stratum_stats,
        "blind_assignments": blind_assignments,
        "local_batch_id": local_batch.id,
        "cloud_batch_id": cloud_batch.id,
    }
