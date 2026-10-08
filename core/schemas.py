"""Esquemas Pydantic del sistema guardia_tic.

Define los contratos internos compartidos por:
- `video_pipeline/` (resultado del pipeline visual);
- `ai_clients/` (salida normalizada del modelo);
- `backend/` (serialización a la HMI).

Los nombres de campo de ``AnomalyOutputSchema`` coinciden 1:1 con las
claves canónicas declaradas en ``config/constants.py``. Cualquier cambio
aquí impacta el contrato observable del sistema y debe revisarse contra
``ARCHITECTURE_GUIDE.md`` §5.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, model_validator

from config import settings


class SelectedFrameSchema(BaseModel):
    """Información de un único fotograma seleccionado del clip."""

    model_config = ConfigDict(extra="forbid")

    frame_index: int = Field(..., ge=0, description="Índice del frame en el clip original.")
    timestamp_sec: float = Field(..., ge=0.0, description="Marca temporal del frame en segundos.")
    motion_score: float = Field(..., ge=0.0, description="Score de movimiento asociado al frame.")
    image_path: str = Field(..., min_length=1, description="Ruta absoluta del frame guardado en disco.")


class PipelineResultSchema(BaseModel):
    """Resultado completo del pipeline visual (clip → collage)."""

    model_config = ConfigDict(extra="forbid")

    clip_id: str = Field(..., min_length=1)
    n_requested: int
    selected_indices: list[int] = Field(..., min_length=1)
    selected_timestamps_sec: list[float] = Field(..., min_length=1)
    motion_scores: list[float] = Field(..., min_length=1)
    fallback_used: bool
    collage_path: str = Field(..., min_length=1)
    metadata_path: str = Field(..., min_length=1)

    @model_validator(mode="after")
    def _check_consistency(self) -> "PipelineResultSchema":
        if self.n_requested not in settings.SUPPORTED_N:
            raise ValueError(
                f"n_requested={self.n_requested} no está en SUPPORTED_N={settings.SUPPORTED_N}"
            )

        expected = self.n_requested
        if len(self.selected_indices) != expected:
            raise ValueError(
                f"selected_indices debe tener longitud {expected}, recibido {len(self.selected_indices)}"
            )
        if len(self.selected_timestamps_sec) != expected:
            raise ValueError(
                f"selected_timestamps_sec debe tener longitud {expected}, "
                f"recibido {len(self.selected_timestamps_sec)}"
            )
        if len(self.motion_scores) != expected:
            raise ValueError(
                f"motion_scores debe tener longitud {expected}, recibido {len(self.motion_scores)}"
            )

        if any(a >= b for a, b in zip(self.selected_indices, self.selected_indices[1:])):
            raise ValueError("selected_indices debe estar estrictamente en orden cronológico")

        return self


class AnomalyOutputSchema(BaseModel):
    """Salida final normalizada del modelo (contrato JSON oficial)."""

    model_config = ConfigDict(extra="forbid")

    category: str = Field(..., min_length=1, description="Etiqueta española del catálogo cerrado.")
    category_slug: str = Field(..., min_length=1)
    categoria_probable: str = Field(..., min_length=1)
    categoria_normalizada: str = Field(..., min_length=1)
    confianza: float = Field(..., ge=0.0, le=1.0)
    justificacion_breve: str = Field(..., min_length=1)
    normalization_corrected: bool = False
    normalization_reason: str | None = None
    trigger_frame_index: int = Field(..., ge=1)
    before: str = Field(..., min_length=1)
    during: str = Field(..., min_length=1)
    after: str = Field(..., min_length=1)
    evidences: list[str] = Field(..., min_length=1)
    evidencias_clave: list[str] = Field(..., min_length=1)
    senales: dict[str, bool] | None = Field(
        default=None,
        description="Señales compactas v5.1 (trazabilidad batch local).",
    )
    punt: list[int] | None = Field(
        default=None,
        description="Puntuación por clase [d,i,a,p,r] (trazabilidad).",
    )

    @model_validator(mode="after")
    def _strip_evidences(self) -> "AnomalyOutputSchema":
        cleaned: list[str] = [item.strip() for item in self.evidences if item and item.strip()]
        if not cleaned:
            raise ValueError("evidences no puede estar vacía después de limpiar")
        self.evidences = cleaned
        self.evidencias_clave = cleaned
        return self
