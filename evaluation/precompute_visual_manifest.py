"""Precompute del pipeline visual (clip -> collage) para reutilizar en 2 lotes IA.

Objetivo
--------
Evitar duplicar el costo del pipeline visual cuando se desea evaluar el
mismo set de 250 clips con dos proveedores (Gemini vs IA local) usando el
mismo collage N=9.

Este módulo NO invoca ningún modelo IA. Solo ejecuta:
video -> frames -> optical flow -> frame selection -> collage -> metadata

Salida
------
Genera un manifest JSON con una entrada por clip, con rutas a:
- collage_path
- pipeline_metadata_path (base)
- clip_id_base (el generado por el pipeline visual)
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from config import settings
from core import get_logger
from core.utils import ensure_dir, save_json
from evaluation.batch_catalog import BatchClipItem, discover_batch_clips
from evaluation.category_match import ground_truth_eval_from_folder
from video_pipeline.pipeline_service import run_visual_representation_pipeline


_logger = get_logger(__name__)


@dataclass(frozen=True)
class PrecomputedVisualItem:
    index: int
    video_filename: str
    filepath: str
    folder_name: str
    ground_truth_category: str
    n_frames: int
    clip_id_base: str
    collage_path: str
    pipeline_metadata_path: str


def _utc_stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")


def precompute_visual_manifest(
    *,
    n_frames: int = 9,
    limit: int | None = None,
    output_path: str | Path | None = None,
) -> dict[str, Any]:
    """Precalcula collages/metadata para el catálogo batch y guarda un manifest.

    Args:
        n_frames: N del collage (3/6/9).
        limit: si se provee, corta el número de clips (smoke test).
        output_path: ruta destino del JSON. Si es None, se escribe en
            ``data/evaluation/precomputed/`` con sello temporal.
    """
    if n_frames not in settings.SUPPORTED_N:
        raise ValueError(f"n_frames debe ser uno de {settings.SUPPORTED_N}")

    catalog = discover_batch_clips()
    if limit is not None and limit > 0:
        catalog = catalog[: int(limit)]

    root = settings.BASE_DIR / "data" / "evaluation" / "precomputed"
    ensure_dir(root)

    out_path = Path(output_path) if output_path else (root / f"precompute_n{n_frames}_{_utc_stamp()}.json")
    out_path = out_path.resolve()

    items: list[PrecomputedVisualItem] = []
    started_at = datetime.now(timezone.utc).isoformat()

    for clip in catalog:
        assert isinstance(clip, BatchClipItem)
        pr = run_visual_representation_pipeline(clip.filepath, n_frames)
        items.append(
            PrecomputedVisualItem(
                index=clip.index,
                video_filename=clip.filename,
                filepath=clip.filepath,
                folder_name=clip.folder_name,
                ground_truth_category=clip.ground_truth_category,
                ground_truth_eval_category=ground_truth_eval_from_folder(clip.folder_name),
                n_frames=n_frames,
                clip_id_base=pr.clip_id,
                collage_path=pr.collage_path,
                pipeline_metadata_path=pr.metadata_path,
            )
        )
        if len(items) % 10 == 0:
            _logger.info("Precompute N=%d: %d/%d", n_frames, len(items), len(catalog))

    payload = {
        "manifest_type": "precomputed_visual_manifest",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "started_at": started_at,
        "n_frames": n_frames,
        "total": len(items),
        "batch_root": str(settings.BATCH_CLIPS_ROOT),
        "items": [asdict(i) for i in items],
    }
    save_json(out_path, payload)
    _logger.info("Manifest precompute escrito: %s", out_path)
    return {"success": True, "manifest_path": str(out_path), "total": len(items), "n_frames": n_frames}


def load_precomputed_manifest(path: str | Path) -> dict[str, Any]:
    p = Path(path).resolve()
    data = json.loads(p.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or data.get("manifest_type") != "precomputed_visual_manifest":
        raise ValueError(f"Manifest inválido: {p}")
    return data

