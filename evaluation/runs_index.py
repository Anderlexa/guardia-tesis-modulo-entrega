"""Índice ligero de runs por experimento (carga rápida en HMI)."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from config import settings
from core.utils import save_json
from evaluation.experiment_registry import experiment_dir, lot_provider_from_id


def runs_index_path(experiment_id: str) -> Path:
    return experiment_dir(experiment_id) / "runs_index.json"


def _build_collage_url(collage_path: str | None) -> str | None:
    if not collage_path:
        return None
    name = Path(collage_path).name
    return f"{settings.ARTIFACTS_URL_PATH}/collages/{name}" if name else None


def build_runs_index_entries(
    items: list[dict[str, Any]],
    *,
    experiment_id: str,
    n_frames: int | None,
    model_provider: str | None = None,
) -> list[dict[str, Any]]:
    """Reduce items del lote al payload mínimo para el listado del historial."""
    prov = model_provider or lot_provider_from_id(experiment_id)
    exp_n = n_frames
    out: list[dict[str, Any]] = []

    for row in items:
        clip_id = row.get("clip_id")
        if not clip_id:
            continue
        run_n = row.get("n_frames") or exp_n
        ts = row.get("timestamp") or row.get("processed_at")
        created_at = ts
        if not created_at:
            created_at = datetime.now(timezone.utc).isoformat()

        category = (
            row.get("categoria_normalizada")
            or row.get("predicted_category_normalized")
            or row.get("predicted_category")
        )
        out.append(
            {
                "clip_id": clip_id,
                "pipeline_metadata_url": f"{settings.ARTIFACTS_URL_PATH}/metadata/{clip_id}.json",
                "collage_url": _build_collage_url(row.get("collage_path")),
                "video_url": None,
                "n_requested": run_n,
                "model_provider": row.get("model_provider") or prov,
                "category": category,
                "experiment_id": row.get("experiment_id") or experiment_id,
                "video_filename": row.get("video_filename") or row.get("filename"),
                "ground_truth_category": row.get("ground_truth_category"),
                "category_match": row.get("category_match"),
                "operator_validation": {"status": "pending"},
                "created_at": created_at,
                "success": bool(row.get("success", True)),
            }
        )

    def _sort_key(it: dict[str, Any]) -> str:
        return str(it.get("created_at") or "")

    out.sort(key=_sort_key, reverse=True)
    return out


def save_runs_index(
    experiment_id: str,
    items: list[dict[str, Any]],
    *,
    n_frames: int | None,
    model_provider: str | None = None,
) -> Path:
    entries = build_runs_index_entries(
        items,
        experiment_id=experiment_id,
        n_frames=n_frames,
        model_provider=model_provider,
    )
    path = runs_index_path(experiment_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    save_json(
        path,
        {
            "experiment_id": experiment_id,
            "count": len(entries),
            "updated_at": datetime.now(timezone.utc).isoformat(),
            "runs": entries,
        },
    )
    return path


def load_runs_index(experiment_id: str) -> list[dict[str, Any]] | None:
    path = runs_index_path(experiment_id)
    if not path.is_file():
        return None
    import json

    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    runs = data.get("runs")
    return runs if isinstance(runs, list) else None
