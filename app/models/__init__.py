"""Modelos ORM del proyecto unificado, agrupados por dominio.

Importar este paquete registra todas las tablas en `Base.metadata`.

Dominios:
- origin:     trazabilidad de importaciones y auditoría.
- batch:      lotes/experimentos, variantes y corridas de IA.
- media:      videos, archivos físicos, runs del pipeline y artefactos.
- ai:         resultados del modelo, narrativas y evidencias.
- evaluation: evaluadores, asignaciones, calificaciones y progreso.
"""
from app.db.base import Base

from app.models.origin import ImportJob, ImportJobItem, AuditLog
from app.models.batch import Batch, BatchVariant, AiRun
from app.models.media import (
    Video, VideoFile, ProcessingRun, SelectedFrame, ProcessingArtifact, MotionTimeline,
)
from app.models.ai import AiResult, Narrative, Evidence
from app.models.evaluation import (
    EvaluatorGroup, Evaluator, VideoAssignment, SemanticRating, ProgressTracking,
)

__all__ = [
    "Base",
    "ImportJob", "ImportJobItem", "AuditLog",
    "Batch", "BatchVariant", "AiRun",
    "Video", "VideoFile", "ProcessingRun", "SelectedFrame",
    "ProcessingArtifact", "MotionTimeline",
    "AiResult", "Narrative", "Evidence",
    "EvaluatorGroup", "Evaluator", "VideoAssignment",
    "SemanticRating", "ProgressTracking",
]
