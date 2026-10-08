r"""Exportación de resultados a CSV/JSON desde la base unificada (para descarga).

Genera archivos regenerables en `data/exports/` a partir de PostgreSQL, de modo
que las descargas CSV/JSON sigan disponibles tras la transición a BD. NO toca ni
sobrescribe los archivos fuente originales (results.json, etc.).

Uso:
    $env:PYTHONIOENCODING = "utf-8"
    .\.venv\Scripts\python.exe -m app.services.export_service --all
    .\.venv\Scripts\python.exe -m app.services.export_service --experiment n9_lot_04
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from sqlalchemy import text

from app.config.settings import settings
from app.db.session import SessionLocal

EXPORTS_DIR = settings.base_dir / "data" / "exports"

_CSV_COLUMNS = [
    "experiment_id", "lot_number", "model_provider", "n_frames",
    "video_filename", "ground_truth_category", "categoria_normalizada",
    "confianza", "category_match_canonical", "clip_id", "processed_at",
]


def _fetch_rows(session, experiment_id: str) -> list[dict]:
    rows = session.execute(text("""
        SELECT b.experiment_id, b.lot_number, b.model_provider, b.n_frames,
               v.filename AS video_filename, ar.ground_truth_category,
               ar.categoria_normalizada, ar.confianza, ar.category_match_canonical,
               ar.clip_id, ar.processed_at,
               ar.predicted_category_raw, ar.justificacion_breve,
               n.narrative_before, n.narrative_during, n.narrative_after
        FROM ai_results ar
        JOIN batches b ON b.id = ar.batch_id
        JOIN videos v ON v.id = ar.video_id
        LEFT JOIN narratives n ON n.ai_result_id = ar.id
        WHERE b.experiment_id = :eid
        ORDER BY ar.index_in_batch NULLS LAST, v.filename
    """), {"eid": experiment_id}).mappings().all()
    return [dict(r) for r in rows]


def export_experiment(session, experiment_id: str, out_dir: Path) -> dict:
    rows = _fetch_rows(session, experiment_id)
    if not rows:
        return {"experiment_id": experiment_id, "rows": 0, "json": None, "csv": None}

    out_dir.mkdir(parents=True, exist_ok=True)
    json_path = out_dir / f"{experiment_id}.json"
    csv_path = out_dir / f"{experiment_id}.csv"

    def _serial(v):
        if isinstance(v, Decimal):
            return float(v)
        if isinstance(v, (datetime, date)):
            return v.isoformat()
        return v

    with json_path.open("w", encoding="utf-8") as fh:
        json.dump([{k: _serial(val) for k, val in r.items()} for r in rows],
                  fh, ensure_ascii=False, indent=2)

    with csv_path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=_CSV_COLUMNS, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow({k: _serial(r.get(k)) for k in _CSV_COLUMNS})

    return {"experiment_id": experiment_id, "rows": len(rows),
            "json": str(json_path), "csv": str(csv_path)}


def export_all(out_dir: Path = EXPORTS_DIR) -> list[dict]:
    session = SessionLocal()
    try:
        exp_ids = [e for (e,) in session.execute(
            text("SELECT experiment_id FROM batches ORDER BY experiment_id")).all()]
        results = []
        for eid in exp_ids:
            res = export_experiment(session, eid, out_dir)
            results.append(res)
            print(f"  {eid}: {res['rows']} filas")
        return results
    finally:
        session.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Exporta resultados a CSV/JSON desde la BD")
    g = parser.add_mutually_exclusive_group(required=True)
    g.add_argument("--all", action="store_true")
    g.add_argument("--experiment", type=str)
    parser.add_argument("--out", type=str, default=str(EXPORTS_DIR))
    args = parser.parse_args()

    out_dir = Path(args.out)
    print(f"== Exportación CSV/JSON -> {out_dir} ==")
    if args.all:
        results = export_all(out_dir)
        total = sum(r["rows"] for r in results)
        print(f"Exportados {len(results)} experimentos, {total} filas en total.")
    else:
        session = SessionLocal()
        try:
            res = export_experiment(session, args.experiment, out_dir)
            print(f"{res['experiment_id']}: {res['rows']} filas -> {res['json']}")
        finally:
            session.close()


if __name__ == "__main__":
    main()
