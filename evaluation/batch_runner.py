"""Ejecución del lote batch por experimento (Gemini o IA local vía Ollama)."""

from __future__ import annotations

import csv
import json
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from config import constants, settings
from core.validators import validate_selection_strategy
from core import get_logger
from core.utils import save_json

from .batch_catalog import BatchClipItem, discover_batch_clips
from .experiment_registry import (
    BATCH_TYPE_EVAL,
    REFERENCE_EXPERIMENTS,
    experiment_dir,
    experiment_start_policy,
    format_lot_display,
    is_readonly_experiment,
    parse_lot_id,
    results_csv_path,
    results_json_path,
    resolve_lot_for_start,
    upsert_registry_entry,
    validate_experiment_id,
)
from core.category_catalog import slug_to_spanish_label
from core.prompt_registry import build_ai_documentation_snapshot
from core.category_catalog import TAXONOMY_VERSION
from core.prompts import PROMPT_VERSION, PROMPT_VERSION_OLLAMA, PROMPT_VERSION_VLLM

from .batch_metrics import compute_batch_summary, match_flags_for_item
from .category_match import normalize_to_slug


_logger = get_logger(__name__)


def _prompt_and_model_for_batch(
    model_provider: str,
    run_config: dict[str, Any] | None,
) -> tuple[str, str]:
    if model_provider != "local":
        return PROMPT_VERSION, settings.GEMINI_MODEL_NAME
    if run_config and run_config.get("inference_backend") == "vllm":
        return (
            str(run_config.get("prompt_version") or PROMPT_VERSION_VLLM),
            str(run_config.get("model_name") or settings.VLLM_MODEL),
        )
    return PROMPT_VERSION_OLLAMA, settings.OLLAMA_MODEL


_lock = threading.Lock()
_worker: threading.Thread | None = None
_state: dict[str, Any] = {}


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _normalize_batch_provider(provider: str | None) -> str:
    p = (provider or "gemini").strip().lower()
    if p in ("gemini", "local"):
        return p
    raise ValueError(f"Proveedor de lote no válido: {provider!r}. Use 'gemini' o 'local'.")


def export_items_csv(items: list[dict[str, Any]], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
        "experiment_id",
        "batch_type",
        "n_frames",
        "model_provider",
        "video_filename",
        "index",
        "filename",
        "folder_name",
        "ground_truth_category",
        "ground_truth_eval_category",
        "predicted_category_raw",
        "predicted_category",
        "predicted_category_slug",
        "predicted_category_normalized",
        "categoria_normalizada",
        "confianza",
        "normalization_corrected",
        "normalization_reason",
        "category_match",
        "category_match_canonical",
        "category_match_strict",
        "clip_id",
        "success",
        "error",
        "processing_time_sec",
        "timestamp",
        "narrative_during",
        "evidences",
        "model_name",
        "prompt_version",
        "error_code",
        "model_raw_path",
        "model_json_path",
        "ai_model_sec",
        "ai_parse_sec",
        "ai_normalize_sec",
        "pipeline_sec",
    ]
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for row in items:
            out = dict(row)
            ev = out.get("evidences")
            if isinstance(ev, list):
                out["evidences"] = " | ".join(str(e) for e in ev)
            writer.writerow(out)


def _annotate_pipeline_metadata(clip_id: str, info: dict[str, Any]) -> None:
    if not clip_id:
        return
    meta_path = settings.PIPELINE_METADATA_DIR / f"{clip_id}.json"
    if not meta_path.is_file():
        return
    try:
        data = json.loads(meta_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        _logger.warning("No se pudo anotar experimento en %s: %s", meta_path, exc)
        return
    if isinstance(data, dict):
        data["batch_eval"] = info
        save_json(meta_path, data)


def _build_item_result(
    catalog_item: BatchClipItem,
    payload: dict[str, Any],
    *,
    experiment_id: str,
    n_frames: int,
    batch_id: str,
    model_provider: str,
) -> dict[str, Any]:
    success = bool(payload.get("success"))
    model_output = payload.get("model_output") if isinstance(payload.get("model_output"), dict) else {}
    summary = payload.get("pipeline_summary") if isinstance(payload.get("pipeline_summary"), dict) else {}
    predicted_raw = model_output.get("categoria_probable") or model_output.get("category")
    predicted_slug = model_output.get("category_slug") or normalize_to_slug(predicted_raw)[0]
    predicted_norm_label = (
        model_output.get("categoria_normalizada") or slug_to_spanish_label(predicted_slug)
    )
    ground = catalog_item.ground_truth_category
    ground_eval = catalog_item.ground_truth_eval_category
    flags = (
        match_flags_for_item(
            ground,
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
    ts = _utc_now()

    error_block = payload.get("error") if not success else None
    err_msg = None
    if isinstance(error_block, dict):
        err_msg = error_block.get("detail") or error_block.get("message")
    elif error_block:
        err_msg = str(error_block)

    clip_id = summary.get("clip_id")
    parsed = parse_lot_id(experiment_id)
    lot_number = parsed[1] if parsed else None

    timings = payload.get("processing_timings_sec")
    processing_time = payload.get("processing_time_sec")
    if not isinstance(processing_time, (int, float)) or processing_time <= 0:
        if isinstance(timings, dict) and timings:
            processing_time = sum(
                float(v) for v in timings.values() if isinstance(v, (int, float))
            )
        else:
            processing_time = 0.0

    return {
        "experiment_id": experiment_id,
        "lot_number": lot_number,
        "batch_type": BATCH_TYPE_EVAL,
        "n_frames": n_frames,
        "model_provider": model_provider,
        "video_filename": catalog_item.filename,
        "timestamp": ts,
        "batch_id": batch_id,
        "index": catalog_item.index,
        "filename": catalog_item.filename,
        "filepath": catalog_item.filepath,
        "folder_name": catalog_item.folder_name,
        "ground_truth_category": ground,
        "ground_truth_eval_category": ground_eval,
        "predicted_category_raw": predicted_raw,
        "predicted_category": predicted_raw,
        "predicted_category_slug": predicted_slug,
        "predicted_category_normalized": predicted_norm_label,
        "categoria_normalizada": predicted_norm_label,
        "confianza": model_output.get("confianza"),
        "justificacion_breve": model_output.get("justificacion_breve"),
        "normalization_corrected": bool(model_output.get("normalization_corrected")),
        "normalization_reason": model_output.get("normalization_reason"),
        "category_match": success and flags["category_match"],
        "category_match_canonical": success and flags["category_match_canonical"],
        "category_match_strict": success and flags["category_match_strict"],
        "clip_id": clip_id,
        "collage_url": payload.get("collage_url"),
        "video_url": payload.get("video_url"),
        "narrative_before": model_output.get("before"),
        "narrative_during": model_output.get("during"),
        "narrative_after": model_output.get("after"),
        "evidences": model_output.get("evidences") if isinstance(model_output.get("evidences"), list) else [],
        "trigger_frame_index": model_output.get("trigger_frame_index"),
        "processing_time_sec": float(processing_time),
        "processing_timings_sec": payload.get("processing_timings_sec"),
        "success": success,
        "error": err_msg,
        "processed_at": ts,
    }


def _compute_summary(items: list[dict[str, Any]]) -> dict[str, Any]:
    return compute_batch_summary(items)


def _experiment_payload_meta(data: dict[str, Any]) -> dict[str, Any]:
    """Campos de contexto que la HMI necesita junto al resumen (p. ej. taxonomía v2)."""
    out: dict[str, Any] = {}
    for key in (
        "taxonomy_version",
        "model_provider",
        "model_name",
        "prompt_version",
        "n_frames",
        "lot_number",
        "status",
        "batch_type",
        "batch_id",
        "finished_at",
        "selection_strategy",
        "selection_strategy_storage",
    ):
        val = data.get(key)
        if val is not None:
            out[key] = val
    return out


def _ensure_summary_for_api(data: dict[str, Any]) -> dict[str, Any] | None:
    """Garantiza per_class / per_class_eval al servir históricos (recomputa desde ítems)."""
    items = data.get("items") if isinstance(data.get("items"), list) else []
    if not items:
        summary = data.get("summary")
        return summary if isinstance(summary, dict) else None

    fresh = compute_batch_summary(items)
    stored = data.get("summary") if isinstance(data.get("summary"), dict) else {}
    if not stored:
        return fresh

    merged = dict(stored)
    merged["per_class"] = fresh.get("per_class") or merged.get("per_class")
    merged["per_class_eval"] = fresh.get("per_class_eval") or merged.get("per_class_eval")
    for key in (
        "accuracy_canonical_pct",
        "correct_canonical",
        "accuracy_strict_pct",
        "correct_strict",
        "confusion_matrix_canonical",
        "top_confusions_canonical",
        "per_n",
    ):
        if fresh.get(key) is not None:
            merged[key] = fresh[key]
    return merged


def _persist_experiment_results(
    experiment_id: str,
    batch_id: str,
    n_frames: int,
    items: list[dict[str, Any]],
    *,
    status: str,
    started_at: str | None,
    finished_at: str | None,
    model_provider: str,
    selection_strategy: str | None = None,
) -> None:
    summary = _compute_summary(items)
    out_dir = experiment_dir(experiment_id)
    out_dir.mkdir(parents=True, exist_ok=True)

    parsed = parse_lot_id(experiment_id)
    run_config: dict[str, Any] | None = None
    if model_provider == "local":
        from evaluation.batch_local_policy import build_local_run_config

        run_config = build_local_run_config(n_frames)
    pv, model_name = _prompt_and_model_for_batch(model_provider, run_config)

    strat_id = selection_strategy or constants.FRAME_SELECTION_STRATEGY_DEFAULT
    payload = {
        "experiment_id": experiment_id,
        "lot_number": parsed[1] if parsed else None,
        "batch_type": BATCH_TYPE_EVAL,
        "batch_id": batch_id,
        "n_frames": n_frames,
        "model_provider": model_provider,
        "model_name": model_name,
        "prompt_version": pv,
        "selection_strategy": strat_id,
        "selection_strategy_storage": constants.FRAME_SELECTION_STRATEGY_STORAGE.get(strat_id),
        "taxonomy_version": TAXONOMY_VERSION,
        "ai_documentation": build_ai_documentation_snapshot(
            n_frames, model_provider=model_provider
        ),
        "run_config": run_config,
        "status": status,
        "started_at": started_at,
        "finished_at": finished_at,
        "summary": summary,
        "items": items,
    }
    rj = results_json_path(experiment_id)
    rc = results_csv_path(experiment_id)
    save_json(rj, payload)
    export_items_csv(items, rc)

    from evaluation.runs_index import save_runs_index

    save_runs_index(
        experiment_id,
        items,
        n_frames=n_frames,
        model_provider=model_provider,
    )

    upsert_registry_entry({
        "experiment_id": experiment_id,
        "batch_id": batch_id,
        "n_frames": n_frames,
        "model_provider": model_provider,
        "status": status,
        "total_items": len(items),
        "accuracy_pct": summary.get("accuracy_pct"),
        "finished_at": finished_at,
    })

    if status in ("completed", "cancelled", "error"):
        comp_dir = settings.BATCH_COMPARISON_DIR
        comp_dir.mkdir(parents=True, exist_ok=True)
        save_json(
            comp_dir / "master_comparison.json",
            {"updated_at": _utc_now(), "note": "regenerar vía GET /experiments/compare"},
        )
        threading.Thread(
            target=_write_provider_comparison_snapshot,
            name=f"batch-compare-{experiment_id}",
            daemon=True,
        ).start()


def _write_provider_comparison_snapshot() -> None:
    try:
        from evaluation.provider_comparison import compare_ai_providers

        out = compare_ai_providers()
        save_json(settings.BATCH_COMPARISON_DIR / "gemini_vs_local.json", out)
    except Exception as exc:  # noqa: BLE001
        _logger.warning("No se pudo escribir gemini_vs_local.json: %s", exc)


def _run_worker(
    batch_id: str,
    experiment_id: str,
    n: int,
    catalog: list[BatchClipItem],
    provider: str,
    selection_strategy: str,
) -> None:
    from evaluation.batch_trace import enrich_item_trace, save_item_trace_file

    prompt_version = (
        PROMPT_VERSION_OLLAMA if provider == "local" else PROMPT_VERSION
    )
    items: list[dict[str, Any]] = []
    started_at = _utc_now()
    prior = None
    try:
        from evaluation.experiment_registry import load_experiment_results

        prior = load_experiment_results(experiment_id)
        if prior and isinstance(prior.get("items"), list) and prior.get("batch_id") == batch_id:
            items = list(prior["items"])
    except Exception:  # noqa: BLE001
        items = []

    def _checkpoint(status: str) -> None:
        """Persiste progreso parcial (cancelación, reload o crash no pierden ítems)."""
        finished = _utc_now() if status in ("completed", "cancelled", "error") else None
        with _lock:
            _state["status"] = status
            _state["completed"] = len(items)
            _state["summary"] = _compute_summary(items)
            if finished:
                _state["finished_at"] = finished
        _persist_experiment_results(
            experiment_id,
            batch_id,
            n,
            items,
            status=status,
            started_at=started_at,
            finished_at=finished,
            model_provider=provider,
            selection_strategy=selection_strategy,
        )
        with _lock:
            _state["results_path"] = str(results_json_path(experiment_id))
            _state["csv_path"] = str(results_csv_path(experiment_id))

    _checkpoint("running")

    try:
        start_index = len(items)
        for catalog_item in catalog:
            if catalog_item.index <= start_index:
                continue
            with _lock:
                if _state.get("cancel_requested"):
                    _state["status"] = "cancelled"
                    _checkpoint("cancelled")
                    break
                _state["current_index"] = catalog_item.index
                _state["current_filename"] = catalog_item.filename
                _state["current_category"] = catalog_item.ground_truth_category
                _state["current_folder"] = catalog_item.folder_name

            if provider == "local":
                from evaluation.batch_local_policy import (
                    inter_clip_pause,
                    process_clip_with_retries,
                )

                payload = process_clip_with_retries(
                    clip_source=catalog_item.filepath,
                    n=n,
                    provider=provider,
                    selection_strategy=selection_strategy,
                )
            elif provider == "gemini":
                from evaluation.batch_gemini_policy import (
                    inter_clip_pause as gemini_inter_clip_pause,
                    process_clip_with_retries as gemini_process_clip_with_retries,
                )

                payload = gemini_process_clip_with_retries(
                    clip_source=catalog_item.filepath,
                    n=n,
                    provider=provider,
                    selection_strategy=selection_strategy,
                )
            else:
                from backend.services import process_clip_service

                payload = process_clip_service(
                    clip_source=catalog_item.filepath,
                    n=n,
                    provider_override=provider,
                    selection_strategy=selection_strategy,
                )

            item_result = _build_item_result(
                catalog_item,
                payload,
                experiment_id=experiment_id,
                n_frames=n,
                batch_id=batch_id,
                model_provider=provider,
            )
            item_result = enrich_item_trace(
                item_result,
                payload,
                model_provider=provider,
                prompt_version=prompt_version,
            )
            items.append(item_result)
            save_item_trace_file(experiment_id, item_result)

            if provider == "local":
                from evaluation.batch_local_policy import inter_clip_pause

                inter_clip_pause(catalog_item.index)
            elif provider == "gemini":
                from evaluation.batch_gemini_policy import inter_clip_pause as gemini_inter_clip_pause

                gemini_inter_clip_pause(catalog_item.index)

            if item_result.get("clip_id"):
                _annotate_pipeline_metadata(
                    item_result["clip_id"],
                    {
                        "experiment_id": experiment_id,
                        "lot_number": parse_lot_id(experiment_id)[1] if parse_lot_id(experiment_id) else None,
                        "batch_type": BATCH_TYPE_EVAL,
                        "batch_id": batch_id,
                        "n_frames": n,
                        "model_provider": provider,
                        "video_filename": catalog_item.filename,
                        "ground_truth_category": catalog_item.ground_truth_category,
                        "folder_name": catalog_item.folder_name,
                        "category_match": item_result.get("category_match"),
                        "predicted_category_raw": item_result.get("predicted_category_raw"),
                        "predicted_category_normalized": item_result.get("predicted_category_normalized"),
                    },
                )

            with _lock:
                _state["items"] = list(items)
                _state["completed"] = len(items)
                if item_result.get("success"):
                    _state["succeeded"] += 1
                    if item_result.get("category_match"):
                        _state["correct"] += 1
                else:
                    _state["failed"] += 1
                    _state["last_error"] = item_result.get("error")

            with _lock:
                st = _state.get("status") or "running"
            if st != "cancelled":
                _checkpoint("running")

        with _lock:
            status = _state.get("status")
            if status not in ("cancelled",):
                _state["status"] = "completed"
            _checkpoint(_state["status"])

    except Exception as exc:  # noqa: BLE001
        _logger.exception("Batch %s [%s] falló.", experiment_id, batch_id)
        with _lock:
            _state["status"] = "error"
            _state["last_error"] = str(exc)
        if items:
            _checkpoint("error")
    finally:
        global _worker
        from evaluation.experiment_registry import load_experiment_results

        with _lock:
            _reconcile_runtime_state_unlocked()
            if _state.get("status") == "running":
                data = load_experiment_results(experiment_id)
                if data:
                    disk_items = data.get("items") if isinstance(data.get("items"), list) else []
                    if len(disk_items) >= settings.BATCH_EVAL_CLIP_COUNT:
                        _state["status"] = str(data.get("status") or "completed")
                        _state["summary"] = data.get("summary") or _compute_summary(disk_items)
            _worker = None


def start_batch_evaluation(
    *,
    n: int | None = None,
    experiment_id: str | None = None,
    force: bool = False,
    provider: str = "gemini",
    resume_from_filename: str | None = None,
    selection_strategy: str | None = None,
) -> dict[str, Any]:
    global _worker
    del force  # los lotes no se sobrescriben; siempre se crea o reanuda uno

    try:
        prov = _normalize_batch_provider(provider)
    except ValueError as exc:
        return {"success": False, "error": {"code": "invalid_provider", "message": str(exc)}}

    if prov == "gemini" and not settings.GEMINI_API_KEY:
        return {
            "success": False,
            "error": {
                "code": "gemini_not_configured",
                "message": "GEMINI_API_KEY no está configurada (sistema, .env o GOOGLE_API_KEY)",
            },
        }

    if prov == "local":
        from evaluation.batch_local_policy import local_batch_preflight

        pre = local_batch_preflight()
        if not pre.get("ok"):
            backend = (settings.LOCAL_INFERENCE_BACKEND or "vllm").strip().lower()
            err_code = "vllm_unreachable" if backend == "vllm" else "ollama_unreachable"
            return {
                "success": False,
                "error": {
                    "code": err_code,
                    "message": pre.get("message")
                    or (
                        "IA local no disponible. Revisa túnel y backend "
                        f"({settings.LOCAL_INFERENCE_BACKEND})."
                    ),
                },
            }

    try:
        strat = validate_selection_strategy(selection_strategy)
    except Exception as exc:  # noqa: BLE001
        return {
            "success": False,
            "error": {"code": "invalid_strategy", "message": str(exc)},
        }

    n_val = n if n is not None else settings.DEFAULT_N
    if n_val not in settings.SUPPORTED_N:
        return {
            "success": False,
            "error": {"code": "invalid_n", "message": f"N debe ser uno de {settings.SUPPORTED_N}"},
        }

    if experiment_id:
        try:
            eid = validate_experiment_id(experiment_id.strip())
        except ValueError as exc:
            return {"success": False, "error": {"code": "invalid_experiment", "message": str(exc)}}
        if is_readonly_experiment(eid):
            return {
                "success": False,
                "error": {
                    "code": "baseline_readonly",
                    "message": f"{eid} es referencia (solo lectura). Elige N para crear un lote nuevo.",
                },
            }
    else:
        eid = resolve_lot_for_start(n_val, prov)

    from evaluation.experiment_registry import load_experiment_results

    if resume_from_filename and resume_from_filename.strip():
        from evaluation.lot_resume import prepare_lot_resume_from_filename

        prep = prepare_lot_resume_from_filename(
            eid,
            resume_from_filename.strip(),
        )
        if not prep.get("success"):
            return prep

    prior = load_experiment_results(eid)
    if prior and prior.get("selection_strategy"):
        strat = str(prior["selection_strategy"])
    if prior and prior.get("model_provider") and prior.get("model_provider") != prov:
        return {
            "success": False,
            "error": {
                "code": "provider_mismatch",
                "message": (
                    f"{eid} fue iniciado con proveedor «{prior['model_provider']}»; "
                    f"no se puede reanudar con «{prov}». Crea un lote nuevo."
                ),
            },
        }

    policy = experiment_start_policy(eid)
    if not policy.get("can_start"):
        return {
            "success": False,
            "error": {
                "code": policy.get("code", "cannot_start"),
                "message": policy.get("message", "No se puede iniciar el lote."),
            },
        }

    parsed = parse_lot_id(eid)
    if not parsed or parsed[0] != n_val:
        ref_n = REFERENCE_EXPERIMENTS.get(eid, {}).get("n_frames")
        if ref_n != n_val:
            return {
                "success": False,
                "error": {
                    "code": "n_experiment_mismatch",
                    "message": f"{eid} no corresponde a N={n_val}.",
                },
            }

    catalog = discover_batch_clips()
    if not catalog:
        return {
            "success": False,
            "error": {"code": "empty_catalog", "message": f"No hay clips en {settings.BATCH_CLIPS_ROOT}"},
        }

    resume_items: list[dict[str, Any]] = []
    resume_batch_id: str | None = None
    resume_started_at: str | None = None
    if prior and isinstance(prior.get("items"), list):
        prior_status = prior.get("status")
        if prior_status in ("running", "cancelled", "error") and len(prior["items"]) < len(catalog):
            resume_items = list(prior["items"])
            resume_batch_id = str(prior.get("batch_id") or "") or None
            resume_started_at = prior.get("started_at")

    with _lock:
        _reconcile_runtime_state_unlocked()
        if _worker is not None and _worker.is_alive():
            return {
                "success": False,
                "error": {"code": "batch_already_running", "message": "Ya hay un lote en ejecución."},
            }
        if _state.get("status") == "running":
            _state.clear()
            _worker = None

        batch_id = resume_batch_id or (
            f"{eid}_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}"
        )
        completed = len(resume_items)
        succeeded = sum(1 for i in resume_items if i.get("success"))
        failed = completed - succeeded
        correct = sum(1 for i in resume_items if i.get("category_match"))
        _state.clear()
        _state.update({
            "status": "running",
            "experiment_id": eid,
            "batch_id": batch_id,
            "batch_type": BATCH_TYPE_EVAL,
            "provider": prov,
            "n_requested": n_val,
            "n_frames": n_val,
            "total": len(catalog),
            "completed": completed,
            "succeeded": succeeded,
            "failed": failed,
            "correct": correct,
            "current_index": 0,
            "current_filename": None,
            "current_category": None,
            "current_folder": None,
            "started_at": resume_started_at or _utc_now(),
            "finished_at": None,
            "cancel_requested": False,
            "last_error": None,
            "results_path": str(results_json_path(eid)) if resume_items else None,
            "csv_path": str(results_csv_path(eid)) if resume_items else None,
            "items": resume_items,
            "clips_root": str(settings.BATCH_CLIPS_ROOT.resolve()),
            "selection_strategy": strat,
        })

        _worker = threading.Thread(
            target=_run_worker,
            args=(batch_id, eid, n_val, catalog, prov, strat),
            name=f"batch-{eid}-{batch_id}",
            daemon=True,
        )
        _worker.start()

    lot_meta = parse_lot_id(eid)
    run_config = None
    if prov == "local":
        from evaluation.batch_local_policy import build_local_run_config

        run_config = build_local_run_config(n_val)

    resume_meta: dict[str, Any] = {}
    if resume_from_filename and resume_from_filename.strip():
        resume_meta["resume_from_filename"] = resume_from_filename.strip()
        resume_meta["items_kept"] = len(resume_items)

    return {
        "success": True,
        "experiment_id": eid,
        "lot_number": lot_meta[1] if lot_meta else None,
        "display_name": format_lot_display(*lot_meta) if lot_meta else eid,
        "batch_id": batch_id,
        "total": len(catalog),
        "provider": prov,
        "n_requested": n_val,
        "run_config": run_config,
        **resume_meta,
        "results_json": str(results_json_path(eid)),
        "results_csv": str(results_csv_path(eid)),
        "items_dir": str(experiment_dir(eid) / "items"),
    }


def stop_batch_evaluation() -> dict[str, Any]:
    with _lock:
        if _state.get("status") != "running":
            return {"success": False, "message": "No hay lote en ejecución."}
        _state["cancel_requested"] = True
        return {"success": True, "message": "Cancelación solicitada tras el clip actual."}


def _reconcile_runtime_state_unlocked() -> None:
    """Si el hilo murió o hubo reload, alinea memoria con results.json en disco."""
    from evaluation.experiment_registry import load_experiment_results

    if not _state:
        return
    if _state.get("status") != "running":
        return

    eid = _state.get("experiment_id")
    if not eid:
        _state.clear()
        return

    data = load_experiment_results(eid)
    if not data:
        if _worker is not None and _worker.is_alive():
            return
        _state["status"] = "error"
        _state["last_error"] = _state.get("last_error") or "Worker detenido sin results.json"
        return

    items = data.get("items") if isinstance(data.get("items"), list) else []
    disk_status = str(data.get("status") or "completed")
    if len(items) >= settings.BATCH_EVAL_CLIP_COUNT and disk_status == "running":
        disk_status = "completed"

    if _worker is not None and _worker.is_alive():
        if disk_status != "completed" or len(items) < settings.BATCH_EVAL_CLIP_COUNT:
            return

    _state["status"] = disk_status
    _state["completed"] = len(items)
    _state["succeeded"] = sum(1 for i in items if i.get("success"))
    _state["failed"] = len(items) - _state["succeeded"]
    _state["correct"] = sum(1 for i in items if i.get("category_match"))
    if data.get("summary"):
        _state["summary"] = data["summary"]
    if data.get("finished_at"):
        _state["finished_at"] = data["finished_at"]
    _state["results_path"] = str(results_json_path(eid))
    _state["csv_path"] = str(results_csv_path(eid))


def reset_batch_runtime_state() -> dict[str, Any]:
    """Libera estado en memoria (p. ej. tras lote ya persistido en disco)."""
    global _worker
    with _lock:
        prev = _state.get("status") if _state else "idle"
        _reconcile_runtime_state_unlocked()
        if _state.get("status") == "running":
            return {"success": False, "message": "Hay un lote activo en ejecución."}
        _state.clear()
        _worker = None
        return {"success": True, "previous_status": prev, "status": "idle"}


def get_batch_status() -> dict[str, Any]:
    with _lock:
        _reconcile_runtime_state_unlocked()
        if not _state:
            return {"status": "idle"}
        snap = {k: v for k, v in _state.items() if k != "items"}
        snap["items_preview"] = (_state.get("items") or [])[-5:]
        return snap


def _is_non_batch_experiment_id(experiment_id: str | None) -> bool:
    eid = (experiment_id or "").strip()
    return not eid or eid == "manual"


def get_batch_results(
    *,
    experiment_id: str | None = None,
    category: str | None = None,
    match_filter: str | None = None,
    variant: str | None = None,
) -> dict[str, Any]:
    from .experiment_registry import load_experiment_results

    if _is_non_batch_experiment_id(experiment_id):
        return {
            "experiment_id": "manual",
            "items": [],
            "summary": None,
            "source": "manual",
            "message": "Los análisis unitarios no usan resultados de lote batch.",
        }

    eid = experiment_id
    if not eid:
        with _lock:
            eid = _state.get("experiment_id")
    if not eid:
        eid = "exp_N9"

    try:
        eid = validate_experiment_id(eid)
    except ValueError:
        return {
            "experiment_id": experiment_id,
            "items": [],
            "summary": None,
            "source": "none",
            "message": f"experiment_id no válido para lote: {experiment_id}",
        }

    data = load_experiment_results(eid)
    if data is None:
        with _lock:
            if _state.get("experiment_id") == eid:
                live_items = list(_state.get("items") or [])
                return {
                    "experiment_id": eid,
                    "batch_id": _state.get("batch_id"),
                    "summary": _state.get("summary"),
                    "items": _filter_items(live_items, category, match_filter),
                    "source": "live",
                }
        return {"experiment_id": eid, "items": [], "summary": None, "source": "none"}

    from evaluation.batch_variants import apply_variant_view, list_variants

    variant_id = (variant or constants.LOT_VARIANT_BASELINE).strip()
    merged_items, variant_summary, comparison = apply_variant_view(data, variant_id)
    items = merged_items
    meta = _experiment_payload_meta(data)
    summary = variant_summary if variant_id != constants.LOT_VARIANT_BASELINE else _ensure_summary_for_api(data)
    return {
        "experiment_id": eid,
        "batch_id": data.get("batch_id"),
        "n_frames": data.get("n_frames"),
        "variant": variant_id,
        "variants_available": [constants.LOT_VARIANT_BASELINE] + [
            v.get("variant_id") for v in list_variants(eid) if v.get("variant_id")
        ],
        "variant_comparison": comparison,
        "summary": summary,
        "items": _filter_items(items, category, match_filter),
        "results_path": str(results_json_path(eid)),
        "csv_path": str(results_csv_path(eid)),
        "source": "disk",
        **meta,
    }


def _filter_items(
    items: list[dict[str, Any]],
    category: str | None,
    match_filter: str | None,
) -> list[dict[str, Any]]:
    out = items
    if category:
        from evaluation.category_match import slug_to_eval_slug

        cat_norm, _, _ = normalize_to_slug(category)
        cat_eval = slug_to_eval_slug(cat_norm)

        def _gt_matches(item: dict[str, Any]) -> bool:
            gt_legacy = normalize_to_slug(item.get("ground_truth_category"))[0]
            gt_eval = item.get("ground_truth_eval_category") or slug_to_eval_slug(gt_legacy)
            return gt_eval == cat_eval or gt_legacy == cat_norm

        out = [i for i in out if _gt_matches(i)]
    if match_filter == "ok":
        out = [i for i in out if i.get("category_match")]
    elif match_filter == "fail":
        out = [i for i in out if i.get("success") and not i.get("category_match")]
    elif match_filter == "error":
        out = [i for i in out if not i.get("success")]
    return out


def _use_db() -> bool:
    """Flag de transición: leer el resumen de lote desde PostgreSQL.

    Por defecto OFF (lee archivos, comportamiento idéntico al actual). Activar con
    la variable de entorno ``GUARDIA_USE_DB=1`` para servir el resumen desde la
    base unificada ``guardia_tic``.
    """
    import os

    return os.environ.get("GUARDIA_USE_DB", "").strip().lower() in {"1", "true", "yes", "on"}


def _summary_from_db(experiment_id: str) -> dict[str, Any] | None:
    """Resumen baseline desde PostgreSQL (``batches.summary_json``), lossless.

    El ``summary_json`` se importó verbatim desde ``results.json``, por lo que es
    idéntico al de disco. Devuelve ``None`` ante cualquier problema para que el
    flujo caiga al lector de archivos sin romper la HMI. Las descargas
    (``/artifacts/experiments/...``) y los overlays de variantes siguen en disco.
    """
    try:
        from sqlalchemy import text as _text

        from app.db.session import SessionLocal

        session = SessionLocal()
        try:
            row = session.execute(_text(
                "SELECT summary_json, status, model_provider, model_name, "
                "n_frames, lot_number, batch_type, prompt_version, "
                "selection_strategy, taxonomy_version "
                "FROM batches WHERE experiment_id = :eid"
            ), {"eid": experiment_id}).mappings().first()
        finally:
            session.close()
        if not row or not row["summary_json"]:
            return None
        from evaluation.batch_variants import list_variants

        meta = {
            key: row[key]
            for key in (
                "taxonomy_version", "model_provider", "model_name", "prompt_version",
                "n_frames", "lot_number", "status", "batch_type", "selection_strategy",
            )
            if row[key] is not None
        }
        return {
            "experiment_id": experiment_id,
            "variant": constants.LOT_VARIANT_BASELINE,
            "variants_available": [constants.LOT_VARIANT_BASELINE] + [
                v.get("variant_id") for v in list_variants(experiment_id) if v.get("variant_id")
            ],
            "variant_comparison": None,
            "summary": row["summary_json"],
            "status": row["status"],
            "results_path": str(results_json_path(experiment_id)),
            "csv_path": str(results_csv_path(experiment_id)),
            "source": "db",
            **meta,
        }
    except Exception:  # noqa: BLE001 - cualquier fallo cae a archivos
        _logger.warning(
            "Resumen desde BD no disponible para %s; uso archivos.",
            experiment_id, exc_info=True,
        )
        return None


def get_batch_summary(
    *,
    experiment_id: str | None = None,
    variant: str | None = None,
) -> dict[str, Any]:
    from .experiment_registry import load_experiment_results

    if _is_non_batch_experiment_id(experiment_id):
        status = get_batch_status()
        return {
            "experiment_id": "manual",
            "summary": None,
            "status": status.get("status", "idle"),
            "message": "Los análisis unitarios no tienen resumen de lote batch.",
        }

    eid = experiment_id or "exp_N9"
    try:
        eid = validate_experiment_id(eid)
    except ValueError:
        status = get_batch_status()
        return {
            "experiment_id": experiment_id,
            "summary": None,
            "status": status.get("status", "idle"),
            "message": f"experiment_id no válido para lote: {experiment_id}",
        }

    variant_id_req = (variant or constants.LOT_VARIANT_BASELINE).strip()
    if _use_db() and variant_id_req == constants.LOT_VARIANT_BASELINE:
        db_payload = _summary_from_db(eid)
        if db_payload is not None:
            return db_payload

    data = load_experiment_results(eid)
    status = get_batch_status()
    if data and isinstance(data.get("items"), list) and data.get("items"):
        from evaluation.batch_variants import apply_variant_view, list_variants

        variant_id = (variant or constants.LOT_VARIANT_BASELINE).strip()
        _, variant_summary, comparison = apply_variant_view(data, variant_id)
        summary = (
            variant_summary
            if variant_id != constants.LOT_VARIANT_BASELINE
            else _ensure_summary_for_api(data)
        )
        return {
            "experiment_id": eid,
            "variant": variant_id,
            "variants_available": [constants.LOT_VARIANT_BASELINE] + [
                v.get("variant_id") for v in list_variants(eid) if v.get("variant_id")
            ],
            "variant_comparison": comparison,
            "summary": summary,
            "status": data.get("status") or status.get("status"),
            "results_path": str(results_json_path(eid)),
            "csv_path": str(results_csv_path(eid)),
            **_experiment_payload_meta(data),
        }
    if data and isinstance(data.get("summary"), dict):
        return {
            "experiment_id": eid,
            "summary": data["summary"],
            "status": data.get("status") or status.get("status"),
            "results_path": str(results_json_path(eid)),
            "csv_path": str(results_csv_path(eid)),
            **_experiment_payload_meta(data),
        }
    return {
        "experiment_id": eid,
        "summary": status.get("summary"),
        "status": status.get("status", "idle"),
    }
