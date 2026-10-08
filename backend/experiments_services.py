"""Servicios HTTP para experimentos versionados y comparación."""

from __future__ import annotations

from typing import Any

from evaluation.comparison import build_master_comparison_file, compare_experiments
from evaluation.provider_comparison import compare_ai_providers
from evaluation.experiment_registry import (
    delete_lot_experiment,
    ensure_baseline_registered,
    ensure_baseline_n3_registered,
    get_experiment,
    list_experiments_grouped,
    load_experiment_results,
    results_csv_path,
    results_json_path,
)


def _ensure_experiments_ready() -> None:
    ensure_baseline_registered()
    ensure_baseline_n3_registered()


def experiments_list_service() -> dict[str, Any]:
    _ensure_experiments_ready()
    return list_experiments_grouped()


def experiment_detail_service(experiment_id: str) -> dict[str, Any]:
    _ensure_experiments_ready()
    return get_experiment(experiment_id)


def experiment_results_service(
    experiment_id: str,
    *,
    category: str | None = None,
    match: str | None = None,
) -> dict[str, Any]:
    from evaluation.batch_runner import get_batch_results

    _ensure_experiments_ready()
    return get_batch_results(
        experiment_id=experiment_id,
        category=category,
        match_filter=match,
    )


def experiments_compare_service(*, video_filename: str | None = None) -> dict[str, Any]:
    _ensure_experiments_ready()
    payload = compare_experiments(video_filename=video_filename)
    return payload


def experiments_compare_providers_service() -> dict[str, Any]:
    _ensure_experiments_ready()
    return compare_ai_providers()


def experiments_compare_lots_service(
    *,
    gemini_id: str,
    local_id: str,
    match: str | None = None,
    category: str | None = None,
    limit: int = 200,
    offset: int = 0,
) -> dict[str, Any]:
    from evaluation.lot_pairwise_compare import compare_lot_pair

    _ensure_experiments_ready()
    return compare_lot_pair(
        gemini_id,
        local_id,
        match_filter=match,
        category=category,
        limit=limit,
        offset=offset,
    )


def experiments_master_export_service() -> dict[str, Any]:
    _ensure_experiments_ready()
    payload = build_master_comparison_file()
    from config import settings
    from core.utils import save_json

    path = settings.BATCH_COMPARISON_DIR / "master_comparison.json"
    save_json(path, payload)
    payload["master_path"] = str(path)
    return payload


def experiment_delete_service(experiment_id: str) -> dict[str, Any]:
    _ensure_experiments_ready()
    return delete_lot_experiment(experiment_id)


def experiment_ai_documentation_service(experiment_id: str) -> dict[str, Any]:
    """Prompt y configuración Gemini usados en una corrida (documentación tesis)."""
    from core.prompt_registry import resolve_ai_documentation_for_experiment

    _ensure_experiments_ready()
    data = load_experiment_results(experiment_id)
    if not data:
        return {
            "found": False,
            "experiment_id": experiment_id,
            "message": "No hay results.json para este experimento.",
        }
    doc = resolve_ai_documentation_for_experiment(data)
    doc["experiment_id"] = experiment_id
    return doc


def experiment_artifacts_urls(experiment_id: str) -> dict[str, str]:
    """URLs públicas bajo /artifacts/experiments/."""
    rj = results_json_path(experiment_id)
    rc = results_csv_path(experiment_id)
    base = "/artifacts/experiments"
    return {
        "json_url": f"{base}/{experiment_id}/{rj.name}",
        "csv_url": f"{base}/{experiment_id}/{rc.name}",
    }
