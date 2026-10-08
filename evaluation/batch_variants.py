"""Variantes de lote (reanálisis sin sobrescribir ``results.json`` baseline)."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from config import constants, settings
from core.utils import save_json
from evaluation.batch_metrics import compute_batch_summary
from evaluation.experiment_registry import (
    experiment_dir,
    is_readonly_experiment,
    load_experiment_results,
    lot_provider_from_id,
)


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def variant_root(experiment_id: str, variant_id: str) -> Path:
    return experiment_dir(experiment_id) / "variants" / variant_id


def overlay_path(experiment_id: str, variant_id: str) -> Path:
    return variant_root(experiment_id, variant_id) / "overlay.json"


def manifest_path(experiment_id: str, variant_id: str) -> Path:
    return variant_root(experiment_id, variant_id) / "manifest.json"


def _is_gemini3_lot(data: dict[str, Any]) -> bool:
    model = str(data.get("model_name") or "").lower()
    return any(m in model for m in constants.GEMINI3_MODEL_NAME_MARKERS)


def lot_eligible_for_reanalyze(experiment_id: str, data: dict[str, Any] | None = None) -> tuple[bool, str]:
    """Lotes Gemini 3.x completados (no referencias readonly)."""
    if is_readonly_experiment(experiment_id):
        return False, "Las referencias históricas no admiten reanálisis."
    if lot_provider_from_id(experiment_id) != "gemini":
        return False, "Solo lotes Gemini (n*_lot_*)."
    payload = data if data is not None else load_experiment_results(experiment_id)
    if not payload:
        return False, "Lote sin resultados en disco."
    if payload.get("status") != "completed":
        return False, "El lote debe estar completado (300 clips)."
    items = payload.get("items") if isinstance(payload.get("items"), list) else []
    if len(items) < settings.BATCH_EVAL_CLIP_COUNT:
        return False, f"El lote tiene {len(items)} ítems; se esperan {settings.BATCH_EVAL_CLIP_COUNT}."
    if not _is_gemini3_lot(payload):
        return False, "Solo lotes corridos con Gemini 3.x (p. ej. gemini-3.1-pro-preview)."
    return True, ""


def items_needing_reanalyze(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Fallos de clasificación y errores de pipeline."""
    out: list[dict[str, Any]] = []
    for item in items:
        if not item.get("success"):
            out.append(item)
            continue
        if not item.get("category_match_canonical", item.get("category_match")):
            out.append(item)
    return out


def load_overlay(experiment_id: str, variant_id: str) -> dict[str, dict[str, Any]]:
    path = overlay_path(experiment_id, variant_id)
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    if not isinstance(data, dict):
        return {}
    return {str(k): v for k, v in data.items() if isinstance(v, dict)}


def load_variant_manifest(experiment_id: str, variant_id: str) -> dict[str, Any] | None:
    path = manifest_path(experiment_id, variant_id)
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def list_variants(experiment_id: str) -> list[dict[str, Any]]:
    root = experiment_dir(experiment_id) / "variants"
    if not root.is_dir():
        return []
    out: list[dict[str, Any]] = []
    for child in sorted(root.iterdir()):
        if not child.is_dir():
            continue
        manifest = load_variant_manifest(experiment_id, child.name)
        if manifest:
            out.append(manifest)
    return out


def merge_items_with_variant(
    baseline_items: list[dict[str, Any]],
    overlay: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    merged: list[dict[str, Any]] = []
    for item in baseline_items:
        fn = str(item.get("video_filename") or item.get("filename") or "")
        if fn and fn in overlay:
            new_item = dict(item)
            new_item.update(overlay[fn])
            new_item["reanalyzed"] = True
            new_item["baseline_clip_id"] = item.get("clip_id")
            new_item["variant_id"] = overlay[fn].get("variant_id")
            merged.append(new_item)
        else:
            row = dict(item)
            row["reanalyzed"] = False
            merged.append(row)
    return merged


def compare_variant_to_baseline(
    baseline_items: list[dict[str, Any]],
    merged_items: list[dict[str, Any]],
) -> dict[str, Any]:
    by_fn = {
        str(i.get("video_filename") or i.get("filename") or ""): i
        for i in baseline_items
    }
    recovered = 0
    regressed = 0
    unchanged_fail = 0
    unchanged_ok = 0
    for merged in merged_items:
        if not merged.get("reanalyzed"):
            continue
        fn = str(merged.get("video_filename") or merged.get("filename") or "")
        base = by_fn.get(fn)
        if not base:
            continue
        base_ok = bool(base.get("success")) and bool(
            base.get("category_match_canonical", base.get("category_match"))
        )
        new_ok = bool(merged.get("success")) and bool(
            merged.get("category_match_canonical", merged.get("category_match"))
        )
        if not base_ok and new_ok:
            recovered += 1
        elif base_ok and not new_ok:
            regressed += 1
        elif not base_ok and not new_ok:
            unchanged_fail += 1
        else:
            unchanged_ok += 1
    return {
        "recovered": recovered,
        "regressed": regressed,
        "unchanged_fail": unchanged_fail,
        "unchanged_ok": unchanged_ok,
        "reanalyzed_count": sum(1 for i in merged_items if i.get("reanalyzed")),
    }


def apply_variant_view(
    data: dict[str, Any],
    variant_id: str | None,
) -> tuple[list[dict[str, Any]], dict[str, Any] | None, dict[str, Any] | None]:
    """Fusiona baseline + overlay y devuelve ítems, resumen y comparación."""
    baseline_items = data.get("items") if isinstance(data.get("items"), list) else []
    if not variant_id or variant_id == constants.LOT_VARIANT_BASELINE:
        summary = data.get("summary") if isinstance(data.get("summary"), dict) else None
        if summary is None and baseline_items:
            summary = compute_batch_summary(baseline_items)
        return baseline_items, summary, None

    eid = str(data.get("experiment_id") or "")
    overlay = load_overlay(eid, variant_id)
    if not overlay:
        summary = data.get("summary") if isinstance(data.get("summary"), dict) else None
        return baseline_items, summary, None

    merged = merge_items_with_variant(baseline_items, overlay)
    summary = compute_batch_summary(merged)
    comparison = compare_variant_to_baseline(baseline_items, merged)
    manifest = load_variant_manifest(eid, variant_id)
    if manifest:
        comparison = {**comparison, "manifest": manifest}
    return merged, summary, comparison


def persist_overlay_item(
    experiment_id: str,
    variant_id: str,
    video_filename: str,
    item: dict[str, Any],
) -> None:
    root = variant_root(experiment_id, variant_id)
    root.mkdir(parents=True, exist_ok=True)
    overlay = load_overlay(experiment_id, variant_id)
    row = dict(item)
    row["variant_id"] = variant_id
    row["reanalyzed_at"] = _utc_now()
    overlay[video_filename] = row
    save_json(overlay_path(experiment_id, variant_id), overlay)

    trace_dir = root / "items"
    trace_dir.mkdir(parents=True, exist_ok=True)
    idx = item.get("index")
    clip = str(item.get("clip_id") or video_filename)
    safe = "".join(c if c.isalnum() or c in "._-" else "_" for c in clip)[:72]
    save_json(trace_dir / f"{int(idx or 0):04d}_{safe}.json", row)


def finalize_variant_manifest(
    experiment_id: str,
    variant_id: str,
    *,
    selection_strategy: str,
    baseline_summary: dict[str, Any],
    merged_summary: dict[str, Any],
    comparison: dict[str, Any],
    model_name: str,
    prompt_version: str | None,
) -> dict[str, Any]:
    manifest = {
        "variant_id": variant_id,
        "experiment_id": experiment_id,
        "selection_strategy": selection_strategy,
        "selection_strategy_storage": constants.FRAME_SELECTION_STRATEGY_STORAGE.get(
            selection_strategy, selection_strategy
        ),
        "model_provider": "gemini",
        "model_name": model_name,
        "prompt_version": prompt_version,
        "created_at": _utc_now(),
        "finished_at": _utc_now(),
        "status": "completed",
        "baseline_accuracy_pct": baseline_summary.get("accuracy_pct"),
        "variant_accuracy_pct": merged_summary.get("accuracy_pct"),
        "comparison": comparison,
        "overlay_count": comparison.get("reanalyzed_count", 0),
    }
    save_json(manifest_path(experiment_id, variant_id), manifest)
    return manifest


def variant_clip_map(experiment_id: str, variant_id: str) -> dict[str, str]:
    """``video_filename`` → ``clip_id`` de la variante (para toggle en caso individual)."""
    overlay = load_overlay(experiment_id, variant_id)
    return {
        fn: str(row.get("clip_id") or "")
        for fn, row in overlay.items()
        if row.get("clip_id")
    }
