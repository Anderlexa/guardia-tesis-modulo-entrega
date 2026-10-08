"""Repositorio de lectura/escritura de la evaluación humana (base unificada).

Única puerta de acceso a los datos de evaluación para el backend unificado.
Replica el contrato funcional usado por la app del puerto 8100, pero sobre los
modelos de `app/` y la base `guardia_tic`.
"""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.models.evaluation import (
    Evaluator, EvaluatorGroup, VideoAssignment, SemanticRating, ProgressTracking,
)
from app.models.ai import Narrative, Evidence
from app.models.media import Video
from app.models.batch import Batch


def authenticate_evaluator(session: Session, group_number: int, position: int) -> dict | None:
    group = session.query(EvaluatorGroup).filter_by(group_number=group_number).first()
    if not group:
        return None
    evaluator = session.query(Evaluator).filter_by(
        group_id=group.id, position_in_group=position, is_active=True).first()
    if not evaluator:
        return None
    progress = session.query(ProgressTracking).filter_by(evaluator_id=evaluator.id).first()
    total = progress.total_assigned if progress else 0
    completed = session.query(SemanticRating).filter_by(
        evaluator_id=evaluator.id, status="confirmed").count()
    return {
        "evaluator_id": evaluator.id,
        "evaluator_code": evaluator.evaluator_code,
        "group_number": group.group_number,
        "group_name": group.name,
        "position_in_group": evaluator.position_in_group,
        "total_assigned": total,
        "completed": completed,
        "pending": total - completed,
    }


def get_next_pending_order(session: Session, evaluator_id: int) -> int | None:
    row = session.execute(text("""
        SELECT va.assignment_order
        FROM video_assignments va
        LEFT JOIN semantic_ratings sr ON sr.assignment_id = va.id
        WHERE va.evaluator_id = :eid
          AND (sr.id IS NULL OR sr.status != 'confirmed')
        ORDER BY va.assignment_order
        LIMIT 1
    """), {"eid": evaluator_id}).fetchone()
    return row[0] if row else None


def get_evaluation_data(session: Session, evaluator_id: int, assignment_order: int) -> dict | None:
    assignment = session.query(VideoAssignment).filter_by(
        evaluator_id=evaluator_id, assignment_order=assignment_order).first()
    if not assignment:
        return None
    video = session.query(Video).filter_by(id=assignment.video_id).first()
    batch = session.query(Batch).filter_by(id=assignment.batch_id).first()

    row = session.execute(text("""
        SELECT id, categoria_normalizada, confianza, collage_url
        FROM v_active_ai_results
        WHERE video_id = :vid AND batch_id = :bid
        LIMIT 1
    """), {"vid": assignment.video_id, "bid": assignment.batch_id}).fetchone()
    if not row:
        return None

    ai_result_id = row[0]
    narrative = session.query(Narrative).filter_by(ai_result_id=ai_result_id).first()
    evidences = (session.query(Evidence).filter_by(ai_result_id=ai_result_id)
                 .order_by(Evidence.position).all())
    rating = session.query(SemanticRating).filter_by(assignment_id=assignment.id).first()
    is_rated = rating is not None and rating.status == "confirmed"

    return {
        "assignment_id": assignment.id,
        "assignment_order": assignment.assignment_order,
        "video_id": video.id,
        "video_filename": video.filename,
        "batch_id": batch.id,
        "batch_display_name": batch.display_name,
        "lot_number": batch.lot_number,
        "model_provider": batch.model_provider,
        "n_frames": batch.n_frames,
        "categoria_normalizada": row[1],
        "confianza": float(row[2]) if row[2] is not None else None,
        "narrative_before": narrative.narrative_before if narrative else None,
        "narrative_during": narrative.narrative_during if narrative else None,
        "narrative_after": narrative.narrative_after if narrative else None,
        "evidences": [
            {"position": e.position, "frame_ref": e.frame_ref, "description": e.description}
            for e in evidences
        ],
        "video_url": video.video_url,
        "is_rated": is_rated,
        "current_rating": rating.confidence_level if is_rated else None,
        "is_locked": rating.is_locked if rating else False,
    }


def submit_rating(session: Session, evaluator_id: int, assignment_id: int,
                  rating_value: int) -> dict:
    assignment = session.query(VideoAssignment).filter_by(
        id=assignment_id, evaluator_id=evaluator_id).first()
    if not assignment:
        return {"success": False, "message": "Asignación no encontrada para este evaluador."}
    existing = session.query(SemanticRating).filter_by(assignment_id=assignment_id).first()
    if existing and existing.status == "confirmed":
        return {"success": False,
                "message": "Este video ya fue calificado y confirmado. No se puede modificar."}
    now = datetime.now(timezone.utc)
    if existing:
        existing.confidence_level = rating_value
        existing.status = "confirmed"
        existing.confirmed_at = now
        existing.is_locked = True
        existing.locked_at = now
    else:
        session.add(SemanticRating(
            assignment_id=assignment_id, evaluator_id=evaluator_id,
            video_id=assignment.video_id, batch_id=assignment.batch_id,
            confidence_level=rating_value, status="confirmed",
            started_at=now, confirmed_at=now, is_locked=True, locked_at=now,
        ))
    progress = session.query(ProgressTracking).filter_by(evaluator_id=evaluator_id).first()
    if progress:
        progress.last_video_id = assignment.video_id
        progress.last_activity = now
        progress.updated_at = now
    session.commit()
    return {"success": True, "message": "Calificación confirmada.",
            "next_assignment_order": get_next_pending_order(session, evaluator_id)}


def get_progress(session: Session, evaluator_id: int) -> dict:
    progress = session.query(ProgressTracking).filter_by(evaluator_id=evaluator_id).first()
    evaluator = session.query(Evaluator).filter_by(id=evaluator_id).first()
    total = progress.total_assigned if progress else 0
    completed = session.query(SemanticRating).filter_by(
        evaluator_id=evaluator_id, status="confirmed").count()
    next_order = get_next_pending_order(session, evaluator_id)
    return {
        "evaluator_code": evaluator.evaluator_code if evaluator else "",
        "total_assigned": total,
        "completed": completed,
        "pending": total - completed,
        "current_order": next_order,
        "is_complete": next_order is None and completed > 0,
    }
