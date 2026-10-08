"""Dominio Lotes / Variantes / Corridas de IA.

- `batches`: experimento/lote (p. ej. baseline, n3_lot_01, Lote 3, Lote 4, y los
  22 históricos). Clave natural: `experiment_id`.
- `batch_variants`: variantes derivadas (re-análisis de fallos, ventanas ópticas
  como la variante 97.33%). Una variante puede ser la activa para evaluación.
- `ai_runs`: cada corrida concreta sobre un lote (clave natural `run_uid`, p. ej.
  `n3_lot_01_20260528_211803_b49fc7`). Un lote puede tener varias corridas.
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    String, Text, Integer, SmallInteger, Boolean, Numeric, DateTime,
    ForeignKey, UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models._common import TimestampMixin, utcnow


class Batch(Base):
    __tablename__ = "batches"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    experiment_id: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    lot_number: Mapped[int | None] = mapped_column(SmallInteger)
    batch_type: Mapped[str | None] = mapped_column(String(50))
    display_name: Mapped[str] = mapped_column(String(200), nullable=False)
    n_frames: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    model_provider: Mapped[str] = mapped_column(String(50), nullable=False)
    model_name: Mapped[str | None] = mapped_column(String(200))
    prompt_version: Mapped[str | None] = mapped_column(String(100))
    taxonomy_version: Mapped[str | None] = mapped_column(
        String(50), default="v2_incidentes_4clases"
    )
    selection_strategy: Mapped[str | None] = mapped_column(String(200))
    total_items: Mapped[int | None] = mapped_column(SmallInteger)
    accuracy_pct: Mapped[float | None] = mapped_column(Numeric(5, 2))
    # imported | completed | running | ...
    status: Mapped[str] = mapped_column(String(20), default="imported", nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    imported_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )
    summary_json: Mapped[dict | None] = mapped_column(JSONB)
    metadata_json: Mapped[dict | None] = mapped_column(JSONB)

    variants: Mapped[list["BatchVariant"]] = relationship(back_populates="batch")
    runs: Mapped[list["AiRun"]] = relationship(back_populates="batch")


class BatchVariant(Base):
    __tablename__ = "batch_variants"
    __table_args__ = (
        UniqueConstraint("batch_id", "variant_id", name="uq_batch_variant"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    batch_id: Mapped[int] = mapped_column(ForeignKey("batches.id"), nullable=False)
    variant_id: Mapped[str] = mapped_column(String(100), nullable=False)
    selection_strategy: Mapped[str] = mapped_column(String(200), nullable=False)
    baseline_accuracy: Mapped[float] = mapped_column(Numeric(5, 2), nullable=False)
    variant_accuracy: Mapped[float] = mapped_column(Numeric(5, 2), nullable=False)
    recovered: Mapped[int] = mapped_column(SmallInteger, default=0, nullable=False)
    regressed: Mapped[int] = mapped_column(SmallInteger, default=0, nullable=False)
    unchanged_fail: Mapped[int] = mapped_column(SmallInteger, default=0, nullable=False)
    reanalyzed_count: Mapped[int] = mapped_column(SmallInteger, default=0, nullable=False)
    is_active_for_eval: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )

    batch: Mapped["Batch"] = relationship(back_populates="variants")


class AiRun(Base, TimestampMixin):
    __tablename__ = "ai_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    batch_id: Mapped[int] = mapped_column(ForeignKey("batches.id"), nullable=False)
    run_uid: Mapped[str] = mapped_column(String(150), unique=True, nullable=False)
    model_provider: Mapped[str | None] = mapped_column(String(50))
    model_name: Mapped[str | None] = mapped_column(String(200))
    n_frames: Mapped[int | None] = mapped_column(SmallInteger)
    prompt_version: Mapped[str | None] = mapped_column(String(100))

    total_items: Mapped[int | None] = mapped_column(SmallInteger)
    succeeded: Mapped[int | None] = mapped_column(SmallInteger)
    failed: Mapped[int | None] = mapped_column(SmallInteger)
    correct: Mapped[int | None] = mapped_column(SmallInteger)
    incorrect: Mapped[int | None] = mapped_column(SmallInteger)
    accuracy_pct: Mapped[float | None] = mapped_column(Numeric(5, 2))
    avg_processing_time_sec: Mapped[float | None] = mapped_column(Numeric(8, 3))

    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    source_path: Mapped[str | None] = mapped_column(Text)
    summary_json: Mapped[dict | None] = mapped_column(JSONB)

    batch: Mapped["Batch"] = relationship(back_populates="runs")
