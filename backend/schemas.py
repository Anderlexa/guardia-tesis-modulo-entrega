"""Schemas Pydantic del contrato HTTP del backend guardia_tic.

Definen la forma exacta que la HMI consume desde JavaScript. Cambios en
este archivo son cambios visibles para el frontend y deben revisarse
contra ``docs/api_contract.md``.

Estos schemas NO duplican ``AnomalyOutputSchema`` (eso es contrato del
modelo de IA, vive en ``core/schemas.py``). Aquí se definen únicamente
los wrappers HTTP que envuelven ese contrato.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from config import constants


class PipelineSummary(BaseModel):
    """Subset compacto de ``pipeline_metadata`` pensado para la HMI.

    La metadata completa sigue persistida en disco y disponible vía
    ``GET /runs/{clip_id}/metadata``.
    """

    model_config = ConfigDict(extra="forbid")

    clip_id: str
    n_requested: int
    selected_indices: list[int]
    selected_timestamps_sec: list[float]
    motion_scores: list[float]
    fallback_used: bool
    selection_strategy: str
    fps: float
    frame_count: int
    duration_sec: float
    width: int
    height: int
    selected_frame_timeline: list[dict[str, Any]] | None = None
    processing_timings_sec: dict[str, float] | None = None
    motion_timeline_url: str | None = None


class ErrorPayload(BaseModel):
    """Forma del campo ``error`` cuando el run falla."""

    model_config = ConfigDict(extra="forbid")

    ui_state: str
    message: str
    code: str
    detail: str


class OperatorValidationPayload(BaseModel):
    """Estado de validación humana asociado a un run."""

    model_config = ConfigDict(extra="forbid")

    status: str = Field(
        ...,
        description=f"Uno de: {list(constants.OPERATOR_VALIDATIONS)}",
    )
    updated_at: str | None = None
    """ISO 8601 UTC de la última acción del operador."""
    action: str | None = None
    """Acción UI que originó el cambio (confirm, false_alarm, …)."""


class OperatorValidationRequest(BaseModel):
    """Cuerpo de ``PATCH /runs/{clip_id}/validation``."""

    model_config = ConfigDict(extra="forbid")

    status: str = Field(
        ...,
        description=f"Uno de: {list(constants.OPERATOR_VALIDATIONS)}",
    )
    action: str | None = Field(
        default=None,
        description="Etiqueta opcional de la acción en la HMI.",
    )
    note: str | None = Field(default=None, max_length=500)


class ProcessClipResponse(BaseModel):
    """Respuesta uniforme de ``POST /process-clip``.

    Reglas:
    - ``success=True``  → ``error=None``, ``model_output`` y
      ``pipeline_summary`` poblados.
    - ``success=False`` → ``error`` poblado; los demás campos pueden ser
      ``None`` si fallaron antes de generarse.
    """

    model_config = ConfigDict(extra="forbid")

    success: bool
    ui_state: str = Field(..., description=f"Uno de: {list(constants.UI_STATES)}")
    collage_url: str | None
    video_url: str | None
    pipeline_summary: PipelineSummary | None
    pipeline_metadata_url: str | None
    model_output: dict[str, Any] | None
    model_name: str
    model_provider: str | None
    """``"gemini"`` o ``"local"``. Refleja el proveedor activo (o el override)."""
    processing_timings_sec: dict[str, float] | None = None
    processing_time_sec: float
    operator_validation: OperatorValidationPayload | None = None
    error: ErrorPayload | None


class HealthResponse(BaseModel):
    """Respuesta de ``GET /health``."""

    model_config = ConfigDict(extra="forbid")

    status: str
    service: str
    active_model: str
    active_model_provider: str
    model_label: str
    supported_n: list[int]
    default_n: int


class RunListItem(BaseModel):
    """Elemento del listado de runs previos.

    Se usa en ``GET /runs`` para alimentar el historial de la HMI.
    """

    model_config = ConfigDict(extra="forbid")

    clip_id: str
    pipeline_metadata_url: str
    collage_url: str | None
    video_url: str | None
    n_requested: int | None
    model_provider: str | None
    """``"gemini"``, ``"local"`` o ``None`` si no hay huella en disco."""
    created_at: str | None
    """ISO 8601 derivado del mtime del JSON de metadata (UTC)."""
    category: str | None = None
    """Categoría del modelo si existe JSON normalizado."""
    experiment_id: str | None = None
    video_filename: str | None = None
    ground_truth_category: str | None = None
    category_match: bool | None = None
    operator_validation: OperatorValidationPayload | None = None


class RunListResponse(BaseModel):
    """Respuesta de ``GET /runs``."""

    model_config = ConfigDict(extra="forbid")

    runs: list[RunListItem]


class BatchStartRequest(BaseModel):
    """Cuerpo de ``POST /batch/evaluate/start`` (Gemini o IA local vía Ollama)."""

    model_config = ConfigDict(extra="forbid")

    provider: str = Field(
        default="gemini",
        description="Proveedor del lote: ``gemini`` (remoto) o ``local``.",
    )
    n: int = Field(
        default=6,
        description="Frames del collage (3, 6 o 9).",
    )
    experiment_id: str | None = Field(
        default=None,
        description="Opcional: reanudar un lote concreto (n3_lot_02). Si se omite, se crea el siguiente.",
    )
    force: bool = Field(
        default=False,
        description="Obsoleto: los lotes no se sobrescriben; se ignora.",
    )
    resume_from_filename: str | None = Field(
        default=None,
        description=(
            "Al reanudar un lote: conserva ítems anteriores a este clip en el catálogo "
            "(p. ej. Shooting001_x264.mp4) y reprocesa desde ahí."
        ),
    )
    selection_strategy: str | None = Field(
        default=None,
        description="Estrategia de selección de frames (aufm_global por defecto).",
    )


class BatchReanalyzeFailedRequest(BaseModel):
    """Cuerpo de ``POST /batch/evaluate/reanalyze-failed``."""

    model_config = ConfigDict(extra="forbid")

    experiment_id: str = Field(..., description="Lote Gemini completado (p. ej. n3_lot_02).")
    selection_strategy: str = Field(
        default="aufm_equal_windows",
        description="Estrategia para el reanálisis (ventanas iguales).",
    )
