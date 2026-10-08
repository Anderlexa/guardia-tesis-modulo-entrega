"""Registro de versiones de prompt y configuración Gemini (documentación de tesis)."""

from __future__ import annotations

from typing import Any

from config import settings
from core.prompts import (
    PROMPT_VERSION,
    PROMPT_VERSION_OLLAMA,
    PROMPT_VERSION_VLLM,
    build_gemini_prompt,
    build_ollama_classify_prompt,
    build_ollama_interpret_prompt,
    build_vllm_prompt,
)


def _gemini_generation_config() -> dict[str, Any]:
    return {
        "temperature": settings.GEMINI_TEMPERATURE,
        "top_p": settings.GEMINI_TOP_P,
        "max_output_tokens": settings.GEMINI_MAX_OUTPUT_TOKENS,
        "response_mime_type": "application/json",
    }


# Metadatos por versión (corridas históricas + activa). Texto completo solo para la versión activa.
PROMPT_VERSION_CATALOG: dict[str, dict[str, Any]] = {
    "v2-es-closed-catalog": {
        "title": "v2 — Catálogo cerrado ES",
        "thesis_summary": (
            "Primera versión con catálogo cerrado en español y JSON estructurado "
            "(before/during/after). Sin árbol de decisión ni senales/punt."
        ),
        "json_schema": "legacy (categoria_normalizada + before/during/after + evidencias_clave)",
        "post_processing": "Normalización básica de catálogo.",
    },
    "v3-disambiguation-cctv": {
        "title": "v3 — Desambiguación CCTV",
        "thesis_summary": (
            "Guía de desambiguación ampliada para confusions frecuentes. "
            "JSON legacy completo."
        ),
        "json_schema": "legacy completo",
        "post_processing": "Normalizador con contexto.",
    },
    "v4.1-strict-catalog-evidence": {
        "title": "v4.1 — Catálogo estricto + few-shot",
        "thesis_summary": (
            "Protocolo «clase primero», guía A–I y 6 few-shots hard negative. "
            "Mejor equilibrio global en n6_lot_02 (64.4%)."
        ),
        "json_schema": "legacy completo",
        "post_processing": "Disambiguación por keywords en normalizer.",
    },
    "v4.2-precision-disambiguation": {
        "title": "v4.2 — Precisión / regla G primero",
        "thesis_summary": (
            "Priorizó accidente vs disparo (regla G al inicio). "
            "Mejoró incendios pero degradó disparos (n6_lot_03: 62.8%)."
        ),
        "json_schema": "legacy + evidencias obligatorias arma/llamas",
        "post_processing": "Igual que v4.1.",
    },
    "v4.3-v41-prompt-context-recovery": {
        "title": "v4.3 — Texto v4.1 + post-proceso reforzado",
        "thesis_summary": (
            "Revertido a guía v4.1; post-proceso con recuperación disparos/incendios. "
            "n6_lot_04: 64.8% global (mejor hasta esa fecha)."
        ),
        "json_schema": "legacy completo",
        "post_processing": "category_disambiguation v4.3 + category_scoring (sin JSON compacto).",
    },
    "v5.0-decision-tree-scoring": {
        "title": "v5.0 — Árbol de decisión + puntuación",
        "thesis_summary": (
            "senales_observadas + puntuacion_clases 0–3 + arbitraje_final. "
            "JSON largo; muchos truncados en n6_lot_05."
        ),
        "json_schema": "senales_observadas + puntuacion_clases + salida legacy",
        "post_processing": "Resolución por puntuación y señales.",
    },
    "v5.1-compact-json": {
        "title": "v5.1 — JSON compacto",
        "thesis_summary": (
            "senales (6 bool cortos) + punt[5] + salida mínima sin before/during/after. "
            "Árbol P1–P6 en prompt; problemas de parser en n6_lot_05/06."
        ),
        "json_schema": "senales + punt + categoria_normalizada (compacto)",
        "post_processing": "Igual que v5.0 + reparación JSON truncado.",
    },
    "v4.3-ollama-two-stage": {
        "title": "Ollama Qwen — dos etapas v4.3 compacto",
        "thesis_summary": (
            "Etapa 1: senales+punt+clase (prompt corto, format=json). "
            "Etapa 2: narrativa con clase fija. n6_local_lot_01: ~35% (137/250, cancelado)."
        ),
        "json_schema": "etapa1 senales+punt; etapa2 before/during/after",
        "post_processing": "Mismo normalizer y category_scoring/disambiguation que Gemini.",
    },
    "v4.4-ollama-hybrid": {
        "title": "Ollama Qwen — híbrido v4.4",
        "thesis_summary": "Piloto 25 clips: 24% precisión; colapso a indeterminada (13/25).",
        "json_schema": "etapa1 senales+punt; etapa2 narrativa",
        "post_processing": "v4.4 scoring/disambiguación.",
    },
    "v4.5-ollama-hybrid": {
        "title": "Ollama Qwen — híbrido v4.5",
        "thesis_summary": "Piloto 25 clips: 36% (9/25); robos 40%; aún muchos punt=0.",
        "json_schema": "etapa1 senales+punt (schema) + etapa2",
        "post_processing": "v4.5 + recupera_*_desde_indeterminada",
    },
    "v4.6-ollama-hybrid": {
        "title": "Ollama Qwen — híbrido v4.6",
        "thesis_summary": (
            "Piloto two-stage 25 clips: 44% (11/25); disparos 20%. "
            "Lote n6_local_lot_02: two-stage (piloto 44%); unified 28% (sobre-disparos). "
            "Post-proceso: repair_degenerate + disambiguación v4.6."
        ),
        "json_schema": "unified: senales+punt+narrativa; two-stage: etapa1+2",
        "post_processing": "repair_degenerate + disambiguación v4.6",
    },
    "v5-incidentes-4clases-vllm72b-v3": {
        "title": "Gemini v5 + anexo visual VLLM v3 (Qwen2.5-VL-72B)",
        "thesis_summary": (
            "Misma taxonomía v5 que Gemini; system = build_gemini_prompt + anexo v3. "
            "Calibración piloto 5×4: mejor balance iter_06–09 (60% incendios/peatonales, 80% normal). "
            "Lote 300 con N=6 según operación batch."
        ),
        "json_schema": "senales + punt[4] + categoria_normalizada (v5)",
        "post_processing": (
            "category_scoring (punt×4) + category_disambiguation v2 + normalizer."
        ),
    },
    "v4.3-v41-compact-json": {
        "title": "v4.3 + JSON compacto v5.1 (activo Gemini)",
        "thesis_summary": (
            "Combina guía y desambiguación v4.1 (mejor global en lot_04) con "
            "salida compacta senales+punt. Post-proceso v4.3 mantenido."
        ),
        "json_schema": "senales + punt + categoria_normalizada (compacto)",
        "post_processing": (
            "category_scoring (senales/punt) + category_disambiguation v4.3; "
            "before/during/after generados en normalizer."
        ),
    },
}


def catalog_entry_for_version(prompt_version: str) -> dict[str, Any]:
    return dict(
        PROMPT_VERSION_CATALOG.get(
            prompt_version,
            {
                "title": prompt_version or "desconocida",
                "thesis_summary": "Versión no documentada en el registro.",
                "json_schema": "—",
                "post_processing": "—",
            },
        )
    )


def _ollama_generation_config() -> dict[str, Any]:
    return {
        "temperature": settings.OLLAMA_TEMPERATURE,
        "num_ctx": settings.OLLAMA_NUM_CTX,
        "num_predict": settings.OLLAMA_NUM_PREDICT,
        "two_stage": settings.OLLAMA_TWO_STAGE,
    }


def resolve_prompt_version_for_provider(model_provider: str) -> str:
    """Prompt activo según proveedor (Gemini / Ollama / vLLM)."""
    is_local = model_provider == "local"
    backend = (settings.LOCAL_INFERENCE_BACKEND or "vllm").strip().lower()
    if is_local and backend == "vllm":
        return PROMPT_VERSION_VLLM
    if is_local:
        return PROMPT_VERSION_OLLAMA
    return PROMPT_VERSION


def build_ai_documentation_snapshot(
    n_frames: int,
    *,
    model_provider: str = "gemini",
) -> dict[str, Any]:
    """Snapshot para persistir en results.json (tesis / reproducibilidad)."""
    is_local = model_provider == "local"
    backend = (settings.LOCAL_INFERENCE_BACKEND or "vllm").strip().lower()
    use_vllm = is_local and backend == "vllm"
    prompt_version = resolve_prompt_version_for_provider(model_provider)
    meta = catalog_entry_for_version(prompt_version)
    if use_vllm:
        prompt_text = build_vllm_prompt(
            n_frames,
            addendum_version=int(settings.VLLM_ADDENDUM_VERSION),
        )
        generation_config = {
            "temperature": settings.VLLM_TEMPERATURE,
            "top_p": settings.VLLM_TOP_P,
            "max_tokens": settings.VLLM_MAX_TOKENS,
            "seed": settings.VLLM_SEED,
            "addendum_version": settings.VLLM_ADDENDUM_VERSION,
        }
        env_snapshot = {
            "VLLM_BASE_URL": settings.VLLM_BASE_URL,
            "VLLM_MODEL": settings.VLLM_MODEL,
            "VLLM_TEMPERATURE": settings.VLLM_TEMPERATURE,
            "VLLM_TOP_P": settings.VLLM_TOP_P,
            "VLLM_MAX_TOKENS": settings.VLLM_MAX_TOKENS,
            "VLLM_SEED": settings.VLLM_SEED,
            "VLLM_ADDENDUM_VERSION": settings.VLLM_ADDENDUM_VERSION,
            "LOCAL_INFERENCE_BACKEND": backend,
        }
        model_name = settings.VLLM_MODEL
    elif is_local:
        prompt_text = (
            "=== ETAPA 1 (clasificación) ===\n"
            + build_ollama_classify_prompt(n_frames)
            + "\n\n=== ETAPA 2 (interpretación, clase fija) ===\n"
            + build_ollama_interpret_prompt(
                n_frames,
                categoria_normalizada="<etiqueta de etapa 1>",
                confianza=0.0,
                trigger_frame_index=1,
            )
        )
        generation_config = _ollama_generation_config()
        env_snapshot = {
            "OLLAMA_BASE_URL": settings.OLLAMA_BASE_URL,
            "OLLAMA_MODEL": settings.OLLAMA_MODEL,
            "OLLAMA_TEMPERATURE": settings.OLLAMA_TEMPERATURE,
            "OLLAMA_NUM_CTX": settings.OLLAMA_NUM_CTX,
            "OLLAMA_NUM_PREDICT": settings.OLLAMA_NUM_PREDICT,
            "OLLAMA_TWO_STAGE": settings.OLLAMA_TWO_STAGE,
        }
        model_name = settings.OLLAMA_MODEL
    else:
        prompt_text = build_gemini_prompt(n_frames)
        generation_config = _gemini_generation_config()
        env_snapshot = {
            "GEMINI_TEMPERATURE": settings.GEMINI_TEMPERATURE,
            "GEMINI_TOP_P": settings.GEMINI_TOP_P,
            "GEMINI_MAX_OUTPUT_TOKENS": settings.GEMINI_MAX_OUTPUT_TOKENS,
            "GEMINI_MODEL_NAME": settings.GEMINI_MODEL_NAME,
            "GEMINI_SAFETY_MODE": settings.GEMINI_SAFETY_MODE,
        }
        model_name = settings.GEMINI_MODEL_NAME

    return {
        "prompt_version": prompt_version,
        "prompt_title": meta.get("title"),
        "thesis_summary": meta.get("thesis_summary"),
        "json_schema": meta.get("json_schema"),
        "post_processing": meta.get("post_processing"),
        "model_provider": model_provider,
        "model_name": model_name,
        "n_frames": n_frames,
        "generation_config": generation_config,
        "env_snapshot": env_snapshot,
        "prompt_text": prompt_text,
    }


def resolve_ai_documentation_for_experiment(
    experiment_data: dict[str, Any] | None,
) -> dict[str, Any]:
    """Documentación para la HMI: prioriza snapshot guardado en la corrida."""
    if not experiment_data:
        return {"found": False, "message": "Sin results.json para este experimento."}

    stored = experiment_data.get("ai_documentation")
    prompt_version = experiment_data.get("prompt_version") or PROMPT_VERSION
    n_frames = int(experiment_data.get("n_frames") or settings.DEFAULT_N)
    meta = catalog_entry_for_version(prompt_version)

    if isinstance(stored, dict) and stored.get("prompt_version"):
        out = dict(stored)
        out["found"] = True
        out["experiment_id"] = experiment_data.get("experiment_id")
        out["batch_id"] = experiment_data.get("batch_id")
        out["status"] = experiment_data.get("status")
        out["catalog"] = meta
        if not out.get("prompt_text") and prompt_version == PROMPT_VERSION:
            out["prompt_text"] = build_gemini_prompt(n_frames)
        return out

    return {
        "found": True,
        "experiment_id": experiment_data.get("experiment_id"),
        "batch_id": experiment_data.get("batch_id"),
        "status": experiment_data.get("status"),
        "prompt_version": prompt_version,
        "prompt_title": meta.get("title"),
        "thesis_summary": meta.get("thesis_summary"),
        "json_schema": meta.get("json_schema"),
        "post_processing": meta.get("post_processing"),
        "model_provider": experiment_data.get("model_provider", "gemini"),
        "model_name": settings.GEMINI_MODEL_NAME,
        "n_frames": n_frames,
        "generation_config": _gemini_generation_config(),
        "env_snapshot": {
            "GEMINI_TEMPERATURE": settings.GEMINI_TEMPERATURE,
            "GEMINI_TOP_P": settings.GEMINI_TOP_P,
            "GEMINI_MAX_OUTPUT_TOKENS": settings.GEMINI_MAX_OUTPUT_TOKENS,
            "GEMINI_MODEL_NAME": settings.GEMINI_MODEL_NAME,
            "GEMINI_SAFETY_MODE": settings.GEMINI_SAFETY_MODE,
        },
        "prompt_text": build_gemini_prompt(n_frames) if prompt_version == PROMPT_VERSION else None,
        "catalog": meta,
        "note": (
            "Corrida anterior sin snapshot ai_documentation; "
            "metadatos inferidos por prompt_version."
        ),
    }
