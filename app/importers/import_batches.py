r"""Importador de lotes/experimentos (batches) y sus corridas de IA (ai_runs).

Fuente canónica: `data/evaluation/experiments/registry.json` (23 experimentos).
Para cada experimento:
  - crea un `batch` (metadata del registry + cabecera del results si existe);
  - si hay corrida identificable (`batch_id`/summary), crea un `ai_run`.

NO importa los items (resultados por clip): eso lo hace el importador de IA.

- Idempotente: omite batches/ai_runs ya existentes (por clave natural).
- Seguro: en --dry-run no escribe nada.

Uso:
    $env:PYTHONIOENCODING = "utf-8"
    .\.venv\Scripts\python.exe -m app.importers.import_batches --dry-run
    .\.venv\Scripts\python.exe -m app.importers.import_batches --apply
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from app.config.settings import settings
from app.importers.base import ImportRunner
from app.models.batch import Batch, AiRun
from app.utils.jsonsafe import clean_json, safe_float


def _parse_dt(value) -> datetime | None:
    if not value or not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


def _results_path(exp_dir: Path) -> Path | None:
    p = exp_dir / "results.json"
    if p.exists():
        return p
    alt = exp_dir / f"results_{exp_dir.name}.json"
    if alt.exists():
        return alt
    return None


def _load_results_header(exp_dir: Path) -> dict | None:
    rp = _results_path(exp_dir)
    if rp is None:
        return None
    try:
        with rp.open("r", encoding="utf-8") as fh:
            data = json.load(fh)
    except Exception:
        return None
    # Devolver todo menos los items (pueden ser miles).
    return {k: v for k, v in data.items() if k != "items"}


def run(dry_run: bool) -> dict:
    exp_root = settings.experiments_dir
    registry_path = exp_root / "registry.json"
    if not registry_path.exists():
        raise FileNotFoundError(f"No existe registry.json: {registry_path}")

    with registry_path.open("r", encoding="utf-8") as fh:
        registry = json.load(fh)
    experiments = registry.get("experiments", [])

    runs_created = 0
    with ImportRunner(
        source_type="experiments",
        source_path=str(exp_root),
        target_domain="batch",
        params={"registry_count": len(experiments)},
        dry_run=dry_run,
    ) as runner:
        session = runner.session
        existing_exp = {e for (e,) in session.query(Batch.experiment_id).all()}
        existing_runs = {r for (r,) in session.query(AiRun.run_uid).all()}

        for entry in experiments:
            exp_id = entry.get("experiment_id")
            if not exp_id:
                runner.record("experiment", "(sin experiment_id)", "error",
                              error_message="entrada sin experiment_id")
                continue

            header = _load_results_header(exp_root / exp_id) or {}
            summary = header.get("summary") or {}

            if exp_id in existing_exp:
                runner.record("experiment", exp_id, "skipped")
            elif dry_run:
                runner.record("experiment", exp_id, "ok")
            else:
                model_provider = (entry.get("model_provider")
                                  or header.get("model_provider") or "unknown")
                batch = Batch(
                    experiment_id=exp_id,
                    lot_number=entry.get("lot_number") or header.get("lot_number"),
                    batch_type=header.get("batch_type") or entry.get("role"),
                    display_name=exp_id,
                    n_frames=entry.get("n_frames") or header.get("n_frames") or 0,
                    model_provider=model_provider,
                    model_name=header.get("model_name"),
                    prompt_version=header.get("prompt_version"),
                    selection_strategy=header.get("selection_strategy"),
                    total_items=entry.get("total_items") or header.get("total_items"),
                    accuracy_pct=safe_float(entry.get("accuracy_pct")
                                            or summary.get("accuracy_pct")),
                    status=entry.get("status") or header.get("status") or "imported",
                    started_at=_parse_dt(header.get("started_at")),
                    finished_at=_parse_dt(entry.get("finished_at")
                                          or header.get("finished_at")),
                    summary_json=clean_json(summary) or None,
                    metadata_json=clean_json(entry),
                )
                session.add(batch)
                session.flush()
                existing_exp.add(exp_id)
                runner.record("experiment", exp_id, "ok")

            # --- ai_run (corrida concreta) ---
            run_uid = header.get("batch_id") or entry.get("batch_id")
            # Experimentos tipo "lot" sin batch_id pero con results+summary:
            # se sintetiza el run_uid con el experiment_id para no perder la corrida.
            if not run_uid and summary:
                run_uid = exp_id
            if not run_uid or run_uid in existing_runs:
                continue
            if dry_run:
                existing_runs.add(run_uid)
                runs_created += 1
                continue

            batch_row = session.query(Batch).filter_by(experiment_id=exp_id).first()
            if batch_row is None:
                continue
            session.add(AiRun(
                batch_id=batch_row.id,
                run_uid=run_uid,
                model_provider=(entry.get("model_provider")
                                or header.get("model_provider")),
                model_name=header.get("model_name"),
                n_frames=entry.get("n_frames") or header.get("n_frames"),
                prompt_version=header.get("prompt_version"),
                total_items=summary.get("total") or entry.get("total_items"),
                succeeded=summary.get("succeeded"),
                failed=summary.get("failed"),
                correct=summary.get("correct"),
                incorrect=summary.get("incorrect"),
                accuracy_pct=safe_float(summary.get("accuracy_pct")
                                        or entry.get("accuracy_pct")),
                avg_processing_time_sec=safe_float(summary.get("avg_processing_time_sec")),
                started_at=_parse_dt(header.get("started_at")),
                finished_at=_parse_dt(entry.get("finished_at")
                                      or header.get("finished_at")),
                source_path=str(_results_path(exp_root / exp_id) or ""),
                summary_json=clean_json(summary) or None,
            ))
            existing_runs.add(run_uid)
            runs_created += 1

        result = runner.summary()
        result["runs_created"] = runs_created

    print("== Importador de lotes/experimentos ==")
    print(f"  modo:        {'DRY-RUN (sin escritura)' if dry_run else 'APPLY'}")
    print(f"  job_id:      {result['job_id']}")
    print(f"  experimentos:{result['total']}")
    print(f"  batches new: {result['imported']}")
    print(f"  omitidos:    {result['skipped']}")
    print(f"  errores:     {result['errors']}")
    print(f"  ai_runs new: {result['runs_created']}")
    if result["error_messages"]:
        print("  errores:")
        for m in result["error_messages"]:
            print(f"    - {m}")
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description="Importa lotes/experimentos y ai_runs")
    g = parser.add_mutually_exclusive_group(required=True)
    g.add_argument("--dry-run", action="store_true")
    g.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    run(dry_run=args.dry_run)


if __name__ == "__main__":
    main()
