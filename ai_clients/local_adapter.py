"""Adaptador de selección de proveedor de IA.

Un unico punto de entrada para que el servicio de analisis
``anomaly_analysis_service.analyze_visual_representation``) elija entre
Gemini remoto y Ollama local **sin acoplarse a ningún proveedor**.

Responsabilidades EXCLUSIVAS de este módulo:
1. Leer ``settings.ACTIVE_MODEL_PROVIDER``.
2. Construir el prompt (delegando en ``core.prompts.build_gemini_prompt``).
3. Para el proveedor local, derivar el JSON Schema desde
   ``AnomalyOutputSchema`` y pasarlo como *structured output*.
4. Delegar la llamada al cliente correspondiente.
5. Devolver el texto crudo (idéntica forma para ambos proveedores).

Lo que NO hace:
- NO parsea ni valida JSON (eso vive en ``response_parser`` +
  ``json_normalizer``).
- NO toca FastAPI, ni la HMI, ni el pipeline visual.
- NO duplica la construcción del prompt.
"""

from __future__ import annotations

from typing import Any

from config import settings
from core import ConfigurationError, PipelineResultSchema, get_logger
from core.runtime_context import InferenceRuntimeContext
from core.prompts import (
    build_gemini_prompt,
    build_ollama_prompt,
    build_ollama_unified_prompt,
    build_vllm_prompt,
)
from core.schemas import AnomalyOutputSchema

from .gemini_client import analyze_collage_with_gemini
from .ollama_client import analyze_collage_with_ollama
from .vllm_client import analyze_collage_with_vllm
from .ollama_schemas import (
    build_ollama_anomaly_schema,
    build_ollama_classify_schema,
    build_ollama_interpret_schema,
)
from .ollama_two_stage import analyze_collage_ollama_two_stage


__all__ = [
    "ConfigurationError",
    "PROVIDER_GEMINI",
    "PROVIDER_LOCAL",
    "analyze_collage_with_active_provider",
    "build_default_anomaly_schema",
    "build_ollama_anomaly_schema",
    "build_ollama_classify_schema",
    "build_ollama_interpret_schema",
]
"""Re-export explícito.

``ConfigurationError`` vive ahora en ``core.exceptions`` (canon del
dominio); se re-exporta desde aquí para no romper imports históricos del
estilo ``from ai_clients.local_adapter import ConfigurationError``.
"""


_logger = get_logger(__name__)


# Identificadores válidos del proveedor activo. Documentado en
# ``docs/api_contract.md`` y en ``config/settings.py``.
PROVIDER_GEMINI: str = "gemini"
PROVIDER_LOCAL:  str = "local"
_VALID_PROVIDERS: frozenset[str] = frozenset({PROVIDER_GEMINI, PROVIDER_LOCAL})


# ---------------------------------------------------------------------------
# JSON Schema reusable para structured outputs
# ---------------------------------------------------------------------------

def build_default_anomaly_schema() -> dict[str, Any]:
    """Schema Pydantic completo (referencia / tests)."""
    return AnomalyOutputSchema.model_json_schema()


# ---------------------------------------------------------------------------
# API pública: selector de proveedor
# ---------------------------------------------------------------------------

def analyze_collage_with_active_provider(
    pipeline_result: PipelineResultSchema,
    *,
    persist: bool = True,
    runtime: InferenceRuntimeContext | None = None,
) -> str:
    """Invoca al proveedor activo y devuelve el texto crudo del modelo.

    Args:
        pipeline_result: salida validada del pipeline visual. Aporta
            ``clip_id``, ``n_requested`` y ``collage_path``.
        persist: si es ``True`` (default), el cliente subyacente guarda
            la respuesta cruda en su carpeta correspondiente
            (``gemini_raw/`` u ``ollama_raw/``). En ``False`` el run es
            efímero.

    Returns:
        Respuesta cruda del modelo como ``str``. Idéntica forma para
        ambos proveedores; el parser central la procesa después.

    Raises:
        ConfigurationError: si ``settings.ACTIVE_MODEL_PROVIDER`` no es
            ``"gemini"`` ni ``"local"``.
        GeminiRequestError | LocalVLMRequestError: propagadas desde el
            cliente correspondiente.
    """
    ctx = runtime or InferenceRuntimeContext.from_settings()
    provider = ctx.provider
    if provider not in _VALID_PROVIDERS:
        raise ConfigurationError(
            "Proveedor inválido en runtime: "
            f"{provider!r}. "
            f"Valores permitidos: {sorted(_VALID_PROVIDERS)}"
        )

    clip_id = pipeline_result.clip_id
    n_frames = pipeline_result.n_requested
    collage_path = pipeline_result.collage_path
    if provider == PROVIDER_LOCAL:
        backend = (ctx.local_inference_backend or "vllm").strip().lower()
        if backend == "vllm":
            prompt_text = build_vllm_prompt(
                n_frames=n_frames,
                addendum_version=int(settings.VLLM_ADDENDUM_VERSION),
            )
        elif ctx.uses_ollama_unified():
            prompt_text = build_ollama_unified_prompt(n_frames=n_frames)
        else:
            prompt_text = build_ollama_prompt(n_frames=n_frames)
    else:
        prompt_text = build_gemini_prompt(n_frames=n_frames)

    _logger.info(
        "Adaptador IA: provider=%s clip_id=%s n=%d persist=%s",
        provider, clip_id, n_frames, persist,
    )

    if provider == PROVIDER_GEMINI:
        return analyze_collage_with_gemini(
            collage_path=collage_path,
            prompt_text=prompt_text,
            clip_id=clip_id,
            persist=persist,
        )

    # provider == PROVIDER_LOCAL
    backend = (ctx.local_inference_backend or "vllm").strip().lower()
    if backend == "vllm":
        return analyze_collage_with_vllm(
            collage_path=collage_path,
            prompt_text=prompt_text,
            clip_id=clip_id,
            persist=persist,
        )

    if ctx.uses_ollama_two_stage():
        return analyze_collage_ollama_two_stage(
            collage_path,
            n_frames=n_frames,
            clip_id=clip_id,
            persist=persist,
        )

    return analyze_collage_with_ollama(
        collage_path=collage_path,
        prompt_text=prompt_text,
        clip_id=clip_id,
        persist=persist,
        schema_json=build_ollama_anomaly_schema(),
        use_ollama_json_mode=True,
    )
