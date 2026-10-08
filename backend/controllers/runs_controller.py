"""Controllers HTTP para reabrir runs previos por ``clip_id``.

Responsabilidad: traducir errores de dominio (``RunNotFoundError``) a
``HTTPException(404)`` y delegar TODA la lógica al servicio. Sin lectura
de disco directa, sin construcción de rutas.
"""

from __future__ import annotations

from typing import Any

from fastapi import HTTPException

from backend.schemas import OperatorValidationRequest
from backend.services import (
    InvalidOperatorValidationError,
    RunNotFoundError,
    get_run_metadata_service,
    get_run_summary_service,
    list_runs_service,
    save_operator_validation_service,
)


async def handle_list_runs(
    limit: int = 50,
    provider: str | None = None,
    experiment_id: str | None = None,
    n_frames: int | None = None,
    match: str | None = None,
    ground_truth_category: str | None = None,
    predicted_category: str | None = None,
) -> dict[str, Any]:
    return list_runs_service(
        limit=limit,
        provider=provider,
        experiment_id=experiment_id,
        n_frames=n_frames,
        match=match,
        ground_truth_category=ground_truth_category,
        predicted_category=predicted_category,
    )


async def handle_get_run_summary(clip_id: str) -> dict[str, Any]:
    try:
        return get_run_summary_service(clip_id)
    except RunNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


async def handle_get_run_metadata(clip_id: str) -> dict[str, Any]:
    try:
        return get_run_metadata_service(clip_id)
    except RunNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


async def handle_save_operator_validation(
    clip_id: str,
    body: OperatorValidationRequest,
) -> dict[str, Any]:
    try:
        return save_operator_validation_service(
            clip_id,
            body.status,
            action=body.action,
            note=body.note,
        )
    except RunNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except InvalidOperatorValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
