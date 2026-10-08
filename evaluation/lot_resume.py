"""Recorte y reanudación de lotes batch sin perder ítems ya procesados."""

from __future__ import annotations

from typing import Any

from config import settings
from core.utils import save_json
from evaluation.batch_catalog import discover_batch_clips
from evaluation.batch_metrics import compute_batch_summary
from evaluation.batch_runner import export_items_csv
from evaluation.experiment_registry import (
    load_experiment_results,
    results_csv_path,
    results_json_path,
    validate_experiment_id,
)


def catalog_index_for_filename(filename: str) -> int | None:
    """Índice 1-based del clip en el catálogo ordenado."""
    name = (filename or "").strip()
    if not name:
        return None
    for item in discover_batch_clips():
        if item.filename == name:
            return item.index
    return None


def prepare_lot_resume_from_filename(
    experiment_id: str,
    from_filename: str,
    *,
    keep_prior: bool = True,
) -> dict[str, Any]:
    """Conserva ítems con índice de catálogo menor que ``from_filename`` y borra el resto.

    Ejemplo: ``from_filename='Shooting001_x264.mp4'`` deja los 50 clips de accidentes
    de tránsito y elimina disparos/incendios/etc. ya intentados en esta corrida.
    """
    eid = validate_experiment_id(experiment_id)
    start_index = catalog_index_for_filename(from_filename)
    if start_index is None:
        return {
            "success": False,
            "error": {
                "code": "clip_not_in_catalog",
                "message": f"No se encontró {from_filename!r} en el catálogo batch.",
            },
        }

    prior = load_experiment_results(eid)
    if not prior or not isinstance(prior.get("items"), list):
        return {
            "success": False,
            "error": {
                "code": "no_prior_results",
                "message": f"{eid} no tiene results.json con ítems para recortar.",
            },
        }

    items_before = list(prior["items"])
    kept = [i for i in items_before if int(i.get("index") or 0) < start_index]
    removed = len(items_before) - len(kept)

    prior["items"] = kept
    prior["status"] = "cancelled"
    prior["finished_at"] = None
    prior["summary"] = compute_batch_summary(kept)
    prior["resume_from_filename"] = from_filename
    prior["resume_from_index"] = start_index

    rj = results_json_path(eid)
    rc = results_csv_path(eid)
    save_json(rj, prior)
    export_items_csv(kept, rc)

    try:
        from evaluation.runs_index import save_runs_index

        n_frames = int(prior.get("n_frames") or settings.DEFAULT_N)
        prov = str(prior.get("model_provider") or "gemini")
        save_runs_index(eid, kept, n_frames=n_frames, model_provider=prov)
    except Exception:  # noqa: BLE001
        pass

    return {
        "success": True,
        "experiment_id": eid,
        "from_filename": from_filename,
        "resume_from_index": start_index,
        "items_kept": len(kept),
        "items_removed": removed,
        "next_clip": from_filename,
        "results_path": str(rj),
        "message": (
            f"Conservados {len(kept)} ítems (índices < {start_index}). "
            f"Eliminados {removed}. Reinicia el lote {eid} para continuar en {from_filename}."
        ),
    }
