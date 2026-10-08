"""Trazabilidad por ítem de lote (paridad con artefactos Gemini)."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from config import settings
from core.utils import save_json

from .experiment_registry import experiment_dir


def _latest_artifact(directory: Path, clip_id: str, suffix: str) -> str | None:
    if not clip_id or not directory.is_dir():
        return None
    matches = sorted(
        directory.glob(f"{clip_id}__*{suffix}"),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    return str(matches[0].resolve()) if matches else None


def enrich_item_trace(
    item: dict[str, Any],
    payload: dict[str, Any],
    *,
    model_provider: str,
    prompt_version: str | None = None,
) -> dict[str, Any]:
    """Añade rutas de artefactos y códigos de error (comparable con Gemini)."""
    out = dict(item)
    clip_id = out.get("clip_id")
    if clip_id:
        if model_provider == "local":
            out["model_raw_path"] = _latest_artifact(settings.OLLAMA_RAW_DIR, clip_id, ".txt")
        else:
            out["model_raw_path"] = _latest_artifact(settings.GEMINI_RAW_DIR, clip_id, ".txt")
        out["model_json_path"] = _latest_artifact(settings.GEMINI_JSON_DIR, clip_id, ".json")

    err = payload.get("error") if not payload.get("success") else None
    if isinstance(err, dict):
        out["error_code"] = err.get("code")
        if not out.get("error"):
            out["error"] = err.get("message") or err.get("detail")

    out["model_provider"] = model_provider
    if prompt_version:
        out["prompt_version"] = prompt_version
    out["model_name"] = (
        settings.OLLAMA_MODEL if model_provider == "local" else settings.GEMINI_MODEL_NAME
    )

    timings = out.get("processing_timings_sec")
    if isinstance(timings, dict):
        out["ai_model_sec"] = timings.get("ai_model_request_response_sec")
        out["ai_parse_sec"] = timings.get("ai_parse_json_sec")
        out["ai_normalize_sec"] = timings.get("ai_normalize_sec")
        out["pipeline_sec"] = timings.get("pipeline_total_sec") or timings.get("ai_analysis_total_sec")

    return out


def save_item_trace_file(experiment_id: str, item: dict[str, Any]) -> Path | None:
    """Guarda copia por clip en ``experiments/<id>/items/``."""
    idx = item.get("index")
    if idx is None:
        return None
    trace_dir = experiment_dir(experiment_id) / "items"
    trace_dir.mkdir(parents=True, exist_ok=True)
    clip = str(item.get("clip_id") or f"idx{idx}")
    safe = re.sub(r"[^\w.\-]", "_", clip)[:72]
    path = trace_dir / f"{int(idx):04d}_{safe}.json"
    save_json(path, item)
    return path
