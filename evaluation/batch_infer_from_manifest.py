"""Ejecuta 2 lotes (Gemini/Local) reusando collages precomputados.

Diseño
------
- Reutiliza el collage y la selección óptica (manifest precompute).
- Para cada lote, crea un ``clip_id`` derivado único por experimento para
  que la HMI pueda reabrir cada caso sin sobrescribir la salida del otro
  proveedor.
- Duplica ``pipeline_metadata/<clip_id>.json`` apuntando al mismo
  ``collage_path`` precomputado.
- Invoca solo el servicio de IA (collage -> modelo -> JSON normalizado).
- Persiste el experimento como un lote estándar (results.json + registry).
"""

from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from config import settings
from core import PipelineResultSchema, get_logger
from core.utils import ensure_dir, save_json
from evaluation.batch_metrics import compute_batch_summary, match_flags_for_item
from evaluation.category_match import TAXONOMY_VERSION, normalize_to_slug
from evaluation.experiment_registry import (
    BATCH_TYPE_EVAL,
    allocate_next_lot,
    experiment_dir,
    parse_lot_id,
    results_csv_path,
    results_json_path,
    upsert_registry_entry,
)
from evaluation.experiment_runs import list_runs_from_experiment
from evaluation.precompute_visual_manifest import load_precomputed_manifest


_logger = get_logger(__name__)


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _safe_clip_id(s: str) -> str:
    # Reusar la misma política que backend: solo alnum + _-
    cleaned = "".join(c if (c.isalnum() or c in "_-") else "_" for c in (s or "clip"))
    return cleaned[:120] if len(cleaned) > 120 else cleaned


def _derive_clip_id(base_clip_id: str, experiment_id: str) -> str:
    # Garantiza unicidad por lote (evita colisiones entre proveedores o re-ejecuciones).
    suffix = _safe_clip_id(experiment_id)
    out = _safe_clip_id(f"{base_clip_id}_{suffix}")
    return out


def _load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _duplicate_metadata_for_clip(
    *,
    base_metadata_path: str,
    derived_clip_id: str,
    experiment_id: str,
    model_provider: str,
    source_clip_id: str,
) -> Path:
    src = Path(base_metadata_path).resolve()
    if not src.is_file():
        raise FileNotFoundError(f"No existe pipeline_metadata base: {src}")
    dst = (settings.PIPELINE_METADATA_DIR / f"{derived_clip_id}.json").resolve()
    data = _load_json(src)
    if not isinstance(data, dict):
        raise ValueError(f"Metadata inválida (no dict): {src}")

    data["clip_id"] = derived_clip_id
    data["metadata_path"] = str(dst)
    data["model_provider"] = model_provider
    data["batch_eval"] = {
        "experiment_id": experiment_id,
        "lot_number": (parse_lot_id(experiment_id) or (None, None))[1],
        "batch_type": BATCH_TYPE_EVAL,
        "n_frames": data.get("n_requested"),
        "model_provider": model_provider,
        "source_clip_id": source_clip_id,
        "created_at": _utc_now(),
    }
    # Operador: estado pendiente por defecto, para que el panel lo muestre igual que runs normales.
    if "operator_validation" not in data:
        data["operator_validation"] = {"status": "pending", "updated_at": None, "action": None, "note": None}

    ensure_dir(settings.PIPELINE_METADATA_DIR)
    save_json(dst, data)
    return dst


def _pipeline_result_from_metadata_path(path: Path) -> PipelineResultSchema:
    data = _load_json(path)
    # Extrae solo los campos permitidos por PipelineResultSchema (extra=forbid).
    pr = PipelineResultSchema(
        clip_id=data["clip_id"],
        n_requested=int(data["n_requested"]),
        selected_indices=list(data["selected_indices"]),
        selected_timestamps_sec=list(data["selected_timestamps_sec"]),
        motion_scores=list(data["motion_scores"]),
        fallback_used=bool(data.get("fallback_used", False)),
        collage_path=str(data["collage_path"]),
        metadata_path=str(data["metadata_path"]),
    )
    return pr


def _compute_summary(items: list[dict[str, Any]]) -> dict[str, Any]:
    return compute_batch_summary(items)


def _persist_experiment_results(
    *,
    experiment_id: str,
    model_provider: str,
    n_frames: int,
    items: list[dict[str, Any]],
    status: str,
    started_at: str,
    finished_at: str | None,
    run_config: dict[str, Any] | None = None,
    prompt_version: str | None = None,
) -> Path:
    ensure_dir(experiment_dir(experiment_id))
    payload = {
        "experiment_id": experiment_id,
        "batch_type": BATCH_TYPE_EVAL,
        "role": "lot",
        "status": status,
        "model_provider": model_provider,
        "n_frames": n_frames,
        "started_at": started_at,
        "finished_at": finished_at,
        "prompt_version": prompt_version,
        "taxonomy_version": TAXONOMY_VERSION,
        "run_config": run_config or {},
        "summary": _compute_summary(items) if items else None,
        "items": items,
    }
    path = results_json_path(experiment_id)
    save_json(path, payload)
    # CSV: opcional; el backend lo usa para export rápido, pero el HMI no lo requiere.
    try:
        from evaluation.batch_runner import export_items_csv

        export_items_csv(items, results_csv_path(experiment_id))
    except Exception as exc:  # noqa: BLE001
        _logger.warning("No se pudo exportar CSV (%s): %s", experiment_id, exc)
    try:
        from evaluation.runs_index import save_runs_index

        save_runs_index(
            experiment_id,
            items,
            n_frames=n_frames,
            model_provider=model_provider,
        )
    except Exception as exc:  # noqa: BLE001
        _logger.warning("No se pudo escribir runs_index (%s): %s", experiment_id, exc)
    return path


def run_inference_lot_from_manifest(
    *,
    manifest_path: str | Path,
    provider: str,
    limit: int | None = None,
    inter_clip_delay_sec: float | None = None,
) -> dict[str, Any]:
    """Crea y ejecuta un lote desde manifest precomputado.

    Args:
        manifest_path: JSON generado por ``precompute_visual_manifest``.
        provider: "gemini" o "local".
        limit: smoke test de primeros N clips.
        inter_clip_delay_sec: pausa opcional entre clips (protección API).
    """
    prov = (provider or "gemini").strip().lower()
    if prov not in ("gemini", "local"):
        raise ValueError("provider debe ser 'gemini' o 'local'")

    manifest = load_precomputed_manifest(manifest_path)
    n_frames = int(manifest.get("n_frames") or 9)
    items_src = manifest.get("items") if isinstance(manifest.get("items"), list) else []
    if limit is not None and limit > 0:
        items_src = items_src[: int(limit)]

    # Reserva id de lote visible en HMI.
    experiment_id = allocate_next_lot(n_frames, prov)
    lot_number = (parse_lot_id(experiment_id) or (None, None))[1]
    started_at = _utc_now()

    from core.runtime_context import InferenceRuntimeContext

    infer_runtime = InferenceRuntimeContext.for_provider(prov)

    # Snapshot de prompt/config (para tesis).
    try:
        from core.prompt_registry import build_ai_documentation_snapshot
        from core.prompts import prompt_version_for_provider
        from evaluation.batch_local_policy import build_local_run_config

        prompt_version = prompt_version_for_provider(prov)
        run_config = build_local_run_config(n_frames) if prov == "local" else {
            "provider": "gemini",
            "model_name": settings.GEMINI_MODEL_NAME,
            "n_frames": n_frames,
        }
        ensure_dir(experiment_dir(experiment_id))
        save_json(experiment_dir(experiment_id) / "ai_documentation.json", build_ai_documentation_snapshot())
    except Exception:  # noqa: BLE001
        prompt_version = None
        run_config = {}

    out_items: list[dict[str, Any]] = []

    from ai_clients.anomaly_analysis_service import analyze_visual_representation, map_domain_error

    for src in items_src:
        base_clip_id = str(src.get("clip_id_base") or "")
        if not base_clip_id:
            continue
        derived_clip_id = _derive_clip_id(base_clip_id, experiment_id)

        derived_meta_path = _duplicate_metadata_for_clip(
            base_metadata_path=str(src.get("pipeline_metadata_path")),
            derived_clip_id=derived_clip_id,
            experiment_id=experiment_id,
            model_provider=prov,
            source_clip_id=base_clip_id,
        )
        pr = _pipeline_result_from_metadata_path(derived_meta_path)

        t0 = time.perf_counter()
        success = True
        err: dict[str, Any] | None = None
        model_output: dict[str, Any] | None = None
        timings: dict[str, float] | None = None
        try:
            model_output, timings = analyze_visual_representation(
                pr,
                persist=True,
                return_timings=True,
                runtime=infer_runtime,
            )
        except Exception as exc:  # noqa: BLE001
            success = False
            err = map_domain_error(exc)
        elapsed = time.perf_counter() - t0

        predicted_raw = (model_output or {}).get("categoria_probable") or (model_output or {}).get("category")
        predicted_slug = (model_output or {}).get("category_slug") or normalize_to_slug(predicted_raw)[0]
        predicted_norm = (model_output or {}).get("categoria_normalizada")

        ground_eval = src.get("ground_truth_eval_category")
        flags = (
            match_flags_for_item(
                src.get("ground_truth_category"),
                model_output,
                ground_truth_eval_slug=ground_eval,
            )
            if success
            else {
                "category_match": False,
                "category_match_canonical": False,
                "category_match_strict": False,
            }
        )

        mo = model_output or {}
        out_items.append(
            {
                "experiment_id": experiment_id,
                "lot_number": lot_number,
                "batch_type": BATCH_TYPE_EVAL,
                "n_frames": n_frames,
                "model_provider": prov,
                "video_filename": src.get("video_filename"),
                "index": src.get("index"),
                "filename": src.get("video_filename"),
                "filepath": src.get("filepath"),
                "folder_name": src.get("folder_name"),
                "ground_truth_category": src.get("ground_truth_category"),
                "ground_truth_eval_category": ground_eval or src.get("ground_truth_eval_category"),
                "predicted_category_raw": predicted_raw,
                "predicted_category_slug": predicted_slug,
                "predicted_category_normalized": predicted_norm,
                "categoria_normalizada": predicted_norm,
                "confianza": mo.get("confianza"),
                "justificacion_breve": mo.get("justificacion_breve"),
                "normalization_corrected": bool(mo.get("normalization_corrected")),
                "normalization_reason": mo.get("normalization_reason"),
                "category_match": success and flags["category_match"],
                "category_match_canonical": success and flags["category_match_canonical"],
                "category_match_strict": success and flags["category_match_strict"],
                "clip_id": derived_clip_id,
                "collage_path": pr.collage_path,
                "pipeline_metadata_path": str(derived_meta_path),
                "success": success,
                "error": err.get("detail") if isinstance(err, dict) else None,
                "error_code": err.get("code") if isinstance(err, dict) else None,
                "processing_time_sec": float(elapsed),
                "processing_timings_sec": timings,
                "timestamp": _utc_now(),
                "processed_at": _utc_now(),
                "categoria_probable": mo.get("categoria_probable"),
                "narrative_before": mo.get("before"),
                "narrative_during": mo.get("during"),
                "narrative_after": mo.get("after"),
                "evidences": mo.get("evidences") if isinstance(mo.get("evidences"), list) else [],
                "trigger_frame_index": mo.get("trigger_frame_index"),
            }
        )

        if prov == "local":
            from evaluation.batch_local_policy import inter_clip_pause

            if inter_clip_delay_sec and inter_clip_delay_sec > 0:
                time.sleep(float(inter_clip_delay_sec))
            inter_clip_pause(len(out_items))
        elif inter_clip_delay_sec and inter_clip_delay_sec > 0:
            time.sleep(float(inter_clip_delay_sec))

        _persist_experiment_results(
            experiment_id=experiment_id,
            model_provider=prov,
            n_frames=n_frames,
            items=out_items,
            status="running",
            started_at=started_at,
            finished_at=None,
            run_config=run_config,
            prompt_version=prompt_version,
        )

    finished_at = _utc_now()
    results_path = _persist_experiment_results(
        experiment_id=experiment_id,
        model_provider=prov,
        n_frames=n_frames,
        items=out_items,
        status="completed",
        started_at=started_at,
        finished_at=finished_at,
        run_config=run_config,
        prompt_version=prompt_version,
    )
    upsert_registry_entry({
        "experiment_id": experiment_id,
        "n_frames": n_frames,
        "lot_number": lot_number,
        "model_provider": prov,
        "role": "lot",
        "status": "completed",
        "registered_at": started_at,
        "finished_at": finished_at,
        "accuracy_pct": (json.loads(Path(results_path).read_text(encoding="utf-8")).get("summary") or {}).get("accuracy_pct"),
    })
    return {"success": True, "experiment_id": experiment_id, "results_path": str(results_path), "count": len(out_items)}


def smoke_list_runs_for_hmi(experiment_id: str) -> dict[str, Any]:
    """Devuelve el mismo formato que /runs usa para la HMI (sanity local)."""
    runs = list_runs_from_experiment(experiment_id, limit=10)
    return {"experiment_id": experiment_id, "runs": runs}

