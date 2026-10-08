"""API routes for the semantic evaluation app."""
from fastapi import APIRouter, HTTPException, Depends, Header
from sqlalchemy.orm import Session

from semantic_evaluation.database.connection import get_session
from semantic_evaluation.database.models import Evaluator
from semantic_evaluation.api import schemas, services

router = APIRouter(prefix="/api/eval", tags=["evaluation"])


def _get_db():
    session = get_session()
    try:
        yield session
    finally:
        session.close()


@router.post("/login", response_model=schemas.LoginResponse)
def login(
    req: schemas.LoginRequest,
    db: Session = Depends(_get_db),
    x_locked_group: int | None = Header(default=None, alias="X-Locked-Group"),
):
    result = services.authenticate_evaluator(
        db,
        req.group_number,
        req.evaluator_position,
        locked_group_number=x_locked_group,
    )
    if not result:
        raise HTTPException(
            status_code=404,
            detail="Evaluador no encontrado o grupo incorrecto para este enlace.",
        )
    return result


@router.get("/assignment/{evaluator_id}/{order}", response_model=schemas.BlindComparisonEvaluation)
def get_assignment(
    evaluator_id: int,
    order: int,
    db: Session = Depends(_get_db),
    x_locked_group: int | None = Header(default=None, alias="X-Locked-Group"),
):
    if x_locked_group is not None and not services.verify_evaluator_group(
        db, evaluator_id, x_locked_group
    ):
        raise HTTPException(status_code=403, detail="Acceso denegado: grupo incorrecto.")
    data = services.get_evaluation_data(db, evaluator_id, order)
    if not data:
        raise HTTPException(status_code=404, detail="Asignación no encontrada.")
    return data


@router.get("/next/{evaluator_id}")
def get_next(
    evaluator_id: int,
    db: Session = Depends(_get_db),
    x_locked_group: int | None = Header(default=None, alias="X-Locked-Group"),
):
    if x_locked_group is not None and not services.verify_evaluator_group(
        db, evaluator_id, x_locked_group
    ):
        raise HTTPException(status_code=403, detail="Acceso denegado: grupo incorrecto.")
    next_order = services.get_next_pending_order(db, evaluator_id)
    if next_order is None:
        progress = services.get_progress(db, evaluator_id)
        if progress and progress["completed"] > 0:
            return {"next_order": None, "is_complete": True, "message": "Has completado todas tus evaluaciones."}
        raise HTTPException(status_code=404, detail="No hay asignaciones pendientes.")
    return {"next_order": next_order, "is_complete": False}


@router.post("/rate", response_model=schemas.SubmitRatingResponse)
def submit_rating(
    req: schemas.SubmitRatingRequest,
    evaluator_id: int,
    db: Session = Depends(_get_db),
    x_locked_group: int | None = Header(default=None, alias="X-Locked-Group"),
):
    if x_locked_group is not None and not services.verify_evaluator_group(
        db, evaluator_id, x_locked_group
    ):
        raise HTTPException(status_code=403, detail="Acceso denegado: grupo incorrecto.")
    result = services.submit_rating(
        db,
        evaluator_id,
        req.assignment_id,
        req.description_1_score,
        req.description_2_score,
    )
    if not result["success"]:
        raise HTTPException(status_code=409, detail=result["message"])
    return result


@router.get("/progress/{evaluator_id}", response_model=schemas.ProgressResponse)
def get_progress(
    evaluator_id: int,
    db: Session = Depends(_get_db),
    x_locked_group: int | None = Header(default=None, alias="X-Locked-Group"),
):
    if x_locked_group is not None and not services.verify_evaluator_group(
        db, evaluator_id, x_locked_group
    ):
        raise HTTPException(status_code=403, detail="Acceso denegado: grupo incorrecto.")
    result = services.get_progress(db, evaluator_id)
    if result is None:
        raise HTTPException(
            status_code=404,
            detail="Sesión de evaluador no válida. Vuelve a iniciar desde el enlace de tu grupo.",
        )
    return result


@router.post("/presence")
def touch_presence(
    evaluator_id: int,
    db: Session = Depends(_get_db),
    x_locked_group: int | None = Header(default=None, alias="X-Locked-Group"),
):
    """Heartbeat de actividad mientras el evaluador tiene la sesión abierta."""
    if x_locked_group is not None and not services.verify_evaluator_group(
        db, evaluator_id, x_locked_group
    ):
        raise HTTPException(status_code=403, detail="Acceso denegado: grupo incorrecto.")
    evaluator = db.query(Evaluator).filter_by(id=evaluator_id).first()
    if not evaluator:
        raise HTTPException(status_code=404, detail="Evaluador no encontrado.")
    services.touch_evaluator_presence(db, evaluator_id, commit=True)
    return {"success": True}
