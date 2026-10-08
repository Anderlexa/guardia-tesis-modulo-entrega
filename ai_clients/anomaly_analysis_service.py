"""Servicio de analisis semantico del collage.

Encadena las piezas en un único punto de entrada, agnóstico al
proveedor de IA:

    PipelineResultSchema
        -> analyze_collage_with_active_provider(pipeline_result)
              (selecciona Gemini o VLM local según ACTIVE_MODEL_PROVIDER
               y construye el prompt internamente)
        -> extract_json_from_model_response(raw_text)
        -> normalize_anomaly_output(parsed_json, clip_id=...)
        -> dict (contrato JSON oficial)

Responsabilidades exclusivas
----------------------------
1. Tomar un ``PipelineResultSchema`` ya validado por el pipeline visual.
2. Delegar la llamada al modelo en ``local_adapter``: este modulo NO
   conoce si el proveedor es remoto o local. Esto preserva la regla de
   arquitectura "el backend no sabe quién es el modelo".
3. Parsear y normalizar la salida.
4. Mantener trazabilidad: ``clip_id`` se propaga al cliente activo
   (``gemini_raw/`` u ``ollama_raw/``) y al normalizador
   (``gemini_json/``), todo alineado con
   ``pipeline_metadata/<clip_id>.json``.
5. Medir tiempo total (``timed``).
6. Mapear excepciones del dominio a un contrato conceptual de error
   listo para ``backend/services.py``, sin generar respuestas HTTP.

NO hace selección de frames, NO arma collage, NO construye prompt, NO
toca FastAPI ni HTML.
"""

from __future__ import annotations

from time import perf_counter
from typing import Any

from config import constants, settings
from core.runtime_context import InferenceRuntimeContext
from core import (
    ConfigurationError,
    GeminiRequestError,
    GuardiaTICError,
    InvalidJSONOutputError,
    LocalVLMRequestError,
    PipelineResultSchema,
    get_logger,
)
from core.exceptions import (
    ClipReadError,
    CollageBuildError,
    FrameSelectionError,
)
from core.prompts import PROMPT_VERSION, PROMPT_VERSION_OLLAMA, PROMPT_VERSION_VLLM
from core.utils import timed

from .json_normalizer import normalize_anomaly_output
from .local_adapter import analyze_collage_with_active_provider
from .response_parser import extract_json_from_model_response


_logger = get_logger(__name__)


def _prompt_version_for_runtime(runtime: InferenceRuntimeContext) -> str:
    if runtime.prompt_version:
        return runtime.prompt_version
    if runtime.provider != "local":
        return PROMPT_VERSION
    if runtime.is_vllm():
        return PROMPT_VERSION_VLLM
    return PROMPT_VERSION_OLLAMA


# ---------------------------------------------------------------------------
# Mapeo conceptual de errores -> estados del sistema
# ---------------------------------------------------------------------------
#
# Esta tabla es la fuente de verdad que ``backend/services.py`` (Fase 4A)
# debe consumir para traducir excepciones de dominio a respuestas HTTP /
# estados de UI. Aquí NO se generan respuestas HTTP: solo se documenta y
# expone el contrato conceptual.

DOMAIN_ERROR_MAP: dict[type[GuardiaTICError], dict[str, str]] = {
    ClipReadError: {
        "ui_state": constants.UI_ERROR,
        "message": "no se pudo leer el clip de video",
        "code": "clip_read_error",
    },
    FrameSelectionError: {
        "ui_state": constants.UI_ERROR,
        "message": "no se pudieron seleccionar suficientes frames significativos",
        "code": "frame_selection_error",
    },
    CollageBuildError: {
        "ui_state": constants.UI_ERROR,
        "message": "no se pudo construir el collage",
        "code": "collage_build_error",
    },
    GeminiRequestError: {
        "ui_state": constants.UI_ERROR,
        "message": "error al consultar el modelo IA remoto",
        "code": "gemini_request_error",
    },
    LocalVLMRequestError: {
        "ui_state": constants.UI_ERROR,
        "message": "error al consultar el modelo IA local",
        "code": "local_vlm_request_error",
    },
    ConfigurationError: {
        "ui_state": constants.UI_ERROR,
        "message": "configuración del proveedor de IA inválida",
        "code": "configuration_error",
    },
    InvalidJSONOutputError: {
        "ui_state": constants.UI_ERROR,
        "message": "el modelo devolvió una respuesta inválida",
        "code": "invalid_json_output",
    },
}
"""Mapeo público de errores de dominio del sistema.

Incluye errores del pipeline visual (``ClipReadError``,
``FrameSelectionError``, ``CollageBuildError``), errores del modelo
(``GeminiRequestError``, ``LocalVLMRequestError``,
``InvalidJSONOutputError``) y configuración inválida
(``ConfigurationError``). ``backend/services.py`` lo consume vía
``map_domain_error`` para servir mensajes claros al operador en la HMI.
"""


def map_domain_error(exc: BaseException) -> dict[str, str]:
    """Traduce una excepción del dominio al contrato conceptual de error.

    Cubre todos los ``GuardiaTICError`` declarados en ``core/exceptions``:
    pipeline visual (clip, selección, collage) y modelo IA (request,
    JSON inválido). Cualquier excepción no contemplada cae al genérico
    ``unexpected_error`` con ``detail`` informativo para los logs y para
    el panel técnico de la HMI.
    """
    for exc_type, payload in DOMAIN_ERROR_MAP.items():
        if isinstance(exc, exc_type):
            out = {**payload, "detail": str(exc)}
            if isinstance(exc, GeminiRequestError):
                low = str(exc).lower()
                if "429" in low or "quota" in low or "rate limit" in low:
                    out["code"] = "gemini_quota_exceeded"
                    out["message"] = (
                        "Cuota o límite de Gemini agotado (HTTP 429). "
                        "Revisa plan/facturación en Google AI Studio y reanuda el lote después."
                    )
            return out

    if isinstance(exc, GuardiaTICError):
        return {
            "ui_state": constants.UI_ERROR,
            "message": "error del sistema",
            "code": "guardia_tic_error",
            "detail": str(exc),
        }

    detail = f"{type(exc).__name__}: {exc}"
    message = "error inesperado"
    if isinstance(exc, NameError):
        message = "error interno de postproceso (catálogo)"
    elif isinstance(exc, InvalidJSONOutputError):
        message = "salida JSON inválida del modelo"
    return {
        "ui_state": constants.UI_ERROR,
        "message": message,
        "code": "unexpected_error",
        "detail": detail,
    }


def analyze_visual_representation(
    pipeline_result: PipelineResultSchema,
    *,
    persist: bool = True,
    return_timings: bool = False,
    runtime: InferenceRuntimeContext | None = None,
) -> dict[str, Any] | tuple[dict[str, Any], dict[str, float]]:
    """Ejecuta el flujo IA end-to-end sobre un resultado de pipeline.

    El proveedor (Gemini remoto o VLM local) se selecciona en
    ``ai_clients.local_adapter`` según ``settings.ACTIVE_MODEL_PROVIDER``.
    Esta función NO conoce esa decisión; solo orquesta llamada,
    parseo y normalización.

    Args:
        pipeline_result: salida validada de
            ``video_pipeline.run_visual_representation_pipeline``.
        persist: si es ``True`` (default), el cliente subyacente guarda
            la respuesta cruda en su carpeta correspondiente
            (``gemini_raw/`` o ``ollama_raw/``) y el normalizador guarda
            el JSON validado en ``gemini_json/``. ``False`` deja el run
            efímero (dry-runs, tests).

    Returns:
        Diccionario con el contrato JSON oficial (``AnomalyOutputSchema``).

    Raises:
        ConfigurationError: ``ACTIVE_MODEL_PROVIDER`` no es válido.
        GeminiRequestError: la llamada al modelo remoto falló.
        LocalVLMRequestError: la llamada al modelo local falló.
        InvalidJSONOutputError: la salida del modelo no se pudo parsear
            o no cumplió el contrato JSON oficial.
    """
    if not isinstance(pipeline_result, PipelineResultSchema):
        raise GuardiaTICError(
            "analyze_visual_representation requiere un PipelineResultSchema, "
            f"recibido: {type(pipeline_result).__name__}"
        )

    clip_id = pipeline_result.clip_id
    n_frames = pipeline_result.n_requested
    ctx = runtime or InferenceRuntimeContext.from_settings()

    _logger.info(
        "Iniciando análisis IA: clip_id=%s n=%d provider=%s prompt_version=%s persist=%s",
        clip_id, n_frames,
        ctx.provider,
        _prompt_version_for_runtime(ctx),
        persist,
    )

    ai_timings: dict[str, float] = {}

    with timed("ai_analysis", _logger) as elapsed:
        start = perf_counter()
        raw_text = analyze_collage_with_active_provider(
            pipeline_result,
            persist=persist,
            runtime=ctx,
        )
        ai_timings["ai_model_request_response_sec"] = perf_counter() - start

        start = perf_counter()
        parsed_json = extract_json_from_model_response(raw_text)
        ai_timings["ai_parse_json_sec"] = perf_counter() - start

        start = perf_counter()
        normalized = normalize_anomaly_output(
            parsed_json,
            clip_id=clip_id,
            persist=persist,
            n_frames=n_frames,
        )
        ai_timings["ai_normalize_json_sec"] = perf_counter() - start

    ai_timings["ai_analysis_total_sec"] = float(elapsed.elapsed)

    _logger.info(
        "Análisis IA finalizado: clip_id=%s provider=%s elapsed=%.3fs category=%s trigger=%d",
        clip_id, ctx.provider, float(elapsed.elapsed),
        normalized["category"], normalized["trigger_frame_index"],
    )
    if return_timings:
        return normalized, ai_timings
    return normalized
