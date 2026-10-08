"""Lotes protegidos (no borrar) — p. ej. n6_lot_07 Gemini pausado por cuota."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .experiment_registry import experiment_dir


MANIFEST_NAME = "LOT_PRESERVATION.json"


def preservation_manifest_path(experiment_id: str) -> Path:
    return experiment_dir(experiment_id) / MANIFEST_NAME


def load_preservation_manifest(experiment_id: str) -> dict[str, Any] | None:
    path = preservation_manifest_path(experiment_id)
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def is_protected_lot(experiment_id: str) -> bool:
    manifest = load_preservation_manifest(experiment_id)
    return bool(manifest and manifest.get("protected"))


def protection_block_message(experiment_id: str) -> str | None:
    if not is_protected_lot(experiment_id):
        return None
    manifest = load_preservation_manifest(experiment_id) or {}
    if manifest.get("status") == "completed":
        acc = manifest.get("progress_snapshot", {}).get("accuracy_pct")
        acc_txt = f" ({acc}%)" if acc is not None else ""
        prov = manifest.get("model_provider") or "gemini"
        prov_label = "IA local" if prov == "local" else "Gemini"
        return (
            f"El lote «{experiment_id}» está protegido ({prov_label} completado{acc_txt}). "
            "No se puede eliminar."
        )
    hint = manifest.get("resume_instructions") or {}
    fn = hint.get("resume_from_filename") or "Robbery034_x264.mp4"
    prov = manifest.get("model_provider") or hint.get("provider") or "gemini"
    prov_label = "IA local" if prov == "local" else "Gemini"
    return (
        f"El lote «{experiment_id}» está protegido (pausado). "
        f"No se puede eliminar. Reanuda desde HMI con {prov_label} y clip «{fn}»."
    )
