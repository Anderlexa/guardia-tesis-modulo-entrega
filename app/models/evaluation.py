"""Dominio Evaluación humana (consolida la base `guardia_tic_eval`).

- `evaluator_groups` / `evaluators`: estructura de evaluadores por grupo.
- `video_assignments`: asignación determinista evaluador↔(video, lote).
- `semantic_ratings`: calificación semántica confirmada por el evaluador.
- `progress_tracking`: progreso por evaluador.

Mantiene compatibilidad de esquema con la app del puerto 8100 para una
migración sin pérdida.
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    String, Text, Integer, SmallInteger, Boolean, DateTime,
    ForeignKey, UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models._common import utcnow


class EvaluatorGroup(Base):
    __tablename__ = "evaluator_groups"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    group_number: Mapped[int] = mapped_column(SmallInteger, unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )

    evaluators: Mapped[list["Evaluator"]] = relationship(back_populates="group")


class Evaluator(Base):
    __tablename__ = "evaluators"
    __table_args__ = (
        UniqueConstraint("group_id", "position_in_group", name="uq_group_position"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    group_id: Mapped[int] = mapped_column(ForeignKey("evaluator_groups.id"), nullable=False)
    evaluator_code: Mapped[str] = mapped_column(String(50), unique=True, nullable=False)
    display_name: Mapped[str | None] = mapped_column(String(200))
    email: Mapped[str | None] = mapped_column(String(200))
    position_in_group: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )

    group: Mapped["EvaluatorGroup"] = relationship(back_populates="evaluators")
    assignments: Mapped[list["VideoAssignment"]] = relationship(back_populates="evaluator")
    ratings: Mapped[list["SemanticRating"]] = relationship(back_populates="evaluator")
    progress: Mapped["ProgressTracking"] = relationship(
        back_populates="evaluator", uselist=False
    )


class VideoAssignment(Base):
    __tablename__ = "video_assignments"
    __table_args__ = (
        UniqueConstraint("evaluator_id", "video_id", "batch_id",
                         name="uq_evaluator_video_batch"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    evaluator_id: Mapped[int] = mapped_column(ForeignKey("evaluators.id"), nullable=False)
    video_id: Mapped[int] = mapped_column(ForeignKey("videos.id"), nullable=False)
    batch_id: Mapped[int] = mapped_column(ForeignKey("batches.id"), nullable=False)
    assignment_order: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )

    evaluator: Mapped["Evaluator"] = relationship(back_populates="assignments")
    rating: Mapped["SemanticRating"] = relationship(back_populates="assignment", uselist=False)


class SemanticRating(Base):
    __tablename__ = "semantic_ratings"
    __table_args__ = (
        UniqueConstraint("evaluator_id", "video_id", "batch_id",
                         name="uq_rating_evaluator_video_batch"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    assignment_id: Mapped[int] = mapped_column(
        ForeignKey("video_assignments.id"), unique=True, nullable=False
    )
    evaluator_id: Mapped[int] = mapped_column(ForeignKey("evaluators.id"), nullable=False)
    video_id: Mapped[int] = mapped_column(ForeignKey("videos.id"), nullable=False)
    batch_id: Mapped[int] = mapped_column(ForeignKey("batches.id"), nullable=False)

    rating_category: Mapped[str | None] = mapped_column(String(100))
    agrees_with_ai: Mapped[bool | None] = mapped_column(Boolean)
    confidence_level: Mapped[int | None] = mapped_column(SmallInteger)
    notes: Mapped[str | None] = mapped_column(Text)

    # pending | in_progress | confirmed
    status: Mapped[str] = mapped_column(String(20), default="pending", nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    is_locked: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    locked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    assignment: Mapped["VideoAssignment"] = relationship(back_populates="rating")
    evaluator: Mapped["Evaluator"] = relationship(back_populates="ratings")


class ProgressTracking(Base):
    __tablename__ = "progress_tracking"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    evaluator_id: Mapped[int] = mapped_column(
        ForeignKey("evaluators.id"), unique=True, nullable=False
    )
    total_assigned: Mapped[int] = mapped_column(SmallInteger, default=0, nullable=False)
    completed: Mapped[int] = mapped_column(SmallInteger, default=0, nullable=False)
    last_video_id: Mapped[int | None] = mapped_column(ForeignKey("videos.id"))
    last_activity: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )

    evaluator: Mapped["Evaluator"] = relationship(back_populates="progress")
