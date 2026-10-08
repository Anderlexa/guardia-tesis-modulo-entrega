"""Controllers HTTP del modo evaluación masiva."""

from __future__ import annotations

from typing import Any

from backend.batch_services import (
    batch_catalog_service,
    batch_reanalyze_eligibility_service,
    batch_reanalyze_start_service,
    batch_reanalyze_status_service,
    batch_reset_service,
    batch_results_service,
    batch_start_service,
    batch_status_service,
    batch_stop_service,
    batch_summary_service,
    batch_variant_clip_service,
)


async def handle_batch_catalog() -> dict[str, Any]:
    return batch_catalog_service()


async def handle_batch_start(
    *,
    n: int,
    experiment_id: str | None = None,
    force: bool = False,
    provider: str = "gemini",
    resume_from_filename: str | None = None,
    selection_strategy: str | None = None,
) -> dict[str, Any]:
    return batch_start_service(
        n=n,
        experiment_id=experiment_id,
        force=force,
        provider=provider,
        resume_from_filename=resume_from_filename,
        selection_strategy=selection_strategy,
    )


async def handle_batch_stop() -> dict[str, Any]:
    return batch_stop_service()


async def handle_batch_reset() -> dict[str, Any]:
    return batch_reset_service()


async def handle_batch_status() -> dict[str, Any]:
    return batch_status_service()


async def handle_batch_results(
    *,
    experiment_id: str | None = None,
    category: str | None = None,
    match: str | None = None,
    variant: str | None = None,
) -> dict[str, Any]:
    return batch_results_service(
        experiment_id=experiment_id,
        category=category,
        match_filter=match,
        variant=variant,
    )


async def handle_batch_summary(
    *,
    experiment_id: str | None = None,
    variant: str | None = None,
) -> dict[str, Any]:
    return batch_summary_service(experiment_id=experiment_id, variant=variant)


async def handle_batch_reanalyze_eligibility(*, experiment_id: str) -> dict[str, Any]:
    return batch_reanalyze_eligibility_service(experiment_id=experiment_id)


async def handle_batch_reanalyze_start(
    *,
    experiment_id: str,
    selection_strategy: str | None = None,
) -> dict[str, Any]:
    return batch_reanalyze_start_service(
        experiment_id=experiment_id,
        selection_strategy=selection_strategy,
    )


async def handle_batch_reanalyze_status() -> dict[str, Any]:
    return batch_reanalyze_status_service()


async def handle_batch_variant_clip(
    *,
    experiment_id: str,
    video_filename: str,
    variant: str,
) -> dict[str, Any]:
    return batch_variant_clip_service(
        experiment_id=experiment_id,
        video_filename=video_filename,
        variant=variant,
    )
