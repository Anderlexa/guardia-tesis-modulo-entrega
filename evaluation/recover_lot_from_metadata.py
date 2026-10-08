"""Recupera results.json de un lote interrumpido desde pipeline_metadata + gemini_json."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from config import settings
from core.prompts import PROMPT_VERSION
from evaluation.batch_catalog import discover_batch_clips
from evaluation.batch_metrics import match_flags_for_item
from evaluation.batch_runner import _compute_summary, export_items_csv
from evaluation.experiment_registry import (
    BATCH_TYPE_EVAL,
    parse_lot_id,
    results_csv_path,
    results_json_path,
    upsert_registry_entry,
)
from core.category_catalog import normalize_to_slug, slug_to_spanish_label
from core.utils import save_json


def _latest_gemini_json(clip_id: str) -> dict[str, Any] | None:
    root = settings.GEMINI_JSON_DIR
    matches = sorted(root.glob(f"{clip_id}__*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    for path in matches:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
        except (OSError, json.JSONDecodeError):
            continue
    return None


def _build_item_from_metadata(
    meta: dict[str, Any],
    catalog_by_name: dict[str, Any],
    *,
    experiment_id: str,
    batch_id: str,
    n_frames: int,
    model_provider: str,
) -> dict[str, Any] | None:
    be = meta.get("batch_eval")
    if not isinstance(be, dict) or be.get("batch_id") != batch_id:
        return None
    filename = be.get("video_filename")
    if not filename or filename not in catalog_by_name:
        return None
    cat_item = catalog_by_name[filename]
    clip_id = meta.get("clip_id") or ""
    model_output = _latest_gemini_json(clip_id) or {}
    success = bool(model_output.get("categoria_normalizada") or model_output.get("category"))
    predicted_raw = model_output.get("categoria_probable") or model_output.get("category")
    predicted_slug = model_output.get("category_slug") or normalize_to_slug(str(predicted_raw or ""))[0]
    predicted_norm = (
        model_output.get("categoria_normalizada") or slug_to_spanish_label(predicted_slug)
    )
    flags = match_flags_for_item(cat_item.ground_truth_category, model_output) if success else {
        "category_match": False,
        "category_match_canonical": False,
        "category_match_strict": False,
    }
    parsed = parse_lot_id(experiment_id)
    collage = meta.get("collage_path") or ""
    collage_url = f"/artifacts/collages/{Path(collage).name}" if collage else None
    clip_path = meta.get("clip_path") or cat_item.filepath
    return {
        "experiment_id": experiment_id,
        "lot_number": parsed[1] if parsed else None,
        "batch_type": BATCH_TYPE_EVAL,
        "n_frames": n_frames,
        "model_provider": model_provider,
        "video_filename": filename,
        "timestamp": be.get("processed_at"),
        "batch_id": batch_id,
        "index": cat_item.index,
        "filename": filename,
        "filepath": cat_item.filepath,
        "folder_name": cat_item.folder_name,
        "ground_truth_category": cat_item.ground_truth_category,
        "predicted_category_raw": predicted_raw,
        "predicted_category": predicted_raw,
        "predicted_category_slug": predicted_slug,
        "predicted_category_normalized": predicted_norm,
        "categoria_normalizada": predicted_norm,
        "confianza": model_output.get("confianza"),
        "justificacion_breve": model_output.get("justificacion_breve"),
        "normalization_corrected": bool(model_output.get("normalization_corrected")),
        "normalization_reason": model_output.get("normalization_reason"),
        "category_match": success and flags["category_match"],
        "category_match_canonical": success and flags["category_match_canonical"],
        "category_match_strict": success and flags["category_match_strict"],
        "clip_id": clip_id,
        "collage_url": collage_url,
        "video_url": None,
        "narrative_before": model_output.get("before"),
        "narrative_during": model_output.get("during"),
        "narrative_after": model_output.get("after"),
        "evidences": model_output.get("evidences") if isinstance(model_output.get("evidences"), list) else [],
        "trigger_frame_index": model_output.get("trigger_frame_index"),
        "processing_time_sec": float(meta.get("processing_time_sec") or 0),
        "processing_timings_sec": meta.get("processing_timings_sec"),
        "success": success,
        "error": None if success else "recuperado_sin_json_gemini",
        "processed_at": be.get("processed_at"),
        "recovered_from_metadata": True,
    }


def recover_lot(
    experiment_id: str,
    batch_id: str,
    *,
    status: str = "cancelled",
    started_at: str | None = None,
) -> dict[str, Any]:
    parsed = parse_lot_id(experiment_id)
    if not parsed:
        raise ValueError(f"experiment_id inválido: {experiment_id}")
    n_frames = parsed[0]
    catalog = {c.filename: c for c in discover_batch_clips()}
    meta_dir = settings.PIPELINE_METADATA_DIR
    by_index: dict[int, dict[str, Any]] = {}
    provider = "gemini"

    for path in meta_dir.glob("*.json"):
        try:
            meta = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        item = _build_item_from_metadata(
            meta,
            catalog,
            experiment_id=experiment_id,
            batch_id=batch_id,
            n_frames=n_frames,
            model_provider=provider,
        )
        if item:
            by_index[item["index"]] = item

    items = [by_index[i] for i in sorted(by_index)]
    summary = _compute_summary(items)
    payload = {
        "experiment_id": experiment_id,
        "lot_number": parsed[1],
        "batch_type": BATCH_TYPE_EVAL,
        "batch_id": batch_id,
        "n_frames": n_frames,
        "model_provider": provider,
        "prompt_version": PROMPT_VERSION,
        "status": status,
        "started_at": started_at,
        "finished_at": None,
        "summary": summary,
        "items": items,
        "recovered_from": "pipeline_metadata",
    }
    save_json(results_json_path(experiment_id), payload)
    export_items_csv(items, results_csv_path(experiment_id))
    upsert_registry_entry({
        "experiment_id": experiment_id,
        "batch_id": batch_id,
        "n_frames": n_frames,
        "model_provider": provider,
        "status": status,
        "total_items": len(items),
        "accuracy_pct": summary.get("accuracy_pct"),
    })
    return {"items": len(items), "summary": summary}


def main() -> None:
    parser = argparse.ArgumentParser(description="Recuperar lote desde pipeline_metadata")
    parser.add_argument("--experiment-id", default="n6_lot_06")
    parser.add_argument("--batch-id", default="n6_lot_06_20260531_221437_1e8389")
    parser.add_argument("--status", default="cancelled")
    args = parser.parse_args()
    out = recover_lot(args.experiment_id, args.batch_id, status=args.status)
    print(json.dumps(out, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
