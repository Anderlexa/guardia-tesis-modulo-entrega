"""Controller del análisis global."""

from __future__ import annotations

from typing import Any

from backend.global_analysis_services import (
    global_analysis_regenerate_service,
    global_analysis_summary_service,
)


async def handle_global_analysis_summary() -> dict[str, Any]:
    return global_analysis_summary_service()


async def handle_global_analysis_regenerate() -> dict[str, Any]:
    return global_analysis_regenerate_service()
