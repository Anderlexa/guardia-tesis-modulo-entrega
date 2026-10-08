"""Reanálisis de fallos de un lote Gemini 3.x con estrategia de frames alternativa."""

from __future__ import annotations

import threading
from datetime import datetime, timezone
from typing import Any

from config import constants, settings
from core import get_logger
from core.validators import validate_selection_strategy
from evaluation.batch_metrics import compute_batch_summary
from evaluation.batch_runner import _build_item_result, _prompt_and_model_for_batch
from evaluation.batch_trace import enrich_item_trace, save_item_trace_file
from evaluation.batch_variants import (
    apply_variant_view,
    finalize_variant_manifest,
    items_needing_reanalyze,
    lot_eligible_for_reanalyze,
    persist_overlay_item,
)
from evaluation.experiment_registry import (
    load_experiment_results as _load_results,
    validate_experiment_id,
)
from evaluation.batch_catalog import BatchClipItem


_logger = get_logger(__name__)

_lock = threading.Lock()
_worker: threading.Thread | None = None
_state: dict[str, Any] = {}


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _batch_busy() -> bool:
    from evaluation.batch_runner import get_batch_status

    st = get_batch_status()
    return st.get("status") == "running"


def get_reanalyze_status() -> dict[str, Any]:
    with _lock:
        if not _state:
            return {"status": "idle", "job_type": "reanalyze"}
        return {**_state, "job_type": "reanalyze"}


def _catalog_item_from_baseline(item: dict[str, Any], index: int) -> BatchClipItem:
    return BatchClipItem(
        index=index,
        filename=str(item.get("filename") or item.get("video_filename") or ""),
        filepath=str(item.get("filepath") or ""),
        folder_name=str(item.get("folder_name") or ""),
        ground_truth_category=str(item.get("ground_truth_category") or ""),
        ground_truth_eval_category=item.get("ground_truth_eval_category"),
    )


def _run_reanalyze_worker(
    experiment_id: str,
    variant_id: str,
    selection_strategy: str,
    targets: list[dict[str, Any]],
    baseline_data: dict[str, Any],
) -> None:
    n_frames = int(baseline_data.get("n_frames") or settings.DEFAULT_N)
    batch_id = str(baseline_data.get("batch_id") or experiment_id)
    prompt_version, model_name = _prompt_and_model_for_batch("gemini", None)
    completed = 0
    total = len(targets)

    try:
        for item in targets:
            with _lock:
                if _state.get("cancel_requested"):
                    _state["status"] = "cancelled"
                    break
                _state["current_filename"] = item.get("video_filename")
                _state["completed"] = completed

            filepath = item.get("filepath")
            if not filepath:
                completed += 1
                continue

            from evaluation.batch_gemini_policy import (
                inter_clip_pause,
                process_clip_with_retries,
            )

            payload = process_clip_with_retries(
                clip_source=str(filepath),
                n=n_frames,
                provider="gemini",
                selection_strategy=selection_strategy,
            )

            catalog_item = _catalog_item_from_baseline(item, int(item.get("index") or 0))
            new_item = _build_item_result(
                catalog_item,
                payload,
                experiment_id=experiment_id,
                n_frames=n_frames,
                batch_id=batch_id,
                model_provider="gemini",
            )
            new_item = enrich_item_trace(
                new_item,
                payload,
                model_provider="gemini",
                prompt_version=prompt_version,
            )
            new_item["selection_strategy"] = selection_strategy
            new_item["selection_strategy_storage"] = (
                constants.FRAME_SELECTION_STRATEGY_STORAGE.get(selection_strategy)
            )
            new_item["variant_id"] = variant_id
            new_item["reanalysis_of_clip_id"] = item.get("clip_id")

            fn = str(item.get("video_filename") or item.get("filename") or "")
            persist_overlay_item(experiment_id, variant_id, fn, new_item)
            save_item_trace_file(experiment_id, new_item)

            completed += 1
            with _lock:
                _state["completed"] = completed
                _state["succeeded"] = _state.get("succeeded", 0) + (
                    1 if new_item.get("success") else 0
                )
                if new_item.get("category_match_canonical", new_item.get("category_match")):
                    _state["correct"] = _state.get("correct", 0) + 1

            inter_clip_pause(int(item.get("index") or completed))

        baseline_items = baseline_data.get("items") if isinstance(baseline_data.get("items"), list) else []
        merged, merged_summary, comparison = apply_variant_view(
            {**baseline_data, "experiment_id": experiment_id},
            variant_id,
        )
        baseline_summary = compute_batch_summary(baseline_items)
        finalize_variant_manifest(
            experiment_id,
            variant_id,
            selection_strategy=selection_strategy,
            baseline_summary=baseline_summary,
            merged_summary=merged_summary or {},
            comparison=comparison or {},
            model_name=model_name,
            prompt_version=prompt_version,
        )

        with _lock:
            if _state.get("status") != "cancelled":
                _state["status"] = "completed"
            _state["finished_at"] = _utc_now()
            _state["comparison"] = comparison
            _state["variant_summary"] = merged_summary

    except Exception as exc:  # noqa: BLE001
        _logger.exception("Reanálisis %s [%s] falló.", experiment_id, variant_id)
        with _lock:
            _state["status"] = "error"
            _state["last_error"] = str(exc)
    finally:
        global _worker
        with _lock:
            _worker = None


def start_reanalyze_failed(
    *,
    experiment_id: str,
    selection_strategy: str | None = None,
) -> dict[str, Any]:
    global _worker

    if not settings.GEMINI_API_KEY:
        return {
            "success": False,
            "error": {
                "code": "gemini_not_configured",
                "message": "GEMINI_API_KEY no está configurada.",
            },
        }

    if _batch_busy():
        return {
            "success": False,
            "error": {
                "code": "batch_already_running",
                "message": "Hay un lote en ejecución; espera a que termine.",
            },
        }

    try:
        eid = validate_experiment_id(experiment_id.strip())
        strategy = validate_selection_strategy(
            selection_strategy or constants.FRAME_SELECTION_STRATEGY_AUFM_EQUAL_WINDOWS
        )
    except ValueError as exc:
        return {"success": False, "error": {"code": "invalid_experiment", "message": str(exc)}}
    except Exception as exc:  # noqa: BLE001 — FrameSelectionError
        return {"success": False, "error": {"code": "invalid_strategy", "message": str(exc)}}

    data = _load_results(eid)
    ok, reason = lot_eligible_for_reanalyze(eid, data)
    if not ok:
        return {"success": False, "error": {"code": "not_eligible", "message": reason}}

    items = data.get("items") if isinstance(data.get("items"), list) else []
    targets = items_needing_reanalyze(items)
    if not targets:
        return {
            "success": False,
            "error": {
                "code": "nothing_to_reanalyze",
                "message": "No hay fallos de clasificación ni errores de pipeline.",
            },
        }

    variant_id = strategy
    with _lock:
        if _worker is not None and _worker.is_alive():
            return {
                "success": False,
                "error": {
                    "code": "reanalyze_already_running",
                    "message": "Ya hay un reanálisis en curso.",
                },
            }
        _state.clear()
        _state.update({
            "status": "running",
            "experiment_id": eid,
            "variant_id": variant_id,
            "selection_strategy": strategy,
            "total": len(targets),
            "completed": 0,
            "succeeded": 0,
            "correct": 0,
            "started_at": _utc_now(),
            "finished_at": None,
            "cancel_requested": False,
            "last_error": None,
            "current_filename": None,
        })
        _worker = threading.Thread(
            target=_run_reanalyze_worker,
            args=(eid, variant_id, strategy, targets, data),
            name=f"reanalyze-{eid}",
            daemon=True,
        )
        _worker.start()

    return {
        "success": True,
        "experiment_id": eid,
        "variant_id": variant_id,
        "selection_strategy": strategy,
        "targets_count": len(targets),
        "status": "running",
    }


def stop_reanalyze() -> dict[str, Any]:
    with _lock:
        if _state.get("status") == "running":
            _state["cancel_requested"] = True
        return {"success": True, "status": _state.get("status", "idle")}


def get_reanalyze_eligibility(experiment_id: str) -> dict[str, Any]:
    try:
        eid = validate_experiment_id(experiment_id.strip())
    except ValueError as exc:
        return {"eligible": False, "message": str(exc)}
    data = _load_results(eid)
    ok, reason = lot_eligible_for_reanalyze(eid, data)
    items = data.get("items") if isinstance(data.get("items"), list) else []
    targets = items_needing_reanalyze(items) if ok else []
    variants = []
    if ok:
        from evaluation.batch_variants import list_variants

        variants = list_variants(eid)
    return {
        "eligible": ok,
        "message": reason,
        "experiment_id": eid,
        "targets_count": len(targets),
        "variants": variants,
        "model_name": data.get("model_name") if data else None,
    }
