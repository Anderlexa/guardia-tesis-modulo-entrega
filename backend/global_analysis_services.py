"""Servicios HTTP para análisis global de lotes."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from evaluation.global_analysis.paths import SUMMARY_JSON, ensure_output_dirs


def global_analysis_summary_service() -> dict[str, Any]:
    ensure_output_dirs()
    if not SUMMARY_JSON.is_file():
        return {
            "available": False,
            "message": "Análisis no generado. Ejecute POST /global-analysis/regenerate o el script run.py.",
        }
    try:
        data = json.loads(SUMMARY_JSON.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return {"available": False, "message": f"No se pudo leer summary: {exc}"}
    data["available"] = True
    return data


def global_analysis_regenerate_service() -> dict[str, Any]:
    from evaluation.global_analysis.run import run_global_analysis

    summary = run_global_analysis()
    summary["available"] = True
    summary["regenerated"] = True
    return summary
