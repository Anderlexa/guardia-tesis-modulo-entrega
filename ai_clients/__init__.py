"""Clientes y utilidades de IA generativa del sistema guardia_tic.

Reexporta los símbolos públicos de los clientes (Gemini remoto y VLM
local Ollama) y del adaptador de proveedor activo, para que las capas
superiores los importen de forma estable.

Capas:
- ``gemini_client``       → proveedor remoto, devuelve texto crudo.
- ``ollama_client``       → proveedor local (Ollama), devuelve texto crudo.
- ``local_adapter``       → selecciona proveedor según ``settings.ACTIVE_MODEL_PROVIDER``.
- ``response_parser``     → extrae JSON desde texto crudo (compartido).
- ``json_normalizer``     → valida contra ``AnomalyOutputSchema``.
- ``anomaly_analysis_service`` → servicio end-to-end + ``map_domain_error``.

Estos módulos NO conocen el pipeline visual, NO conocen FastAPI y NO
conocen la HMI. El contrato JSON oficial es el mismo para ambos
proveedores, así que el resto del sistema no necesita saber cuál está
activo.
"""

from .anomaly_analysis_service import (
    DOMAIN_ERROR_MAP,
    analyze_visual_representation,
    map_domain_error,
)
from .gemini_client import analyze_collage_with_gemini
from .json_normalizer import normalize_anomaly_output
from .local_adapter import (
    ConfigurationError,
    analyze_collage_with_active_provider,
    build_default_anomaly_schema,
)
from .ollama_client import (
    LocalVLMRequestError,
    analyze_collage_with_ollama,
    get_ollama_status,
    list_ollama_models,
    ping_ollama,
    probe_ollama_text,
)
from .response_parser import extract_json_from_model_response

__all__ = [
    "ConfigurationError",
    "DOMAIN_ERROR_MAP",
    "LocalVLMRequestError",
    "analyze_collage_with_active_provider",
    "analyze_collage_with_gemini",
    "analyze_collage_with_ollama",
    "analyze_visual_representation",
    "build_default_anomaly_schema",
    "extract_json_from_model_response",
    "map_domain_error",
    "normalize_anomaly_output",
    "get_ollama_status",
    "list_ollama_models",
    "ping_ollama",
    "probe_ollama_text",
]
