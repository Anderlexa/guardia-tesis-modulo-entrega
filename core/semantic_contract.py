"""Contrato semántico formal: severidad, confianza, provenance y prioridad."""

from __future__ import annotations

import re
from typing import Any, Final

from core.category_catalog import (
    CATEGORY_SLUG_ACCIDENTES,
    CATEGORY_SLUG_INCENDIOS,
    CATEGORY_SLUG_INCIDENTES_PEATONALES,
    CATEGORY_SLUG_INDETERMINADA,
    CATEGORY_SLUG_SIN_INCIDENTES,
    EVAL_CATEGORY_SLUGS,
    slug_to_eval_slug,
    slug_to_spanish_label,
)
from core.runtime_context import InferenceRuntimeContext

# --- Orígenes de confianza (no mezclar con salida del modelo) ---
CONFIDENCE_ORIGIN_MODEL: Final[str] = "model_confianza"
CONFIDENCE_ORIGIN_HEURISTIC: Final[str] = "heuristic_motion"
CONFIDENCE_ORIGIN_UNAVAILABLE: Final[str] = "unavailable"

# --- Fuentes de severidad / prioridad operativa ---
SEVERITY_SOURCE_TAXONOMY_V2: Final[str] = "taxonomy_v2_slug"
SEVERITY_SOURCE_LEGACY_KEYWORDS: Final[str] = "legacy_keyword_label"
SEVERITY_SOURCE_UNKNOWN: Final[str] = "unknown"

PRIORITY_SOURCE_PUNT: Final[str] = "model_punt_array"
PRIORITY_SOURCE_SENALES: Final[str] = "model_senales"
PRIORITY_SOURCE_NARRATIVE: Final[str] = "narrative_inference"

_SEVERITY_LABELS: Final[dict[str, str]] = {
    "critical": "Crítica",
    "high": "Alta",
    "medium": "Media",
    "low": "Baja",
    "unknown": "Sin clasificar",
}

# Severidad formal por slug v2 (no subprioriza incendios ni accidentes).
SEVERITY_BY_EVAL_SLUG: Final[dict[str, str]] = {
    CATEGORY_SLUG_INCENDIOS: "critical",
    CATEGORY_SLUG_ACCIDENTES: "high",
    CATEGORY_SLUG_INCIDENTES_PEATONALES: "critical",
    CATEGORY_SLUG_SIN_INCIDENTES: "low",
    CATEGORY_SLUG_INDETERMINADA: "unknown",
}

# Espejo legacy keyword (solo fallback para históricos sin slug).
_LEGACY_KEYWORD_RULES: Final[tuple[tuple[str, tuple[str, ...]], ...]] = (
    ("critical", ("pelea", "asalto", "arma", "disparo", "agresión", "agresion", "incendio", "fuego")),
    ("high", ("robo", "vandalismo", "persecución", "persecucion", "hurto", "accidente", "colision", "choque")),
    ("medium", ("alteración", "alteracion", "disturbio", "sospech", "incidente")),
    ("low", ("normal", "sin incidente", "todo normal", "tranquilo")),
)

CONFIDENCE_DISPLAY_LABELS: Final[dict[str, str]] = {
    CONFIDENCE_ORIGIN_MODEL: "modelo",
    CONFIDENCE_ORIGIN_HEURISTIC: "estimada",
    CONFIDENCE_ORIGIN_UNAVAILABLE: "no disponible",
}

_EVIDENCE_FRAME_RE = re.compile(
    r"(?:^f\s*(\d+)\s*:|frame\s*#?\s*(\d+))",
    re.IGNORECASE,
)


def resolve_severity(
    *,
    category_slug: str | None = None,
    category_label: str | None = None,
) -> dict[str, str]:
    """Severidad formal; prioriza slug v2 sobre keywords en etiqueta."""
    slug = slug_to_eval_slug(category_slug) if category_slug else None
    if not slug or slug == CATEGORY_SLUG_INDETERMINADA:
        slug = slug_to_eval_slug(category_label) if category_label else CATEGORY_SLUG_INDETERMINADA

    if slug in SEVERITY_BY_EVAL_SLUG:
        level = SEVERITY_BY_EVAL_SLUG[slug]
        if level != "unknown":
            return {
                "level": level,
                "label": _SEVERITY_LABELS[level],
                "source": SEVERITY_SOURCE_TAXONOMY_V2,
            }

    text = (category_label or category_slug or "").strip().lower()
    if not text or text == "—":
        return {
            "level": "unknown",
            "label": _SEVERITY_LABELS["unknown"],
            "source": SEVERITY_SOURCE_UNKNOWN,
        }

    for level, keywords in _LEGACY_KEYWORD_RULES:
        if any(kw in text for kw in keywords):
            return {
                "level": level,
                "label": _SEVERITY_LABELS[level],
                "source": SEVERITY_SOURCE_LEGACY_KEYWORDS,
            }

    return {
        "level": "medium",
        "label": _SEVERITY_LABELS["medium"],
        "source": SEVERITY_SOURCE_LEGACY_KEYWORDS,
    }


def resolve_confidence(
    model_output: dict[str, Any] | None,
    metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Confianza con origen explícito; nunca presenta heurística como modelo."""
    meta = metadata or {}
    if model_output and isinstance(model_output.get("confianza"), (int, float)):
        val = max(0.0, min(1.0, float(model_output["confianza"])))
        return {
            "value": val,
            "origin": CONFIDENCE_ORIGIN_MODEL,
            "display_percent": round(val * 100),
            "label": f"{round(val * 100)}% conf. (modelo)",
        }

    score = 0.72
    if meta.get("fallback_used"):
        score -= 0.12
    motion_scores = meta.get("motion_scores") or []
    if isinstance(motion_scores, list) and len(motion_scores) >= 2:
        avg = sum(float(x) for x in motion_scores) / len(motion_scores)
        spread = max(motion_scores) - min(motion_scores)
        score += min(0.15, avg * 0.05)
        score += min(0.08, spread * 0.02)
    evidences = (model_output or {}).get("evidences") or (model_output or {}).get("evidencias_clave") or []
    if isinstance(evidences, list) and len(evidences) >= 3:
        score += 0.05
    val = max(0.35, min(0.98, score))
    return {
        "value": val,
        "origin": CONFIDENCE_ORIGIN_HEURISTIC,
        "display_percent": round(val * 100),
        "label": f"{round(val * 100)}% conf. (estimada)",
    }


def resolve_fallback(metadata: dict[str, Any] | None) -> dict[str, Any]:
    meta = metadata or {}
    used = bool(meta.get("fallback_used"))
    reason = meta.get("fallback_reason")
    if used and not reason:
        strategy = meta.get("selection_strategy_id") or meta.get("selection_strategy")
        reason = f"aufm_window_deficit:{strategy or 'unknown'}"
    return {"used": used, "reason": reason if used else None}


def resolve_provider_provenance(
    *,
    provider: str | None,
    metadata: dict[str, Any] | None = None,
    runtime: InferenceRuntimeContext | None = None,
) -> dict[str, Any]:
    """Provenance real Gemini / vLLM / Ollama."""
    meta = metadata or {}
    prov = (runtime.provider if runtime else provider or meta.get("model_provider") or "unknown").strip().lower()

    if runtime is not None:
        backend = runtime.local_inference_backend
        model_id = runtime.model_id
        model_label = runtime.resolve_model_label()
        prompt_version = runtime.prompt_version
    else:
        backend = None
        model_id = None
        model_label = meta.get("model_name")
        prompt_version = None
        if prov == "local":
            from config import settings

            backend = (settings.LOCAL_INFERENCE_BACKEND or "vllm").strip().lower()
            if not model_label:
                if backend == "vllm":
                    model_label = f"local vLLM ({settings.VLLM_MODEL})"
                else:
                    mid = settings.OLLAMA_MODEL or settings.DEFAULT_OLLAMA_MODEL
                    model_label = f"local Ollama ({mid})"
        elif prov == "gemini" and not model_label:
            from config import settings

            model_label = f"gemini ({settings.GEMINI_MODEL_NAME})"

    display_name = "Gemini" if prov == "gemini" else "IA Local" if prov == "local" else "Sin huella"
    sub = model_id or model_label or prov
    if prov == "local" and backend:
        sub = f"{backend} · {model_id or sub}"

    return {
        "provider": prov if prov in ("gemini", "local") else "unknown",
        "local_inference_backend": backend,
        "model_id": model_id,
        "model_label": model_label,
        "prompt_version": prompt_version,
        "display_name": display_name,
        "display_sub": sub,
    }


def parse_evidence_frame_position(text: str) -> int | None:
    """Parsea ``f2:llamas``, ``Frame 2:`` o ``frame #3``."""
    match = _EVIDENCE_FRAME_RE.search(str(text).strip())
    if not match:
        return None
    raw = match.group(1) or match.group(2)
    try:
        pos = int(raw)
    except (TypeError, ValueError):
        return None
    return pos if pos >= 1 else None


def link_evidences_to_frames(
    evidences: list[str] | None,
    frames: list[dict[str, Any]],
    *,
    trigger_frame_index: int | None = None,
) -> list[dict[str, Any]]:
    """Enlaza evidencias a posiciones del collage (1..N)."""
    linked: list[dict[str, Any]] = []
    for idx, text in enumerate(evidences or []):
        frame_pos = parse_evidence_frame_position(str(text))
        if frame_pos is None and frames:
            frame_pos = min(idx + 1, len(frames))
        frame = next((f for f in frames if f.get("position") == frame_pos), None)
        importance = (
            "high"
            if frame_pos == trigger_frame_index
            else "medium"
            if idx == 0
            else "normal"
        )
        linked.append(
            {
                "id": f"E{idx + 1}",
                "index": idx + 1,
                "text": str(text),
                "framePos": frame_pos,
                "timestampSec": frame.get("timestampSec") if frame else None,
                "importance": importance,
            }
        )
    return linked


def build_frames_from_pipeline_summary(pipeline_summary: dict[str, Any] | None) -> list[dict[str, Any]]:
    ps = pipeline_summary or {}
    timeline = ps.get("selected_frame_timeline") or []
    if timeline:
        return [
            {
                "position": int(item.get("position") or i + 1),
                "frameIndex": item.get("frame_index"),
                "timestampSec": float(item.get("timestamp_sec") or 0.0),
                "motionScore": item.get("motion_score"),
            }
            for i, item in enumerate(timeline)
        ]
    timestamps = ps.get("selected_timestamps_sec") or []
    indices = ps.get("selected_indices") or []
    scores = ps.get("motion_scores") or []
    return [
        {
            "position": i + 1,
            "frameIndex": indices[i] if i < len(indices) else None,
            "timestampSec": float(ts),
            "motionScore": scores[i] if i < len(scores) else None,
        }
        for i, ts in enumerate(timestamps)
    ]


def build_hmi_semantics(
    metadata: dict[str, Any] | None,
    model_output: dict[str, Any] | None,
    *,
    provider: str | None = None,
    runtime: InferenceRuntimeContext | None = None,
) -> dict[str, Any]:
    """View model formal consumible por la HMI sin heurísticas críticas locales."""
    meta = metadata or {}
    mo = model_output or {}
    category_slug = mo.get("category_slug")
    category_label = mo.get("categoria_normalizada") or mo.get("category")

    return {
        "taxonomy_version": "v2_incidentes_4clases",
        "category_slug": category_slug or slug_to_eval_slug(category_label),
        "category_label": category_label or (
            slug_to_spanish_label(category_slug) if category_slug else None
        ),
        "severity": resolve_severity(
            category_slug=category_slug,
            category_label=category_label,
        ),
        "confidence": resolve_confidence(mo, meta),
        "provider": resolve_provider_provenance(
            provider=provider or meta.get("model_provider"),
            metadata=meta,
            runtime=runtime,
        ),
        "fallback": resolve_fallback(meta),
        "priority_sources": {
            "punt": PRIORITY_SOURCE_PUNT,
            "senales": PRIORITY_SOURCE_SENALES,
            "narrative": PRIORITY_SOURCE_NARRATIVE,
        },
    }
