"""Controllers de experimentos versionados."""

from __future__ import annotations

from typing import Any

from fastapi import HTTPException

from backend.experiments_services import (
    experiment_ai_documentation_service,
    experiment_delete_service,
    experiment_detail_service,
    experiment_results_service,
    experiments_compare_lots_service,
    experiments_compare_providers_service,
    experiments_compare_service,
    experiments_list_service,
    experiments_master_export_service,
)


async def handle_list_experiments() -> dict[str, Any]:
    return experiments_list_service()


async def handle_get_experiment(experiment_id: str) -> dict[str, Any]:
    return experiment_detail_service(experiment_id)


async def handle_experiment_results(
    experiment_id: str,
    *,
    category: str | None = None,
    match: str | None = None,
) -> dict[str, Any]:
    return experiment_results_service(experiment_id, category=category, match=match)


async def handle_experiment_ai_documentation(experiment_id: str) -> dict[str, Any]:
    return experiment_ai_documentation_service(experiment_id)


async def handle_compare_experiments(*, video: str | None = None) -> dict[str, Any]:
    return experiments_compare_service(video_filename=video)


async def handle_compare_providers() -> dict[str, Any]:
    return experiments_compare_providers_service()


async def handle_compare_lots(
    gemini_id: str,
    local_id: str,
    match: str | None = None,
    category: str | None = None,
    limit: int = 200,
    offset: int = 0,
) -> dict[str, Any]:
    try:
        return experiments_compare_lots_service(
            gemini_id=gemini_id,
            local_id=local_id,
            match=match,
            category=category,
            limit=limit,
            offset=offset,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


async def handle_master_comparison() -> dict[str, Any]:
    return experiments_master_export_service()


async def handle_delete_experiment(experiment_id: str) -> dict[str, Any]:
    try:
        return experiment_delete_service(experiment_id)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
