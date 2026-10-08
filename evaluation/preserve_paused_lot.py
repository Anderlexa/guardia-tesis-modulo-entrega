"""Marca un lote batch incompleto (Gemini o IA local) como pausado y protegido."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from core.utils import save_json
from evaluation.batch_catalog import discover_batch_clips
from evaluation.batch_runner import _compute_summary
from evaluation.experiment_registry import (
    experiment_dir,
    load_experiment_results,
    results_json_path,
    upsert_registry_entry,
)
from evaluation.lot_preservation import MANIFEST_NAME


def _next_catalog_clip_after_index(last_index: int) -> dict[str, Any] | None:
    for item in discover_batch_clips():
        if item.index == last_index + 1:
            return {
                "index": item.index,
                "filename": item.filename,
                "folder_name": item.folder_name,
            }
    return None


def _quota_errors(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    hits: list[dict[str, Any]] = []
    for it in items:
        err = it.get("error")
        if not err:
            continue
        if isinstance(err, dict):
            blob = str(err).lower()
            if (
                err.get("code") == "gemini_quota_exceeded"
                or "429" in blob
                or "quota" in blob
                or "rate limit" in blob
            ):
                hits.append(
                    {
                        "index": it.get("index"),
                        "filename": it.get("filename"),
                        "error": err,
                    }
                )
        elif isinstance(err, str) and ("429" in err.lower() or "quota" in err.lower()):
            hits.append(
                {
                    "index": it.get("index"),
                    "filename": it.get("filename"),
                    "error": err,
                }
            )
    return hits


def _provider_label(provider: str) -> str:
    return "IA local" if provider == "local" else "Gemini"


def _resolve_resume_point(
    items: list[dict[str, Any]],
) -> tuple[str, int, str, int | None]:
    """Devuelve (resume_filename, resume_index, last_ok_filename, last_ok_index)."""
    last = items[-1]
    last_index = int(last.get("index") or len(items))
    last_filename = str(last.get("filename") or "")

    if last.get("success"):
        next_clip = _next_catalog_clip_after_index(last_index)
        if not next_clip:
            raise ValueError(f"No hay clip siguiente tras índice {last_index}")
        last_ok_filename = last_filename
        last_ok_index = last_index
        return (
            str(next_clip["filename"]),
            int(next_clip["index"]),
            last_ok_filename,
            last_ok_index,
        )

    # Último clip falló (p. ej. túnel caído): reintentar ese mismo
    last_ok = next((i for i in reversed(items) if i.get("success")), None)
    return (
        last_filename,
        last_index,
        str(last_ok.get("filename") or "") if last_ok else "",
        int(last_ok.get("index") or 0) if last_ok else None,
    )


def preserve_paused_lot(
    experiment_id: str,
    *,
    pause_reason: str | None = None,
    note: str | None = None,
) -> dict[str, Any]:
    """Congela un lote en disco: status paused, manifiesto protegido y punto de reanudación."""
    data = load_experiment_results(experiment_id)
    if not data:
        return {"success": False, "error": f"{experiment_id}: sin results.json"}

    items = data.get("items") if isinstance(data.get("items"), list) else []
    if not items:
        return {"success": False, "error": f"{experiment_id}: sin ítems guardados"}

    provider = str(data.get("model_provider") or "gemini")
    try:
        resume_filename, resume_index, last_ok_filename, last_ok_index = _resolve_resume_point(
            items
        )
    except ValueError as exc:
        return {"success": False, "error": str(exc)}

    summary = _compute_summary(items)
    last = items[-1]
    quota_hits = _quota_errors(items)
    now = datetime.now(timezone.utc).isoformat()

    if pause_reason is None:
        if provider == "local":
            pause_reason = (
                "vllm_tunnel_unavailable"
                if not last.get("success")
                else "batch_interrupted"
            )
        else:
            pause_reason = "gemini_quota_suspected"

    prov_label = _provider_label(provider)
    data["status"] = "paused"
    data["pause_reason"] = pause_reason
    data["paused_at"] = now
    data["finished_at"] = None
    data["summary"] = summary
    data["resume_from_filename"] = resume_filename
    data["resume_from_index"] = resume_index
    data["resume_hint"] = {
        "provider": provider,
        "resume_from_filename": resume_filename,
        "items_completed_ok": int(summary.get("succeeded") or 0),
        "items_failed_at_cutoff": int(summary.get("failed") or 0),
        "last_ok_filename": last_ok_filename or None,
        "last_ok_index": last_ok_index,
        "quota_errors_in_saved_items": len(quota_hits),
        "do_not_delete": True,
    }
    save_json(results_json_path(experiment_id), data)

    out_dir = experiment_dir(experiment_id)
    preservation = {
        "experiment_id": experiment_id,
        "protected": True,
        "model_provider": provider,
        "model_name": data.get("model_name"),
        "prompt_version": data.get("prompt_version"),
        "taxonomy_version": data.get("taxonomy_version"),
        "status": "paused",
        "n_frames": data.get("n_frames"),
        "pause_reason": pause_reason,
        "progress_snapshot": {
            "items_on_disk": len(items),
            "succeeded": summary.get("succeeded"),
            "failed": summary.get("failed"),
            "accuracy_pct": summary.get("accuracy_pct"),
            "last_ok_index": last_ok_index,
            "last_ok_filename": last_ok_filename or None,
            "last_item_success": bool(last.get("success")),
            "paused_at": now,
        },
        "resume_instructions": {
            "provider": provider,
            "n_frames": data.get("n_frames"),
            "resume_from_filename": resume_filename,
            "resume_from_index": resume_index,
            "hmi_steps": (
                f"HMI → {prov_label} → N={data.get('n_frames')} → lote {experiment_id} "
                f"→ Reanudar desde «{resume_filename}»"
            ),
        },
        "preserved_at": now,
        "note": note
        or (
            f"No borrar esta carpeta. Lote {prov_label} N={data.get('n_frames')} pausado; "
            f"reanudar en {resume_filename}."
        ),
    }
    save_json(out_dir / MANIFEST_NAME, preservation)

    paused_meta = {
        "experiment_id": experiment_id,
        "status": "paused",
        "pause_reason": pause_reason,
        "model_provider": provider,
        "items_on_disk": len(items),
        "resume_from_filename": resume_filename,
        "resume_from_index": resume_index,
        "quota_errors_in_saved_items": quota_hits,
        "paused_at": now,
    }
    save_json(out_dir / "LOT_PAUSED.json", paused_meta)

    upsert_registry_entry(
        {
            "experiment_id": experiment_id,
            "batch_id": data.get("batch_id"),
            "n_frames": data.get("n_frames"),
            "model_provider": provider,
            "status": "paused",
            "total_items": len(items),
            "accuracy_pct": summary.get("accuracy_pct"),
            "finished_at": None,
        }
    )

    return {
        "success": True,
        "experiment_id": experiment_id,
        "model_provider": provider,
        "items_on_disk": len(items),
        "accuracy_pct": summary.get("accuracy_pct"),
        "last_ok": last_ok_filename or None,
        "resume_from_filename": resume_filename,
        "resume_from_index": resume_index,
        "quota_errors_in_saved_items": len(quota_hits),
        "pause_reason": pause_reason,
        "preservation_path": str(out_dir / MANIFEST_NAME),
    }


def preserve_paused_gemini_lot(
    experiment_id: str,
    *,
    pause_reason: str = "gemini_quota_suspected",
    note: str | None = None,
) -> dict[str, Any]:
    """Alias Gemini → preserve_paused_lot."""
    return preserve_paused_lot(experiment_id, pause_reason=pause_reason, note=note)


def finalize_completed_lot(
    experiment_id: str,
    *,
    note: str | None = None,
    catalog_n: int | None = None,
) -> dict[str, Any]:
    """Marca lote completo en disco (300/300), protegido y listo para historial HMI."""
    from config import settings

    data = load_experiment_results(experiment_id)
    if not data:
        return {"success": False, "error": f"{experiment_id}: sin results.json"}

    items = data.get("items") if isinstance(data.get("items"), list) else []
    expected = catalog_n or settings.BATCH_EVAL_CLIP_COUNT
    summary = _compute_summary(items)
    provider = str(data.get("model_provider") or "local")
    prov_label = _provider_label(provider)

    if len(items) < expected:
        return {
            "success": False,
            "error": f"Solo {len(items)}/{expected} ítems; usa preserve_paused_lot para reanudar.",
            "items_on_disk": len(items),
        }

    now = datetime.now(timezone.utc).isoformat()
    finished_at = data.get("finished_at") or now
    data["status"] = "completed"
    data["finished_at"] = finished_at
    data["paused_at"] = None
    data.pop("pause_reason", None)
    data.pop("resume_from_filename", None)
    data.pop("resume_from_index", None)
    data.pop("resume_hint", None)
    data["summary"] = summary
    save_json(results_json_path(experiment_id), data)

    out_dir = experiment_dir(experiment_id)
    preservation = {
        "experiment_id": experiment_id,
        "protected": True,
        "model_provider": provider,
        "model_name": data.get("model_name"),
        "prompt_version": data.get("prompt_version"),
        "taxonomy_version": data.get("taxonomy_version"),
        "status": "completed",
        "n_frames": data.get("n_frames"),
        "completion_note": (
            f"Lote completado {len(items)}/{expected} "
            f"({summary.get('succeeded')} OK, {summary.get('failed')} fallos)."
        ),
        "progress_snapshot": {
            "items_on_disk": len(items),
            "succeeded": summary.get("succeeded"),
            "failed": summary.get("failed"),
            "accuracy_pct": summary.get("accuracy_pct"),
            "finished_at": finished_at,
        },
        "preserved_at": now,
        "completed_at": finished_at,
        "note": note
        or (
            f"No borrar esta carpeta. Referencia {prov_label} N={data.get('n_frames')} "
            f"lote completo ({summary.get('accuracy_pct')}% precisión)."
        ),
    }
    save_json(out_dir / MANIFEST_NAME, preservation)

    completion = {
        "experiment_id": experiment_id,
        "status": "completed",
        "model_provider": provider,
        "total_items": len(items),
        "accuracy_pct": summary.get("accuracy_pct"),
        "finished_at": finished_at,
        "results_json": str(results_json_path(experiment_id)),
        "items_dir": str(out_dir / "items"),
        "finalized_at": now,
        "hmi_note": "Si la HMI mostró error fetch, recarga F5 y selecciona este lote en historial.",
    }
    save_json(out_dir / "LOT_COMPLETED.json", completion)

    paused_path = out_dir / "LOT_PAUSED.json"
    if paused_path.is_file():
        paused_path.unlink()

    upsert_registry_entry(
        {
            "experiment_id": experiment_id,
            "batch_id": data.get("batch_id"),
            "n_frames": data.get("n_frames"),
            "model_provider": provider,
            "status": "completed",
            "total_items": len(items),
            "accuracy_pct": summary.get("accuracy_pct"),
            "finished_at": finished_at,
        }
    )

    return {
        "success": True,
        "experiment_id": experiment_id,
        "model_provider": provider,
        "items_on_disk": len(items),
        "accuracy_pct": summary.get("accuracy_pct"),
        "finished_at": finished_at,
        "preservation_path": str(out_dir / MANIFEST_NAME),
        "completion_path": str(out_dir / "LOT_COMPLETED.json"),
    }
