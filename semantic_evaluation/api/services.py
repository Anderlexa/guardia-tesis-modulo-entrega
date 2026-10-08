"""Business logic for the semantic evaluation API (v3 — comparación ciega dual)."""
from datetime import datetime, timedelta, timezone
import os

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from semantic_evaluation.config import RUBRIC_INSTRUCTION, RUBRIC_VERSION
from semantic_evaluation.database.models import (
    EvaluationItem,
    EvaluationResponse,
    Evaluator,
    EvaluatorGroup,
    ProgressTracking,
    SemanticRating,
    Video,
    VideoAssignment,
)
from semantic_evaluation.sampling.blind_presentation import public_description_payload
from semantic_evaluation.sampling.strata import STRATUM_BY_GROUP

ACTIVE_WINDOW_MINUTES = int(os.environ.get("EVAL_ACTIVE_WINDOW_MINUTES", "10"))


def touch_evaluator_presence(
    session: Session,
    evaluator_id: int,
    *,
    video_id: int | None = None,
    commit: bool = True,
) -> None:
    """Marca actividad reciente solo durante sesión de calificación (pantalla /evaluar)."""
    if video_id is not None:
        session.execute(
            text("""
                UPDATE progress_tracking
                SET last_activity = NOW(), updated_at = NOW(), last_video_id = :vid
                WHERE evaluator_id = :eid
            """),
            {"eid": evaluator_id, "vid": video_id},
        )
    else:
        session.execute(
            text("""
                UPDATE progress_tracking
                SET last_activity = NOW(), updated_at = NOW()
                WHERE evaluator_id = :eid
            """),
            {"eid": evaluator_id},
        )
    if commit:
        session.commit()


def is_evaluator_active(last_activity: datetime | None, window_minutes: int | None = None) -> bool:
    if last_activity is None:
        return False
    window = timedelta(minutes=window_minutes or ACTIVE_WINDOW_MINUTES)
    ts = last_activity if last_activity.tzinfo else last_activity.replace(tzinfo=timezone.utc)
    return ts >= datetime.now(timezone.utc) - window


def _count_completed(session: Session, evaluator_id: int) -> int:
    """Cuenta respuestas v3 confirmadas (fuente de verdad para progreso)."""
    return session.query(EvaluationResponse).filter_by(
        evaluator_id=evaluator_id, status="confirmed"
    ).count()


def authenticate_evaluator(
    session: Session,
    group_number: int,
    position: int,
    *,
    locked_group_number: int | None = None,
) -> dict | None:
    """Autentica evaluador; opcionalmente exige pertenencia al grupo del link fijo."""
    if locked_group_number is not None and group_number != locked_group_number:
        return None

    group = session.query(EvaluatorGroup).filter_by(group_number=group_number).first()
    if not group:
        return None

    evaluator = session.query(Evaluator).filter_by(
        group_id=group.id,
        position_in_group=position,
        is_active=True,
    ).first()
    if not evaluator:
        return None

    progress = session.query(ProgressTracking).filter_by(evaluator_id=evaluator.id).first()
    total = progress.total_assigned if progress else 0
    completed = _count_completed(session, evaluator.id)
    stratum = STRATUM_BY_GROUP.get(group.group_number)

    return {
        "evaluator_id": evaluator.id,
        "evaluator_code": evaluator.evaluator_code,
        "group_number": group.group_number,
        "group_name": group.name,
        "group_code": group.group_code or (stratum.group_code if stratum else f"g{group.group_number}"),
        "assigned_category": group.category_slug or (stratum.category_slug if stratum else ""),
        "assigned_subcategory": group.subcategory_slug or (stratum.subcategory_slug if stratum else None),
        "position_in_group": evaluator.position_in_group,
        "total_assigned": total,
        "completed": completed,
        "pending": max(0, total - completed),
        "rubric_version": RUBRIC_VERSION,
        "rubric_question": RUBRIC_INSTRUCTION,
    }


def get_next_pending_order(session: Session, evaluator_id: int) -> int | None:
    row = session.execute(text("""
        SELECT va.assignment_order
        FROM video_assignments va
        LEFT JOIN evaluation_responses er ON er.assignment_id = va.id AND er.status = 'confirmed'
        LEFT JOIN semantic_ratings sr ON sr.assignment_id = va.id AND sr.status = 'confirmed'
        WHERE va.evaluator_id = :eid
          AND er.id IS NULL
          AND sr.id IS NULL
        ORDER BY va.assignment_order
        LIMIT 1
    """), {"eid": evaluator_id}).fetchone()
    return row[0] if row else None


def _is_blind_item(item: EvaluationItem | None) -> bool:
    return bool(
        item
        and item.description_1_narrative is not None
        and item.description_2_narrative is not None
    )


def get_evaluation_data(session: Session, evaluator_id: int, assignment_order: int) -> dict | None:
    assignment = session.query(VideoAssignment).filter_by(
        evaluator_id=evaluator_id,
        assignment_order=assignment_order,
    ).first()
    if not assignment:
        return None

    touch_evaluator_presence(session, evaluator_id, video_id=assignment.video_id, commit=True)

    video = session.query(Video).filter_by(id=assignment.video_id).first()
    item = None
    if assignment.evaluation_item_id:
        item = session.query(EvaluationItem).filter_by(id=assignment.evaluation_item_id).first()

    if not video or not item or not _is_blind_item(item):
        return None

    v2_resp = session.query(EvaluationResponse).filter_by(assignment_id=assignment.id).first()
    legacy = session.query(SemanticRating).filter_by(assignment_id=assignment.id).first()
    is_rated = bool(
        (v2_resp and v2_resp.status == "confirmed")
        or (legacy and legacy.status == "confirmed")
    )
    is_locked = is_rated

    description_1_score = None
    description_2_score = None
    if v2_resp and v2_resp.status == "confirmed":
        description_1_score = v2_resp.description_1_score
        description_2_score = v2_resp.description_2_score

    return {
        "assignment_id": assignment.id,
        "assignment_order": assignment.assignment_order,
        "video_filename": video.filename,
        "video_label": item.video_label,
        "description_1": public_description_payload(item.description_1_narrative),
        "description_2": public_description_payload(item.description_2_narrative),
        "video_url": video.video_url,
        "description_1_score": description_1_score,
        "description_2_score": description_2_score,
        "is_rated": is_rated,
        "is_locked": is_locked,
        "rubric_version": RUBRIC_VERSION,
        "rubric_instruction": RUBRIC_INSTRUCTION,
    }


def submit_rating(
    session: Session,
    evaluator_id: int,
    assignment_id: int,
    description_1_score: int,
    description_2_score: int,
) -> dict:
    assignment = session.query(VideoAssignment).filter_by(
        id=assignment_id, evaluator_id=evaluator_id
    ).first()
    if not assignment:
        return {"success": False, "message": "Asignación no encontrada para este evaluador."}

    evaluator = session.query(Evaluator).filter_by(id=evaluator_id).first()
    if not evaluator:
        return {"success": False, "message": "Evaluador no válido."}

    if not assignment.evaluation_item_id:
        return {"success": False, "message": "Asignación sin item de evaluación v3."}

    item = session.query(EvaluationItem).filter_by(id=assignment.evaluation_item_id).first()
    if not item or not _is_blind_item(item):
        return {"success": False, "message": "Item de evaluación no válido para comparación ciega."}
    if item.group_id != evaluator.group_id:
        return {"success": False, "message": "No puedes calificar videos de otro grupo."}

    if not (1 <= description_1_score <= 10 and 1 <= description_2_score <= 10):
        return {"success": False, "message": "Ambas calificaciones deben estar entre 1 y 10."}

    existing_v2 = session.query(EvaluationResponse).filter_by(assignment_id=assignment_id).first()
    if existing_v2 and existing_v2.status == "confirmed":
        return {"success": False, "message": "Este video ya fue calificado y confirmado."}

    existing_legacy = session.query(SemanticRating).filter_by(assignment_id=assignment_id).first()
    if existing_legacy and existing_legacy.status == "confirmed":
        return {"success": False, "message": "Este video ya fue calificado (formato anterior)."}

    now = datetime.now(timezone.utc)
    group_id = evaluator.group_id

    if existing_v2:
        existing_v2.description_1_score = description_1_score
        existing_v2.description_2_score = description_2_score
        existing_v2.semantic_quality_score = None
        existing_v2.rubric_version = RUBRIC_VERSION
        existing_v2.submitted_at = now
        existing_v2.status = "confirmed"
    else:
        session.add(EvaluationResponse(
            evaluation_item_id=assignment.evaluation_item_id,
            assignment_id=assignment_id,
            group_id=group_id,
            evaluator_id=evaluator_id,
            description_1_score=description_1_score,
            description_2_score=description_2_score,
            rubric_version=RUBRIC_VERSION,
            status="confirmed",
            submitted_at=now,
        ))

    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        return {"success": False, "message": "Este video ya fue calificado (conflicto de unicidad)."}
    touch_evaluator_presence(session, evaluator_id, video_id=assignment.video_id, commit=True)

    progress = session.query(ProgressTracking).filter_by(evaluator_id=evaluator_id).first()
    completed = _count_completed(session, evaluator_id)
    if progress:
        progress.completed = completed
        session.commit()

    next_order = get_next_pending_order(session, evaluator_id)
    total = progress.total_assigned if progress else 0
    return {
        "success": True,
        "message": "Calificación confirmada.",
        "next_assignment_order": next_order,
        "completed": completed,
        "total_assigned": total,
    }


def get_progress(session: Session, evaluator_id: int) -> dict | None:
    touch_evaluator_presence(session, evaluator_id, commit=True)

    evaluator = session.query(Evaluator).filter_by(id=evaluator_id).first()
    if not evaluator:
        return None

    progress = session.query(ProgressTracking).filter_by(evaluator_id=evaluator_id).first()
    group = evaluator.group
    stratum = STRATUM_BY_GROUP.get(group.group_number) if group else None

    total = progress.total_assigned if progress else 0
    completed = _count_completed(session, evaluator_id)
    next_order = get_next_pending_order(session, evaluator_id)
    assignment_count = session.query(VideoAssignment).filter_by(
        evaluator_id=evaluator_id
    ).count()

    is_complete = (
        total > 0
        and completed >= total
        and next_order is None
    )

    return {
        "evaluator_code": evaluator.evaluator_code,
        "group_code": (group.group_code if group and group.group_code else (
            stratum.group_code if stratum else ""
        )),
        "total_assigned": total,
        "completed": completed,
        "pending": max(0, total - completed),
        "current_order": next_order if next_order is not None else (1 if total > 0 and completed < total else None),
        "is_complete": is_complete,
        "has_assignments": assignment_count > 0 and total > 0,
    }


def verify_evaluator_group(session: Session, evaluator_id: int, expected_group: int) -> bool:
    evaluator = session.query(Evaluator).filter_by(id=evaluator_id).first()
    if not evaluator or not evaluator.group:
        return False
    return evaluator.group.group_number == expected_group
