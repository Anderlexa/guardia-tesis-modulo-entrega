"""Servicios HTTP del modo evaluación masiva (delegación en ``evaluation``)."""

from __future__ import annotations

from typing import Any

from evaluation.batch_catalog import catalog_to_dicts, discover_batch_clips, resolve_batch_root
from evaluation.batch_runner import (
    get_batch_results,
    get_batch_status,
    get_batch_summary,
    reset_batch_runtime_state,
    start_batch_evaluation,
    stop_batch_evaluation,
)


def batch_catalog_service() -> dict[str, Any]:
    items = discover_batch_clips()
    root = resolve_batch_root()
    by_folder: dict[str, int] = {}
    for item in items:
        by_folder[item.folder_name] = by_folder.get(item.folder_name, 0) + 1
    return {
        "clips_root": str(root),
        "total": len(items),
        "by_folder": by_folder,
        "items": catalog_to_dicts(items),
    }


def batch_start_service(
    *,
    n: int,
    experiment_id: str | None = None,
    force: bool = False,
    provider: str = "gemini",
    resume_from_filename: str | None = None,
    selection_strategy: str | None = None,
) -> dict[str, Any]:
    return start_batch_evaluation(
        n=n,
        experiment_id=experiment_id,
        force=force,
        provider=provider,
        resume_from_filename=resume_from_filename,
        selection_strategy=selection_strategy,
    )


def batch_stop_service() -> dict[str, Any]:
    return stop_batch_evaluation()


def batch_reset_service() -> dict[str, Any]:
    return reset_batch_runtime_state()


def batch_status_service() -> dict[str, Any]:
    return get_batch_status()


def batch_results_service(
    *,
    experiment_id: str | None = None,
    category: str | None = None,
    match_filter: str | None = None,
    variant: str | None = None,
) -> dict[str, Any]:
    return get_batch_results(
        experiment_id=experiment_id,
        category=category,
        match_filter=match_filter,
        variant=variant,
    )


def batch_summary_service(
    *,
    experiment_id: str | None = None,
    variant: str | None = None,
) -> dict[str, Any]:
    return get_batch_summary(experiment_id=experiment_id, variant=variant)


def batch_reanalyze_eligibility_service(*, experiment_id: str) -> dict[str, Any]:
    from evaluation.batch_reanalyze import get_reanalyze_eligibility

    return get_reanalyze_eligibility(experiment_id)


def batch_reanalyze_start_service(
    *,
    experiment_id: str,
    selection_strategy: str | None = None,
) -> dict[str, Any]:
    from evaluation.batch_reanalyze import start_reanalyze_failed

    return start_reanalyze_failed(
        experiment_id=experiment_id,
        selection_strategy=selection_strategy,
    )


def batch_reanalyze_status_service() -> dict[str, Any]:
    from evaluation.batch_reanalyze import get_reanalyze_status

    return get_reanalyze_status()


def batch_variant_clip_service(
    *,
    experiment_id: str,
    video_filename: str,
    variant: str,
) -> dict[str, Any]:
    from evaluation.batch_variants import variant_clip_map

    mapping = variant_clip_map(experiment_id, variant)
    clip_id = mapping.get(video_filename)
    if not clip_id:
        return {
            "success": False,
            "error": {"code": "variant_clip_not_found", "message": "Sin reanálisis para este clip."},
        }
    from backend.services import get_run_summary_service

    try:
        summary = get_run_summary_service(clip_id)
    except Exception as exc:  # noqa: BLE001
        return {"success": False, "error": {"code": "run_load_error", "message": str(exc)}}
    return {
        "success": True,
        "clip_id": clip_id,
        "video_filename": video_filename,
        "variant": variant,
        "experiment_id": experiment_id,
        "run": summary,
    }
