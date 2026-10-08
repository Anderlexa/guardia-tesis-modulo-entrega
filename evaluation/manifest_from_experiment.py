"""Construye manifest de precompute reutilizando collages de un lote existente (mejor Gemini)."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from config import settings
from core.utils import ensure_dir, save_json
from evaluation.experiment_registry import (
    load_experiment_results,
    list_lot_ids_for_n,
    validate_experiment_id,
)
from evaluation.precompute_visual_manifest import PrecomputedVisualItem


# Mejor lote Gemini conocido por N (accuracy en 250 clips). Se actualiza si hay uno mejor en disco.
_BEST_GEMINI_LOT_BY_N: dict[int, str] = {
    3: "n3_lot_01",
    6: "n6_lot_04",
    9: "n9_lot_03",
}


def pick_best_gemini_lot(n_frames: int) -> str | None:
    """Elige el lote Gemini completado con mayor accuracy_pct para ese N."""
    candidates = list_lot_ids_for_n(n_frames, "gemini")
    best_eid: str | None = None
    best_acc = -1.0
    for eid in candidates:
        data = load_experiment_results(eid)
        if not data:
            continue
        summary = data.get("summary") or {}
        total = int(summary.get("total") or 0)
        acc = summary.get("accuracy_pct")
        if total < 200 or acc is None:
            continue
        if float(acc) > best_acc:
            best_acc = float(acc)
            best_eid = eid
    if best_eid:
        return best_eid
    return _BEST_GEMINI_LOT_BY_N.get(n_frames)


def _collage_path_from_item(item: dict[str, Any]) -> str | None:
    raw = item.get("collage_path")
    if isinstance(raw, str) and raw.strip():
        return str(Path(raw).resolve())
    url = item.get("collage_url") or ""
    if isinstance(url, str) and "/collages/" in url:
        name = url.rsplit("/", 1)[-1]
        candidate = (settings.COLLAGES_DIR / name).resolve()
        if candidate.is_file():
            return str(candidate)
    clip_id = item.get("clip_id")
    if clip_id:
        meta = settings.PIPELINE_METADATA_DIR / f"{clip_id}.json"
        if meta.is_file():
            try:
                data = json.loads(meta.read_text(encoding="utf-8"))
                cp = data.get("collage_path")
                if cp and Path(cp).is_file():
                    return str(Path(cp).resolve())
            except (OSError, json.JSONDecodeError):
                pass
    return None


def build_manifest_from_experiment(
    source_experiment_id: str,
    *,
    output_path: str | Path | None = None,
) -> dict[str, Any]:
    """Manifest reutilizable: mismos collages/metadata base que el lote fuente."""
    eid = validate_experiment_id(source_experiment_id.strip())
    data = load_experiment_results(eid)
    if not data:
        raise FileNotFoundError(f"Sin results.json para {eid}")

    n_frames = int(data.get("n_frames") or 0)
    items_src = data.get("items") if isinstance(data.get("items"), list) else []
    items: list[PrecomputedVisualItem] = []
    missing = 0

    for row in items_src:
        if not isinstance(row, dict):
            continue
        collage = _collage_path_from_item(row)
        clip_id = row.get("clip_id")
        if not collage or not clip_id:
            missing += 1
            continue
        meta_path = settings.PIPELINE_METADATA_DIR / f"{clip_id}.json"
        if not meta_path.is_file():
            missing += 1
            continue
        items.append(
            PrecomputedVisualItem(
                index=int(row.get("index") or len(items) + 1),
                video_filename=str(row.get("video_filename") or row.get("filename") or ""),
                filepath=str(row.get("filepath") or ""),
                folder_name=str(row.get("folder_name") or ""),
                ground_truth_category=str(row.get("ground_truth_category") or ""),
                n_frames=n_frames,
                clip_id_base=str(clip_id),
                collage_path=collage,
                pipeline_metadata_path=str(meta_path.resolve()),
            )
        )

    root = settings.BASE_DIR / "data" / "evaluation" / "precomputed"
    ensure_dir(root)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    out = (
        Path(output_path).resolve()
        if output_path
        else (root / f"manifest_from_{eid}_n{n_frames}_{stamp}.json").resolve()
    )

    payload = {
        "manifest_type": "precomputed_visual_manifest",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "source_experiment_id": eid,
        "source_model_provider": data.get("model_provider") or "gemini",
        "source_accuracy_pct": (data.get("summary") or {}).get("accuracy_pct"),
        "n_frames": n_frames,
        "total": len(items),
        "missing_collage": missing,
        "items": [asdict(i) for i in items],
    }
    save_json(out, payload)
    return {
        "success": True,
        "manifest_path": str(out),
        "source_experiment_id": eid,
        "n_frames": n_frames,
        "total": len(items),
        "missing_collage": missing,
    }


def build_manifest_for_best_gemini_n(n_frames: int) -> dict[str, Any]:
    eid = pick_best_gemini_lot(n_frames)
    if not eid:
        raise ValueError(f"No hay lote Gemini completo para N={n_frames}")
    return build_manifest_from_experiment(eid)
