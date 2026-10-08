"""Núcleo común reutilizable del sistema guardia_tic.

Reexporta los símbolos más usados para que las capas superiores
(`video_pipeline/`, `ai_clients/`, `backend/`) puedan importarlos como:

    from core import get_logger, ClipReadError, AnomalyOutputSchema
"""

from .exceptions import (
    ClipReadError,
    CollageBuildError,
    ConfigurationError,
    FrameSelectionError,
    GeminiRequestError,
    GuardiaTICError,
    InvalidJSONOutputError,
    LocalVLMRequestError,
)
from .logger import get_logger
from .runtime_context import InferenceRuntimeContext
from .run_record import (
    INFERENCE_RECORD_METADATA_KEY,
    INFERENCE_RECORD_SCHEMA_VERSION,
    InferenceRecordSchema,
    attach_inference_record_to_metadata,
    build_inference_record,
    load_inference_record,
)
from .schemas import (
    AnomalyOutputSchema,
    PipelineResultSchema,
    SelectedFrameSchema,
)

__all__ = [
    "InferenceRuntimeContext",
    "INFERENCE_RECORD_METADATA_KEY",
    "INFERENCE_RECORD_SCHEMA_VERSION",
    "InferenceRecordSchema",
    "AnomalyOutputSchema",
    "ClipReadError",
    "CollageBuildError",
    "ConfigurationError",
    "FrameSelectionError",
    "GeminiRequestError",
    "GuardiaTICError",
    "InvalidJSONOutputError",
    "LocalVLMRequestError",
    "PipelineResultSchema",
    "SelectedFrameSchema",
    "attach_inference_record_to_metadata",
    "build_inference_record",
    "get_logger",
    "load_inference_record",
]
