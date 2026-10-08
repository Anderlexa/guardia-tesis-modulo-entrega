"""Infraestructura común para importadores reproducibles y auditables.

Cada importador abre un `ImportJob`, registra el resultado por elemento
(`ImportJobItem`) y finaliza con contadores. En modo `dry_run` NO se escribe
nada en la base (ni job, ni items, ni filas): solo se reportan conteos.

Esta capa es independiente del proyecto principal: únicamente lee de disco y
escribe en la base unificada `guardia_tic`.
"""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.db.session import SessionLocal
from app.models.origin import ImportJob, ImportJobItem


class ImportRunner:
    """Gestiona el ciclo de vida de una importación con trazabilidad."""

    def __init__(
        self,
        source_type: str,
        source_path: str,
        target_domain: str | None = None,
        params: dict | None = None,
        dry_run: bool = False,
        record_items: bool = True,
        session: Session | None = None,
    ) -> None:
        self.source_type = source_type
        self.source_path = source_path
        self.target_domain = target_domain
        self.params = params or {}
        self.dry_run = dry_run
        self.record_items = record_items

        self._own_session = session is None
        self.session: Session = session or SessionLocal()
        self.job: ImportJob | None = None

        self.total = 0
        self.imported = 0
        self.skipped = 0
        self.errors = 0
        self._error_messages: list[str] = []

    def __enter__(self) -> "ImportRunner":
        self.start()
        return self

    def __exit__(self, exc_type, exc, tb) -> bool:
        if exc_type is not None:
            self.finish(status="failed", error_log=f"{exc_type.__name__}: {exc}")
            if self._own_session:
                self.session.close()
            return False
        if self.job is not None and self.job.status == "running":
            self.finish(status="completed")
        if self._own_session:
            self.session.close()
        return False

    def start(self) -> None:
        if self.dry_run:
            return
        self.job = ImportJob(
            source_type=self.source_type,
            source_path=self.source_path,
            target_domain=self.target_domain,
            params_json=self.params,
            status="running",
            started_at=datetime.now(timezone.utc),
        )
        self.session.add(self.job)
        self.session.flush()  # asigna job.id sin cerrar la transacción

    def record(
        self,
        ref_type: str,
        ref_key: str,
        status: str,
        error_message: str | None = None,
        payload: dict | None = None,
    ) -> None:
        """Registra el resultado de un elemento. status: ok | skipped | error."""
        self.total += 1
        if status == "ok":
            self.imported += 1
        elif status == "skipped":
            self.skipped += 1
        elif status == "error":
            self.errors += 1
            if error_message:
                self._error_messages.append(f"{ref_key}: {error_message}")

        if self.dry_run or not self.record_items or self.job is None:
            return
        self.session.add(ImportJobItem(
            import_job_id=self.job.id,
            ref_type=ref_type,
            ref_key=ref_key[:300],
            status=status,
            error_message=error_message,
            payload_json=payload,
        ))

    def finish(self, status: str = "completed", error_log: str | None = None) -> None:
        if self.dry_run or self.job is None:
            return
        self.job.total_items = self.total
        self.job.imported_items = self.imported
        self.job.skipped_items = self.skipped
        self.job.error_items = self.errors
        self.job.status = status
        self.job.finished_at = datetime.now(timezone.utc)
        if error_log:
            self.job.error_log = error_log
        elif self._error_messages:
            self.job.error_log = "\n".join(self._error_messages[:200])
        self.session.commit()

    def summary(self) -> dict:
        return {
            "source_type": self.source_type,
            "dry_run": self.dry_run,
            "job_id": self.job.id if self.job else None,
            "total": self.total,
            "imported": self.imported,
            "skipped": self.skipped,
            "errors": self.errors,
            "error_messages": self._error_messages[:20],
        }
