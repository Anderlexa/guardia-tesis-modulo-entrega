"""Dominio Inferencia IA.

- `ai_results`: resultado del modelo por (video, lote, variante, corrida).
- `narratives`: narrativa antes/durante/después asociada al resultado.
- `evidences`: evidencias/eventos detectados (lista ordenada).

Campos de salida flexibles del modelo (señales, puntuaciones) van en JSONB.
Lo estable y consultable (categoría, confianza, match) es relacional.
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    String, Text, Integer, SmallInteger, Boolean, Numeric, DateTime,
    ForeignKey, UniqueConstraint, CheckConstraint, Index,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


class AiResult(Base):
    __tablename__ = "ai_results"
    __table_args__ = (
        UniqueConstraint("video_id", "batch_id", "batch_variant_id", "ai_run_id",
                         name="uq_video_batch_variant_run"),
        CheckConstraint("confianza >= 0 AND confianza <= 1", name="ck_confianza_range"),
        Index("ix_ai_results_batch_video", "batch_id", "video_id"),
        Index("ix_ai_results_clip", "clip_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    video_id: Mapped[int] = mapped_column(ForeignKey("videos.id"), nullable=False)
    batch_id: Mapped[int] = mapped_column(ForeignKey("batches.id"), nullable=False)
    batch_variant_id: Mapped[int | None] = mapped_column(ForeignKey("batch_variants.id"))
    ai_run_id: Mapped[int | None] = mapped_column(ForeignKey("ai_runs.id"))
    processing_run_id: Mapped[int | None] = mapped_column(ForeignKey("processing_runs.id"))

    index_in_batch: Mapped[int | None] = mapped_column(SmallInteger)
    clip_id: Mapped[str] = mapped_column(String(200), nullable=False)
    collage_url: Mapped[str | None] = mapped_column(String(500))
    video_url: Mapped[str | None] = mapped_column(String(500))

    # Verdad de terreno (snapshot al momento de la corrida)
    ground_truth_category: Mapped[str | None] = mapped_column(String(100))

    # Predicción del modelo
    predicted_category_raw: Mapped[str | None] = mapped_column(Text)
    categoria_normalizada: Mapped[str] = mapped_column(String(100), nullable=False)
    # nullable: algunos lotes legacy (p. ej. baseline) no registran confianza.
    confianza: Mapped[float | None] = mapped_column(Numeric(4, 3))
    justificacion_breve: Mapped[str | None] = mapped_column(Text)
    trigger_frame_index: Mapped[int | None] = mapped_column(SmallInteger)

    # Señales y puntuaciones (flexibles)
    senales_json: Mapped[dict | None] = mapped_column(JSONB)
    punt_json: Mapped[dict | None] = mapped_column(JSONB)

    # Concordancia / normalización
    category_match_canonical: Mapped[bool] = mapped_column(Boolean, nullable=False)
    normalization_corrected: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    normalization_reason: Mapped[str | None] = mapped_column(String(100))

    # Tiempos
    processing_time_sec: Mapped[float | None] = mapped_column(Numeric(10, 4))
    visual_pipeline_sec: Mapped[float | None] = mapped_column(Numeric(10, 4))
    ai_analysis_sec: Mapped[float | None] = mapped_column(Numeric(10, 4))

    # Trazabilidad
    selection_strategy: Mapped[str | None] = mapped_column(String(200))
    reanalysis_of_clip_id: Mapped[str | None] = mapped_column(String(200))
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    success: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    error_message: Mapped[str | None] = mapped_column(Text)

    narrative: Mapped["Narrative"] = relationship(
        back_populates="ai_result", uselist=False, cascade="all, delete-orphan"
    )
    evidences: Mapped[list["Evidence"]] = relationship(
        back_populates="ai_result", order_by="Evidence.position",
        cascade="all, delete-orphan",
    )


class Narrative(Base):
    __tablename__ = "narratives"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ai_result_id: Mapped[int] = mapped_column(
        ForeignKey("ai_results.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    narrative_before: Mapped[str | None] = mapped_column(Text)
    narrative_during: Mapped[str | None] = mapped_column(Text)
    narrative_after: Mapped[str | None] = mapped_column(Text)

    ai_result: Mapped["AiResult"] = relationship(back_populates="narrative")


class Evidence(Base):
    __tablename__ = "evidences"
    __table_args__ = (
        UniqueConstraint("ai_result_id", "position", name="uq_evidence_position"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ai_result_id: Mapped[int] = mapped_column(
        ForeignKey("ai_results.id", ondelete="CASCADE"), nullable=False
    )
    position: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    frame_ref: Mapped[str | None] = mapped_column(String(10))
    description: Mapped[str] = mapped_column(Text, nullable=False)

    ai_result: Mapped["AiResult"] = relationship(back_populates="evidences")
