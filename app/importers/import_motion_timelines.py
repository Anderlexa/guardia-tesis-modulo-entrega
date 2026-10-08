r"""Importador de motion_timelines (resumen del análisis de flujo óptico).

Lee cada `data/processed/motion_timelines/*_summary.json` y crea filas en
`motion_timelines`, vinculándolas a su `processing_run` por el nombre del CSV
ya registrado en `processing_runs.motion_timeline_csv_path`.

- Idempotente: si el `motion_uid` ya existe, se omite.
- Seguro: en --dry-run no escribe nada.
- Saneo de NaN/Inf antes de persistir el resumen en JSONB.

Uso:
    $env:PYTHONIOENCODING = "utf-8"
    .\.venv\Scripts\python.exe -m app.importers.import_motion_timelines --dry-run
    .\.venv\Scripts\python.exe -m app.importers.import_motion_timelines --apply
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from app.config.settings import settings
from app.importers.base import ImportRunner
from app.models.media import ProcessingRun, MotionTimeline
from app.utils.jsonsafe import clean_json, safe_float


def _basename_lower(path: str | None) -> str | None:
    if not path:
        return None
    return Path(path.replace("\\", "/")).name.lower()


def run(dry_run: bool, limit: int | None = None) -> dict:
    src = settings.motion_timelines_dir
    if not src.exists():
        raise FileNotFoundError(f"No existe el directorio: {src}")

    summaries = sorted(src.glob("*_summary.json"))
    if limit:
        summaries = summaries[:limit]

    with ImportRunner(
        source_type="motion_timelines",
        source_path=str(src),
        target_domain="media",
        params={"limit": limit},
        dry_run=dry_run,
        record_items=False,
    ) as runner:
        session = runner.session

        existing_uids = {u for (u,) in session.query(MotionTimeline.motion_uid).all()
                         if u is not None}

        # Mapa: nombre de CSV (en minúsculas) -> processing_run_id
        run_by_csv: dict[str, int] = {}
        for pr_id, csv_path in session.query(
                ProcessingRun.id, ProcessingRun.motion_timeline_csv_path).all():
            bn = _basename_lower(csv_path)
            if bn:
                run_by_csv[bn] = pr_id

        no_link = 0
        processed = 0
        for sf in summaries:
            motion_uid = sf.name.replace("_summary.json", "")
            if motion_uid in existing_uids:
                runner.record("motion", motion_uid, "skipped")
                continue

            try:
                with sf.open("r", encoding="utf-8") as fh:
                    meta = json.load(fh)
            except Exception as e:
                runner.record("motion", motion_uid, "error", error_message=f"json: {e}")
                continue

            csv_name = f"{motion_uid}_timeline.csv"
            png_path = sf.with_name(f"{motion_uid}_timeline.png")
            csv_path = sf.with_name(csv_name)
            pr_id = run_by_csv.get(csv_name.lower())
            if pr_id is None:
                no_link += 1

            if dry_run:
                runner.record("motion", motion_uid, "ok")
                existing_uids.add(motion_uid)
                continue

            try:
                session.add(MotionTimeline(
                    processing_run_id=pr_id,
                    motion_uid=motion_uid,
                    strategy=meta.get("strategy"),
                    window_w=meta.get("W"),
                    alpha=safe_float(meta.get("alpha")),
                    kappa=safe_float(meta.get("kappa")),
                    group_gap_sec=safe_float(meta.get("group_gap_sec")),
                    fps=safe_float(meta.get("fps")),
                    n_requested=meta.get("n_requested"),
                    n_motion_samples=meta.get("n_motion_samples"),
                    csv_path=meta.get("timeline_csv") or str(csv_path),
                    png_path=str(png_path) if png_path.exists() else None,
                    summary_json=clean_json(meta),
                ))
                existing_uids.add(motion_uid)
                runner.record("motion", motion_uid, "ok")
                processed += 1
                if processed % 1000 == 0:
                    session.commit()
                    print(f"  ... {processed} timelines importados")
            except Exception as e:
                session.rollback()
                runner.record("motion", motion_uid, "error", error_message=str(e))

        result = runner.summary()
        result["no_link"] = no_link

    print("== Importador de motion_timelines ==")
    print(f"  modo:          {'DRY-RUN (sin escritura)' if dry_run else 'APPLY'}")
    print(f"  job_id:        {result['job_id']}")
    print(f"  summaries:     {result['total']}")
    print(f"  importados:    {result['imported']}")
    print(f"  omitidos:      {result['skipped']}")
    print(f"  errores:       {result['errors']}")
    print(f"  sin run FK:    {result['no_link']} (sin processing_run asociado)")
    if result["error_messages"]:
        print("  primeros errores:")
        for m in result["error_messages"]:
            print(f"    - {m}")
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description="Importa motion_timelines")
    g = parser.add_mutually_exclusive_group(required=True)
    g.add_argument("--dry-run", action="store_true")
    g.add_argument("--apply", action="store_true")
    parser.add_argument("--limit", type=int, default=None)
    args = parser.parse_args()

    run(dry_run=args.dry_run, limit=args.limit)


if __name__ == "__main__":
    main()
