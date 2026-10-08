"""Dominio Media / Artefactos (binarios fuera de la BD).

Los archivos pesados (videos, frames, collages, timelines) permanecen en disco.
En PostgreSQL se guardan rutas + checksum (SHA-256) + metadata para garantizar
reconciliación disco↔BD sin mover binarios.

- `videos`: clip canónico del dataset (300 clips UCF-Crime).
- `video_files`: archivo físico asociado a un video (ruta + checksum + tamaño).
- `processing_runs`: ejecución del pipeline visual por `clip_id`
  (corresponde a cada JSON de `data/processed/pipeline_metadata`).
- `selected_frames`: filas normalizadas del `selected_frame_timeline`.
- `processing_artifacts`: archivos generados (collage, frames, csv/png timeline).
- `motion_timelines`: resumen del análisis de flujo óptico por corrida.
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    String, Text, Integer, SmallInteger, Boolean, Numeric, BigInteger,
    DateTime, ForeignKey, UniqueConstraint, Index,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models._common import TimestampMixin, utcnow


class Video(Base):
    __tablename__ = "videos"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    filename: Mapped[str] = mapped_column(String(200), unique=True, nullable=False)
    filepath_relative: Mapped[str | None] = mapped_column(String(500))
    folder_name_legacy: Mapped[str | None] = mapped_column(String(100))
    ground_truth_legacy: Mapped[str | None] = mapped_column(String(100))
    ground_truth_v2: Mapped[str | None] = mapped_column(String(100))
    video_url: Mapped[str | None] = mapped_column(String(500))

    # Metadata de medio (poblada desde pipeline_metadata cuando exista)
    duration_sec: Mapped[float | None] = mapped_column(Numeric(8, 3))
    fps: Mapped[float | None] = mapped_column(Numeric(7, 3))
    width: Mapped[int | None] = mapped_column(Integer)
    height: Mapped[int | None] = mapped_column(Integer)
    frame_count: Mapped[int | None] = mapped_column(Integer)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )

    files: Mapped[list["VideoFile"]] = relationship(back_populates="video")
    processing_runs: Mapped[list["ProcessingRun"]] = relationship(back_populates="video")


class VideoFile(Base, TimestampMixin):
    __tablename__ = "video_files"
    __table_args__ = (
        UniqueConstraint("video_id", "abs_path", name="uq_video_file_path"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    video_id: Mapped[int] = mapped_column(ForeignKey("videos.id"), nullable=False)
    # canonical_mp4 | upload | transcoded ...
    role: Mapped[str] = mapped_column(String(50), default="canonical_mp4", nullable=False)
    abs_path: Mapped[str] = mapped_column(Text, nullable=False)
    rel_path: Mapped[str | None] = mapped_column(Text)
    sha256: Mapped[str | None] = mapped_column(String(64))
    size_bytes: Mapped[int | None] = mapped_column(BigInteger)
    mime_type: Mapped[str | None] = mapped_column(String(100))
    exists_on_disk: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    video: Mapped["Video"] = relationship(back_populates="files")


class ProcessingRun(Base, TimestampMixin):
    __tablename__ = "processing_runs"
    __table_args__ = (
        Index("ix_processing_runs_video", "video_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    clip_id: Mapped[str] = mapped_column(String(200), unique=True, nullable=False)
    video_id: Mapped[int | None] = mapped_column(ForeignKey("videos.id"))

    n_requested: Mapped[int | None] = mapped_column(SmallInteger)
    selection_strategy: Mapped[str | None] = mapped_column(String(200))
    fallback_used: Mapped[bool | None] = mapped_column(Boolean)

    fps: Mapped[float | None] = mapped_column(Numeric(7, 3))
    frame_count: Mapped[int | None] = mapped_column(Integer)
    duration_sec: Mapped[float | None] = mapped_column(Numeric(8, 3))
    width: Mapped[int | None] = mapped_column(Integer)
    height: Mapped[int | None] = mapped_column(Integer)

    clip_path: Mapped[str | None] = mapped_column(Text)
    collage_path: Mapped[str | None] = mapped_column(Text)
    metadata_path: Mapped[str | None] = mapped_column(Text)
    motion_timeline_csv_path: Mapped[str | None] = mapped_column(Text)
    motion_timeline_png_path: Mapped[str | None] = mapped_column(Text)

    # Arreglos de selección (flexibles -> JSONB)
    selected_indices: Mapped[list | None] = mapped_column(JSONB)
    selected_timestamps_sec: Mapped[list | None] = mapped_column(JSONB)
    motion_scores: Mapped[list | None] = mapped_column(JSONB)
    selected_deltas: Mapped[list | None] = mapped_column(JSONB)
    selected_prominences: Mapped[list | None] = mapped_column(JSONB)

    processing_time_sec: Mapped[float | None] = mapped_column(Numeric(10, 4))
    processing_timings_sec: Mapped[dict | None] = mapped_column(JSONB)
    operator_validation: Mapped[dict | None] = mapped_column(JSONB)
    batch_eval: Mapped[dict | None] = mapped_column(JSONB)

    video: Mapped["Video"] = relationship(back_populates="processing_runs")
    selected_frames: Mapped[list["SelectedFrame"]] = relationship(
        back_populates="processing_run", cascade="all, delete-orphan",
        order_by="SelectedFrame.position",
    )
    artifacts: Mapped[list["ProcessingArtifact"]] = relationship(
        back_populates="processing_run", cascade="all, delete-orphan"
    )
    motion_timeline: Mapped["MotionTimeline"] = relationship(
        back_populates="processing_run", uselist=False, cascade="all, delete-orphan"
    )


class SelectedFrame(Base):
    __tablename__ = "selected_frames"
    __table_args__ = (
        UniqueConstraint("processing_run_id", "position", name="uq_selected_frame_pos"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    processing_run_id: Mapped[int] = mapped_column(
        ForeignKey("processing_runs.id", ondelete="CASCADE"), nullable=False
    )
    position: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    frame_index: Mapped[int] = mapped_column(Integer, nullable=False)
    timestamp_sec: Mapped[float | None] = mapped_column(Numeric(8, 4))
    motion_score: Mapped[float | None] = mapped_column(Numeric(12, 8))

    processing_run: Mapped["ProcessingRun"] = relationship(back_populates="selected_frames")


class ProcessingArtifact(Base, TimestampMixin):
    __tablename__ = "processing_artifacts"
    __table_args__ = (
        UniqueConstraint("processing_run_id", "artifact_type", "position",
                         name="uq_artifact_run_type_pos"),
        Index("ix_artifacts_type", "artifact_type"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    processing_run_id: Mapped[int] = mapped_column(
        ForeignKey("processing_runs.id", ondelete="CASCADE"), nullable=False
    )
    # collage | extracted_frame | numbered_frame | metadata_json |
    # motion_timeline_csv | motion_timeline_png
    artifact_type: Mapped[str] = mapped_column(String(50), nullable=False)
    position: Mapped[int] = mapped_column(SmallInteger, default=0, nullable=False)
    abs_path: Mapped[str] = mapped_column(Text, nullable=False)
    rel_path: Mapped[str | None] = mapped_column(Text)
    sha256: Mapped[str | None] = mapped_column(String(64))
    size_bytes: Mapped[int | None] = mapped_column(BigInteger)
    exists_on_disk: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    processing_run: Mapped["ProcessingRun"] = relationship(back_populates="artifacts")


class MotionTimeline(Base, TimestampMixin):
    __tablename__ = "motion_timelines"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    processing_run_id: Mapped[int | None] = mapped_column(
        ForeignKey("processing_runs.id", ondelete="CASCADE")
    )
    motion_uid: Mapped[str | None] = mapped_column(String(150))
    strategy: Mapped[str | None] = mapped_column(String(200))
    window_w: Mapped[int | None] = mapped_column(SmallInteger)
    alpha: Mapped[float | None] = mapped_column(Numeric(6, 4))
    kappa: Mapped[float | None] = mapped_column(Numeric(8, 6))
    group_gap_sec: Mapped[float | None] = mapped_column(Numeric(8, 4))
    fps: Mapped[float | None] = mapped_column(Numeric(7, 3))
    n_requested: Mapped[int | None] = mapped_column(SmallInteger)
    n_motion_samples: Mapped[int | None] = mapped_column(Integer)
    csv_path: Mapped[str | None] = mapped_column(Text)
    png_path: Mapped[str | None] = mapped_column(Text)
    summary_json: Mapped[dict | None] = mapped_column(JSONB)

    processing_run: Mapped["ProcessingRun"] = relationship(back_populates="motion_timeline")
