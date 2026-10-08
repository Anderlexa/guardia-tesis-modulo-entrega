"""Controller HTTP del panel de evaluación humana semántica (HMI 8000)."""

from __future__ import annotations

from typing import Any

from sqlalchemy.exc import SQLAlchemyError

from backend.human_eval_services import (
    get_human_eval_dashboard,
    human_eval_dashboard_unavailable,
)
from core.logger import get_logger
from semantic_evaluation.database.connection import get_session

logger = get_logger(__name__)


async def handle_human_eval_dashboard() -> dict[str, Any]:
    """``GET /human-eval/dashboard`` — métricas en vivo desde PostgreSQL."""
    session = get_session()
    try:
        return get_human_eval_dashboard(session)
    except SQLAlchemyError as exc:
        logger.warning("human_eval_dashboard db error: %s", exc)
        return human_eval_dashboard_unavailable("Base de evaluación no disponible.")
    finally:
        session.close()
