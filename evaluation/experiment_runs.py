"""Listado de casos desde resultados persistidos de un experimento (lote batch)."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from config import settings
from evaluation.category_match import normalize_to_slug
from evaluation.experiment_registry import (
    is_known_experiment_id,
    load_experiment_results,
    lot_provider_from_id,
    validate_experiment_id,
)


def _parse_item_timestamp(row: dict[str, Any]) -> float:
    raw = row.get("timestamp") or row.get("processed_at")
    if not raw:
        return 0.0
    try:
        if isinstance(raw, (int, float)):
            return float(raw)
        text = str(raw).replace("Z", "+00:00")
        return datetime.fromisoformat(text).timestamp()
    except (TypeError, ValueError):
        return 0.0


def _build_collage_url(collage_path: str | None) -> str | None:
    if not collage_path:
        return None
    name = Path(collage_path).name
    if not name:
        return None
    return f"{settings.ARTIFACTS_URL_PATH}/collages/{name}"


def _category_matches(row: dict[str, Any], slug: str | None, *, field: str) -> bool:
    if not slug:
        return True
    if field == "ground_truth":
        raw = row.get("ground_truth_category") or row.get("ground_truth_eval_category")
    else:
        raw = (
            row.get("categoria_normalizada")
            or row.get("predicted_category_normalized")
            or row.get("predicted_category")
        )
    if not raw:
        return False
    row_slug, _, _ = normalize_to_slug(str(raw))
    return row_slug == slug


def _ensure_runs_index(experiment_id: str) -> list[dict[str, Any]] | None:
    """Carga el índice ligero; lo genera una vez si falta."""
    from evaluation.runs_index import load_runs_index, save_runs_index

    indexed = load_runs_index(experiment_id)
    if indexed is not None:
        return indexed

    data = load_experiment_results(experiment_id)
    if not data:
        return None
    items = data.get("items") if isinstance(data.get("items"), list) else []
    if not items:
        return []

    save_runs_index(
        experiment_id,
        items,
        n_frames=data.get("n_frames"),
        model_provider=data.get("model_provider"),
    )
    return load_runs_index(experiment_id)


def list_runs_from_experiment(
    experiment_id: str,
    *,
    limit: int = 300,
    provider: str | None = None,
    n_frames: int | None = None,
    match: str | None = None,
    ground_truth_category: str | None = None,
    predicted_category: str | None = None,
) -> list[dict[str, Any]]:
    """Convierte ``items`` del JSON del experimento al formato de ``/runs``."""
    eid = validate_experiment_id(experiment_id)

    gt_filter: str | None = None
    if ground_truth_category:
        gt_filter, _, _ = normalize_to_slug(ground_truth_category)
    pred_filter: str | None = None
    if predicted_category:
        pred_filter, _, _ = normalize_to_slug(predicted_category)

    indexed = _ensure_runs_index(eid)
    if indexed is not None:
        runs = indexed
        if provider and provider.lower() in ("gemini", "local"):
            runs = [r for r in runs if (r.get("model_provider") or "").lower() == provider.lower()]
        if n_frames is not None:
            runs = [r for r in runs if r.get("n_requested") == n_frames]
        if match == "ok":
            runs = [r for r in runs if r.get("category_match") is True]
        elif match == "fail":
            runs = [r for r in runs if r.get("category_match") is False]
        if gt_filter:
            runs = [r for r in runs if _category_matches(r, gt_filter, field="ground_truth")]
        if pred_filter:
            runs = [r for r in runs if _category_matches(r, pred_filter, field="predicted")]
        return runs[:limit]

    data = load_experiment_results(eid)
    if not data:
        return []

    items = data.get("items") if isinstance(data.get("items"), list) else []
    exp_n = data.get("n_frames")
    model_provider = (data.get("model_provider") or lot_provider_from_id(eid)).lower()

    if provider and provider.lower() in ("gemini", "local") and model_provider != provider.lower():
        return []

    out: list[dict[str, Any]] = []
    for row in items:
        clip_id = row.get("clip_id")
        if not clip_id:
            continue

        run_n = row.get("n_frames") or exp_n
        if n_frames is not None and run_n != n_frames:
            continue

        cat_match = row.get("category_match")
        if match == "ok" and cat_match is not True:
            continue
        if match == "fail" and cat_match is not False:
            continue
        if gt_filter and not _category_matches(row, gt_filter, field="ground_truth"):
            continue
        if pred_filter and not _category_matches(row, pred_filter, field="predicted"):
            continue

        category = (
            row.get("categoria_normalizada")
            or row.get("predicted_category_normalized")
            or row.get("predicted_category")
        )
        ts = _parse_item_timestamp(row)
        created_at = (
            row.get("timestamp")
            or row.get("processed_at")
            or datetime.fromtimestamp(ts, tz=timezone.utc).isoformat()
            if ts
            else None
        )

        out.append(
            {
                "clip_id": clip_id,
                "pipeline_metadata_url": f"{settings.ARTIFACTS_URL_PATH}/metadata/{clip_id}.json",
                "collage_url": _build_collage_url(row.get("collage_path")),
                "video_url": None,
                "n_requested": run_n,
                "model_provider": (row.get("model_provider") or model_provider),
                "category": category,
                "experiment_id": row.get("experiment_id") or eid,
                "video_filename": row.get("video_filename") or row.get("filename"),
                "ground_truth_category": row.get("ground_truth_category"),
                "category_match": cat_match,
                "operator_validation": {"status": "pending"},
                "created_at": created_at,
                "_sort_key": ts,
            }
        )

    out.sort(key=lambda it: it.get("_sort_key") or 0, reverse=True)
    for it in out:
        it.pop("_sort_key", None)
    return out[:limit]
