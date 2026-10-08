"""Dominio Origen / Trazabilidad.

Toda importación a PostgreSQL queda registrada en `import_jobs` (con detalle
por elemento en `import_job_items`). Esto garantiza importaciones auditables,
idempotentes y reproducibles. `audit_log` registra cambios relevantes.
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import String, Text, Integer, DateTime, ForeignKey
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models._common import TimestampMixin


class ImportJob(Base, TimestampMixin):
    __tablename__ = "import_jobs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    # Tipo de fuente: videos | experiments | pipeline_metadata | motion_timelines |
    #                 artifacts | ai_results | evaluation
    source_type: Mapped[str] = mapped_column(String(50), nullable=False)
    source_path: Mapped[str] = mapped_column(Text, nullable=False)
    target_domain: Mapped[str | None] = mapped_column(String(50))

    total_items: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    imported_items: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    skipped_items: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    error_items: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    # pending | running | completed | failed
    status: Mapped[str] = mapped_column(String(20), default="pending", nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error_log: Mapped[str | None] = mapped_column(Text)
    params_json: Mapped[dict | None] = mapped_column(JSONB)

    items: Mapped[list["ImportJobItem"]] = relationship(
        back_populates="import_job", cascade="all, delete-orphan"
    )


class ImportJobItem(Base, TimestampMixin):
    __tablename__ = "import_job_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    import_job_id: Mapped[int] = mapped_column(
        ForeignKey("import_jobs.id", ondelete="CASCADE"), nullable=False
    )
    # Tipo de referencia: video | clip_id | experiment | artifact | rating ...
    ref_type: Mapped[str] = mapped_column(String(50), nullable=False)
    ref_key: Mapped[str] = mapped_column(String(300), nullable=False)
    # ok | skipped | error
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    error_message: Mapped[str | None] = mapped_column(Text)
    payload_json: Mapped[dict | None] = mapped_column(JSONB)

    import_job: Mapped["ImportJob"] = relationship(back_populates="items")


class AuditLog(Base, TimestampMixin):
    __tablename__ = "audit_log"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    table_name: Mapped[str] = mapped_column(String(100), nullable=False)
    record_id: Mapped[int | None] = mapped_column(Integer)
    # insert | update | delete
    action: Mapped[str] = mapped_column(String(20), nullable=False)
    actor: Mapped[str | None] = mapped_column(String(100))
    old_data: Mapped[dict | None] = mapped_column(JSONB)
    new_data: Mapped[dict | None] = mapped_column(JSONB)
