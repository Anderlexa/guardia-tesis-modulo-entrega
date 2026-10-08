"""Carga y consolidación de resultados de lotes desde disco."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from config import settings
from config.constants import FRAME_SELECTION_STRATEGY_STORAGE
from core.category_catalog import CATEGORY_LABELS_ES, canonicalize_for_metrics
from evaluation.experiment_registry import (
    REFERENCE_EXPERIMENTS,
    experiments_root,
    is_known_experiment_id,
    load_experiment_results,
    results_json_path,
)


DEFAULT_STRATEGY = next(iter(FRAME_SELECTION_STRATEGY_STORAGE.values()))


def _strategy_label(storage: str | None) -> str:
    if not storage:
        return "dense_optical_flow_farneback"
    if "equal_windows" in storage:
        return "optical_window"
    return "dense_optical_flow_farneback"


def _model_ia(provider: str | None) -> str:
    return "gemini_cloud" if (provider or "").strip().lower() == "gemini" else "qwen_local"


def _category_label(slug: str | None) -> str:
    if not slug:
        return ""
    key = canonicalize_for_metrics(slug)
    return CATEGORY_LABELS_ES.get(key, slug)


def _ms_from_sec(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return round(float(value) * 1000.0, 3)
    except (TypeError, ValueError):
        return None


def _timing_ms(timings: dict[str, Any] | None, *keys: str) -> float | None:
    if not timings:
        return None
    for key in keys:
        if key in timings and timings[key] is not None:
            return _ms_from_sec(timings[key])
    return None


def discover_experiment_ids() -> list[str]:
    root = experiments_root()
    ids: list[str] = []
    if root.is_dir():
        for child in sorted(root.iterdir()):
            if not child.is_dir():
                continue
            eid = child.name
            if not is_known_experiment_id(eid):
                continue
            if results_json_path(eid).is_file():
                ids.append(eid)
    for ref_id in REFERENCE_EXPERIMENTS:
        if results_json_path(ref_id).is_file() and ref_id not in ids:
            ids.append(ref_id)
    return ids


def _experiment_selection_strategy(header: dict[str, Any]) -> str:
    for key in ("selection_strategy_storage", "selection_strategy"):
        val = header.get(key)
        if val:
            return str(val)
    return DEFAULT_STRATEGY


def _prompt_text(header: dict[str, Any]) -> str | None:
    doc = header.get("ai_documentation") or {}
    text = doc.get("prompt_text")
    if text:
        return str(text)
    return None


def _load_pipeline_meta(clip_id: str) -> dict[str, Any]:
    path = settings.PIPELINE_METADATA_DIR / f"{clip_id}.json"
    if not path.is_file():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def build_master_rows() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Devuelve (filas clip, metadatos lote)."""
    clip_rows: list[dict[str, Any]] = []
    lot_rows: list[dict[str, Any]] = []

    for experiment_id in discover_experiment_ids():
        if not is_known_experiment_id(experiment_id):
            continue
        header = load_experiment_results(experiment_id)
        if not header:
            continue

        items = header.get("items") if isinstance(header.get("items"), list) else []
        if not items:
            continue

        strategy_storage = _experiment_selection_strategy(header)
        strategy_label = _strategy_label(strategy_storage)
        prompt_id = header.get("prompt_version")
        prompt_texto = _prompt_text(header)
        lot_meta = {
            "lote_id": experiment_id,
            "lot_number": header.get("lot_number"),
            "n_frames": header.get("n_frames"),
            "model_provider": header.get("model_provider"),
            "model_name": header.get("model_name"),
            "prompt_id": prompt_id,
            "prompt_texto": prompt_texto,
            "estrategia_seleccion": strategy_label,
            "estrategia_seleccion_storage": strategy_storage,
            "status": header.get("status"),
            "total_items": len(items),
            "succeeded": sum(1 for i in items if i.get("success")),
            "accuracy_pct": (header.get("summary") or {}).get("accuracy_canonical_pct")
            or (header.get("summary") or {}).get("accuracy_pct"),
            "started_at": header.get("started_at"),
            "finished_at": header.get("finished_at"),
            "lote_completo": len(items) >= settings.BATCH_EVAL_CLIP_COUNT
            and header.get("status") == "completed",
        }
        lot_rows.append(lot_meta)

        for item in items:
            if not isinstance(item, dict):
                continue
            timings = item.get("processing_timings_sec") or {}
            pipeline_meta = _load_pipeline_meta(str(item.get("clip_id") or ""))
            motion_scores = pipeline_meta.get("motion_scores") or []
            motion_avg = (
                round(sum(float(x) for x in motion_scores) / len(motion_scores), 6)
                if motion_scores
                else None
            )
            selected_indices = pipeline_meta.get("selected_indices") or []
            spread = (
                max(selected_indices) - min(selected_indices)
                if len(selected_indices) >= 2
                else None
            )

            gt_slug = canonicalize_for_metrics(
                item.get("ground_truth_eval_category") or item.get("ground_truth_category")
            )
            pred_slug = canonicalize_for_metrics(
                item.get("categoria_normalizada") or item.get("predicted_category_slug")
            )

            clip_rows.append(
                {
                    "lote_id": experiment_id,
                    "lot_number": item.get("lot_number") or header.get("lot_number"),
                    "clip_id": item.get("clip_id"),
                    "video_filename": item.get("video_filename") or item.get("filename"),
                    "index_in_batch": item.get("index"),
                    "categoria": gt_slug,
                    "categoria_label": _category_label(gt_slug),
                    "prompt_id": item.get("prompt_version") or prompt_id,
                    "prompt_texto": prompt_texto,
                    "modelo_ia": _model_ia(item.get("model_provider") or header.get("model_provider")),
                    "model_name": item.get("model_name") or header.get("model_name"),
                    "n_frames_solicitados": item.get("n_frames") or header.get("n_frames"),
                    "n_frames_entregados": pipeline_meta.get("n_requested")
                    or item.get("n_frames")
                    or header.get("n_frames"),
                    "estrategia_seleccion": strategy_label,
                    "tiempo_seleccion_frames_ms": _timing_ms(
                        timings,
                        "optical_flow_selection_sec",
                        "visual_pipeline_total_sec",
                    ),
                    "tiempo_inferencia_ia_ms": _timing_ms(
                        timings,
                        "ai_model_request_response_sec",
                        "ai_analysis_total_sec",
                    ),
                    "tiempo_total_pipeline_ms": _ms_from_sec(item.get("processing_time_sec")),
                    "clasificacion_predicha": pred_slug,
                    "clasificacion_predicha_label": _category_label(pred_slug),
                    "clasificacion_real": gt_slug,
                    "clasificacion_real_label": _category_label(gt_slug),
                    "es_correcto": bool(item.get("category_match_canonical")),
                    "confianza": item.get("confianza"),
                    "motion_score_promedio": motion_avg,
                    "selected_indices_spread": spread,
                    "selected_indices": selected_indices or None,
                    "fps": pipeline_meta.get("fps"),
                    "duracion_sec": pipeline_meta.get("duration_sec")
                    or pipeline_meta.get("video_duration_sec"),
                    "resolucion": pipeline_meta.get("resolution")
                    or pipeline_meta.get("video_resolution"),
                    "frame_count": pipeline_meta.get("frame_count"),
                    "tokens_entrada": None,
                    "tokens_salida": None,
                    "success": bool(item.get("success")),
                    "error": item.get("error"),
                    "timestamp_inicio": header.get("started_at"),
                    "timestamp_fin": item.get("processed_at") or header.get("finished_at"),
                    "lote_completo": lot_meta["lote_completo"],
                    "overhead_ms": None,
                }
            )

    for row in clip_rows:
        total = row.get("tiempo_total_pipeline_ms")
        sel = row.get("tiempo_seleccion_frames_ms") or 0
        inf = row.get("tiempo_inferencia_ia_ms") or 0
        if total is not None:
            row["overhead_ms"] = round(max(0.0, total - sel - inf), 3)

    return clip_rows, lot_rows
