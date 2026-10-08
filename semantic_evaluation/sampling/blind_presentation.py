"""Lógica de presentación ciega: asignación Descripción 1 / Descripción 2 ↔ fuente real."""

from __future__ import annotations

from typing import Any, Literal

SourceMode = Literal["cloud", "local"]

UI_PRESENTATION_MODE = "blind_dual_alternating_v1"


def blind_source_assignment(order_index: int) -> tuple[SourceMode, SourceMode]:
    """Patrón determinístico auditable por order_index (1-based).

    - Ímpar: Descripción 1 = nube, Descripción 2 = local
    - Par:   Descripción 1 = local, Descripción 2 = nube
    """
    if order_index % 2 == 1:
        return "cloud", "local"
    return "local", "cloud"


def narrative_phases_to_dict(
    before: str | None,
    during: str | None,
    after: str | None,
) -> dict[str, str]:
    return {
        "before": (before or "").strip() or "—",
        "during": (during or "").strip() or "—",
        "after": (after or "").strip() or "—",
    }


def build_blind_narratives(
    *,
    order_index: int,
    cloud_narrative: dict[str, str],
    local_narrative: dict[str, str],
) -> dict[str, Any]:
    """Construye payload persistible con fuentes y textos por descripción visible."""
    d1_src, d2_src = blind_source_assignment(order_index)
    pool = {"cloud": cloud_narrative, "local": local_narrative}
    return {
        "description_1_source": d1_src,
        "description_2_source": d2_src,
        "description_1_narrative": pool[d1_src],
        "description_2_narrative": pool[d2_src],
        "ui_presentation_mode": UI_PRESENTATION_MODE,
    }


def public_description_payload(narrative: dict[str, str] | None) -> dict[str, str]:
    """Payload seguro para el evaluador (sin metadatos de fuente)."""
    if not narrative:
        return {"before": "—", "during": "—", "after": "—"}
    return {
        "before": narrative.get("before") or "—",
        "during": narrative.get("during") or "—",
        "after": narrative.get("after") or "—",
    }
