"""Orquestación del panel de evaluación humana semántica (HMI puerto 8000).

Lee la misma base PostgreSQL que la app 8100 (`SEMANTIC_EVAL_DATABASE_URL`).
No contiene lógica HTTP; solo agregaciones para el dashboard en tiempo casi real.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.error import URLError
from urllib.request import urlopen

from sqlalchemy import func, text
from sqlalchemy.orm import Session

from config import settings
from semantic_evaluation.config import (
    EVALUATORS_PER_GROUP,
    ITEMS_PER_EVALUATOR,
    NUM_GROUPS,
    RUBRIC_VERSION,
    TOTAL_EVALUATORS,
)
from semantic_evaluation.database.models import (
    EvaluationItem,
    EvaluationResponse,
    Evaluator,
    EvaluatorGroup,
    ProgressTracking,
)
from semantic_evaluation.sampling.strata import EVAL_STRATA


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _active_window_minutes() -> int:
    return int(getattr(settings, "EVAL_ACTIVE_WINDOW_MINUTES", 10))


def _public_base_url() -> str:
    return getattr(settings, "EVAL_PUBLIC_BASE_URL", "https://eval.guardiatic.xyz").rstrip("/")


def _eval_app_local_url() -> str:
    return getattr(settings, "EVAL_APP_LOCAL_URL", "http://127.0.0.1:8100").rstrip("/")


def _eval_app_reachable() -> bool:
    url = _eval_app_local_url() + "/"
    try:
        with urlopen(url, timeout=2.5) as resp:
            return 200 <= resp.status < 400
    except (URLError, OSError, ValueError):
        return False


def _group_public_url(group_code: str) -> str:
    return f"{_public_base_url()}/eval/{group_code}"


def _fetch_active_evaluator_ids(session: Session, window_minutes: int) -> set[int]:
    """Evaluadores con actividad reciente (comparación en PostgreSQL, evita bugs de TZ)."""
    rows = session.execute(
        text("""
            SELECT evaluator_id
            FROM progress_tracking
            WHERE last_activity IS NOT NULL
              AND last_activity >= NOW() - make_interval(mins => :mins)
        """),
        {"mins": window_minutes},
    ).fetchall()
    return {row[0] for row in rows}


def get_human_eval_dashboard(session: Session) -> dict[str, Any]:
    """Estado agregado para el panel de monitoreo en la HMI."""
    window_minutes = _active_window_minutes()
    now = _utcnow()
    active_ids = _fetch_active_evaluator_ids(session, window_minutes)

    confirmed_q = session.query(EvaluationResponse).filter(
        EvaluationResponse.status == "confirmed"
    )
    total_responses = confirmed_q.count()
    avg_score = session.query(
        func.avg(
            (EvaluationResponse.description_1_score + EvaluationResponse.description_2_score) / 2.0
        )
    ).filter(
        EvaluationResponse.status == "confirmed",
        EvaluationResponse.description_1_score.isnot(None),
        EvaluationResponse.description_2_score.isnot(None),
    ).scalar()
    if avg_score is None:
        avg_score = session.query(func.avg(EvaluationResponse.semantic_quality_score)).filter(
            EvaluationResponse.status == "confirmed",
            EvaluationResponse.semantic_quality_score.isnot(None),
        ).scalar()
    responses_last_hour = confirmed_q.filter(
        EvaluationResponse.submitted_at >= now - timedelta(hours=1)
    ).count()

    total_assigned = (
        session.query(func.coalesce(func.sum(ProgressTracking.total_assigned), 0)).scalar() or 0
    )
    completion_pct = round(100.0 * total_responses / total_assigned, 1) if total_assigned else 0.0

    groups_payload: list[dict[str, Any]] = []
    active_total = 0

    stratum_by_num = {s.group_number: s for s in EVAL_STRATA}

    db_groups = (
        session.query(EvaluatorGroup)
        .order_by(EvaluatorGroup.group_number)
        .all()
    )

    for group in db_groups:
        stratum = stratum_by_num.get(group.group_number)
        group_code = (group.group_code or (stratum.group_code if stratum else f"g{group.group_number}")).lower()
        display_name = group.name or (stratum.group_name if stratum else group_code.upper())

        evaluators = (
            session.query(Evaluator)
            .filter_by(group_id=group.id, is_active=True)
            .order_by(Evaluator.position_in_group)
            .all()
        )

        group_responses = session.query(EvaluationResponse).join(
            Evaluator, Evaluator.id == EvaluationResponse.evaluator_id
        ).filter(
            Evaluator.group_id == group.id,
            EvaluationResponse.status == "confirmed",
        )
        responses_confirmed = group_responses.count()
        group_avg = group_responses.with_entities(
            func.avg(
                (EvaluationResponse.description_1_score + EvaluationResponse.description_2_score) / 2.0
            )
        ).filter(
            EvaluationResponse.description_1_score.isnot(None),
            EvaluationResponse.description_2_score.isnot(None),
        ).scalar()
        if group_avg is None:
            group_avg = group_responses.with_entities(
                func.avg(EvaluationResponse.semantic_quality_score)
            ).filter(EvaluationResponse.semantic_quality_score.isnot(None)).scalar()
        expected = 0
        for ev in evaluators:
            prog = session.query(ProgressTracking).filter_by(evaluator_id=ev.id).first()
            expected += prog.total_assigned if prog and prog.total_assigned else ITEMS_PER_EVALUATOR

        evaluators_progress: list[dict[str, Any]] = []
        active_in_group: list[dict[str, Any]] = []

        for ev in evaluators:
            prog = session.query(ProgressTracking).filter_by(evaluator_id=ev.id).first()
            completed = session.query(EvaluationResponse).filter_by(
                evaluator_id=ev.id, status="confirmed"
            ).count()
            total = prog.total_assigned if prog else ITEMS_PER_EVALUATOR
            last_act = prog.last_activity if prog else None
            is_active = ev.id in active_ids

            row = {
                "evaluator_code": ev.evaluator_code,
                "completed": completed,
                "total_assigned": total,
                "last_activity": last_act.isoformat() if last_act else None,
                "is_active": is_active,
            }
            evaluators_progress.append(row)
            if is_active:
                active_in_group.append({
                    "evaluator_code": ev.evaluator_code,
                    "completed": completed,
                    "total_assigned": total,
                    "last_activity": row["last_activity"],
                })
                active_total += 1

        groups_payload.append({
            "group_number": group.group_number,
            "group_code": group_code,
            "group_name": display_name,
            "public_url": _group_public_url(group_code),
            "evaluators_count": len(evaluators),
            "responses_confirmed": responses_confirmed,
            "expected_responses": expected,
            "completion_pct": round(100.0 * responses_confirmed / expected, 1) if expected else 0.0,
            "avg_score": round(float(group_avg), 2) if group_avg is not None else None,
            "active_evaluators": active_in_group,
            "evaluators": evaluators_progress,
        })

    recent_rows = (
        session.query(EvaluationResponse, Evaluator, EvaluatorGroup, EvaluationItem)
        .join(Evaluator, Evaluator.id == EvaluationResponse.evaluator_id)
        .join(EvaluatorGroup, EvaluatorGroup.id == EvaluationResponse.group_id)
        .join(EvaluationItem, EvaluationItem.id == EvaluationResponse.evaluation_item_id)
        .filter(EvaluationResponse.status == "confirmed")
        .order_by(EvaluationResponse.submitted_at.desc())
        .limit(40)
        .all()
    )

    recent_responses = [
        {
            "id": resp.id,
            "submitted_at": resp.submitted_at.isoformat() if resp.submitted_at else None,
            "description_1_score": resp.description_1_score,
            "description_2_score": resp.description_2_score,
            "semantic_quality_score": resp.semantic_quality_score,
            "evaluator_code": ev.evaluator_code,
            "group_code": (grp.group_code or f"g{grp.group_number}").lower(),
            "group_name": grp.name,
            "video_label": item.video_label,
            "description_1_source": item.description_1_source,
            "description_2_source": item.description_2_source,
        }
        for resp, ev, grp, item in recent_rows
    ]

    evaluators_complete = sum(
        1 for g in groups_payload
        for e in g["evaluators"]
        if e["total_assigned"] and e["completed"] >= e["total_assigned"]
    )

    return {
        "success": True,
        "generated_at": now.isoformat(),
        "eval_public_base_url": _public_base_url(),
        "eval_app_reachable": _eval_app_reachable(),
        "active_window_minutes": _active_window_minutes(),
        "rubric_version": RUBRIC_VERSION,
        "study": {
            "groups": NUM_GROUPS,
            "evaluators_per_group": EVALUATORS_PER_GROUP,
            "items_per_evaluator": ITEMS_PER_EVALUATOR,
            "total_evaluators": TOTAL_EVALUATORS,
        },
        "summary": {
            "total_evaluators": TOTAL_EVALUATORS,
            "evaluators_complete": evaluators_complete,
            "total_assigned": int(total_assigned),
            "responses_confirmed": total_responses,
            "completion_pct": completion_pct,
            "avg_score": round(float(avg_score), 2) if avg_score is not None else None,
            "responses_last_hour": responses_last_hour,
            "active_evaluators": active_total,
        },
        "groups": groups_payload,
        "recent_responses": recent_responses,
    }


def human_eval_dashboard_unavailable(reason: str) -> dict[str, Any]:
    """Respuesta degradada cuando la BD de evaluación no está disponible."""
    groups = [
        {
            "group_number": s.group_number,
            "group_code": s.group_code,
            "group_name": s.group_name,
            "public_url": _group_public_url(s.group_code),
            "evaluators_count": EVALUATORS_PER_GROUP,
            "responses_confirmed": 0,
            "expected_responses": EVALUATORS_PER_GROUP * ITEMS_PER_EVALUATOR,
            "completion_pct": 0.0,
            "avg_score": None,
            "active_evaluators": [],
            "evaluators": [],
        }
        for s in EVAL_STRATA
    ]
    return {
        "success": False,
        "error": reason,
        "generated_at": _utcnow().isoformat(),
        "eval_public_base_url": _public_base_url(),
        "eval_app_reachable": _eval_app_reachable(),
        "active_window_minutes": _active_window_minutes(),
        "study": {
            "groups": NUM_GROUPS,
            "evaluators_per_group": EVALUATORS_PER_GROUP,
            "items_per_evaluator": ITEMS_PER_EVALUATOR,
            "total_evaluators": TOTAL_EVALUATORS,
        },
        "summary": {
            "total_evaluators": TOTAL_EVALUATORS,
            "evaluators_complete": 0,
            "total_assigned": TOTAL_EVALUATORS * ITEMS_PER_EVALUATOR,
            "responses_confirmed": 0,
            "completion_pct": 0.0,
            "avg_score": None,
            "responses_last_hour": 0,
            "active_evaluators": 0,
        },
        "groups": groups,
        "recent_responses": [],
    }
