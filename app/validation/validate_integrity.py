r"""Validador de integridad de la base unificada `guardia_tic` (solo lectura).

Comprueba, sin modificar nada:
  - Conteos contra las fuentes (clips en disco, registry, base de evaluación).
  - Integridad referencial (sin huérfanos) y unicidad.
  - Coherencia de la vista `v_active_ai_results` (1 fila activa por video+lote).
  - Paridad con `guardia_tic_eval` (asignaciones, calificaciones, etc.).
  - Reconciliación disco↔BD por muestra (existencia + sha256 de videos).

Uso:
    $env:PYTHONIOENCODING = "utf-8"
    .\.venv\Scripts\python.exe -m app.validation.validate_integrity
    .\.venv\Scripts\python.exe -m app.validation.validate_integrity --sample 50

Devuelve código de salida 1 si alguna validación crítica falla.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

import psycopg
from sqlalchemy import text

from app.config.settings import settings, FOLDER_TO_GT_V2
from app.db.session import engine
from app.utils.checksums import file_sha256

EVAL_DB = "guardia_tic_eval"


class Validator:
    def __init__(self) -> None:
        self.results: list[tuple[str, bool, str, bool]] = []  # name, ok, detail, critical

    def check(self, name: str, ok: bool, detail: str = "", critical: bool = True) -> None:
        self.results.append((name, bool(ok), detail, critical))

    def expect(self, name: str, actual, expected, critical: bool = True) -> None:
        ok = actual == expected
        self.check(name, ok, f"actual={actual} esperado={expected}", critical)

    def report(self) -> bool:
        print("=" * 68)
        print(" VALIDACIÓN DE INTEGRIDAD — guardia_tic")
        print("=" * 68)
        passed = failed = warned = 0
        for name, ok, detail, critical in self.results:
            if ok:
                tag = "PASS"; passed += 1
            elif critical:
                tag = "FAIL"; failed += 1
            else:
                tag = "WARN"; warned += 1
            print(f"  [{tag}] {name}" + (f"  ({detail})" if detail else ""))
        print("-" * 68)
        print(f"  PASS={passed}  FAIL={failed}  WARN={warned}  total={len(self.results)}")
        print("=" * 68)
        return failed == 0


def _scalar(conn, sql: str):
    return conn.execute(text(sql)).scalar()


def _eval_conn():
    return psycopg.connect(host=settings.pg_host, port=settings.pg_port,
                           dbname=EVAL_DB, user=settings.pg_user,
                           **({"password": settings.pg_password} if settings.pg_password else {}))


def _eval_scalar(cur, sql: str):
    cur.execute(sql)
    return cur.fetchone()[0]


def run(sample: int = 25) -> bool:
    v = Validator()

    # ---- Fuentes de verdad en disco / archivos ----
    root = settings.raw_clips_dir
    disk_mp4 = sum(len(list((root / f).glob("*.mp4"))) for f in FOLDER_TO_GT_V2
                   if (root / f).exists())
    registry_path = settings.experiments_dir / "registry.json"
    registry_exps = 0
    if registry_path.exists():
        with registry_path.open("r", encoding="utf-8") as fh:
            registry_exps = len(json.load(fh).get("experiments", []))

    with engine.connect() as c:
        # ---- 1. Conteos núcleo contra fuentes ----
        v.expect("videos == mp4 en disco", _scalar(c, "SELECT COUNT(*) FROM videos"), disk_mp4)
        v.expect("video_files == videos",
                 _scalar(c, "SELECT COUNT(*) FROM video_files"),
                 _scalar(c, "SELECT COUNT(*) FROM videos"))
        v.expect("batches == experimentos en registry",
                 _scalar(c, "SELECT COUNT(*) FROM batches"), registry_exps)

        # ---- 2. Integridad referencial (huérfanos) ----
        v.expect("video_files sin video (huérfanos)", _scalar(c, """
            SELECT COUNT(*) FROM video_files vf
            LEFT JOIN videos v ON v.id=vf.video_id WHERE v.id IS NULL"""), 0)
        v.expect("selected_frames sin processing_run", _scalar(c, """
            SELECT COUNT(*) FROM selected_frames sf
            LEFT JOIN processing_runs pr ON pr.id=sf.processing_run_id WHERE pr.id IS NULL"""), 0)
        v.expect("processing_artifacts sin processing_run", _scalar(c, """
            SELECT COUNT(*) FROM processing_artifacts pa
            LEFT JOIN processing_runs pr ON pr.id=pa.processing_run_id WHERE pr.id IS NULL"""), 0)
        v.expect("ai_results sin video", _scalar(c, """
            SELECT COUNT(*) FROM ai_results ar
            LEFT JOIN videos v ON v.id=ar.video_id WHERE v.id IS NULL"""), 0)
        v.expect("ai_results sin batch", _scalar(c, """
            SELECT COUNT(*) FROM ai_results ar
            LEFT JOIN batches b ON b.id=ar.batch_id WHERE b.id IS NULL"""), 0)
        v.expect("narratives sin ai_result", _scalar(c, """
            SELECT COUNT(*) FROM narratives n
            LEFT JOIN ai_results ar ON ar.id=n.ai_result_id WHERE ar.id IS NULL"""), 0)
        v.expect("evidences sin ai_result", _scalar(c, """
            SELECT COUNT(*) FROM evidences e
            LEFT JOIN ai_results ar ON ar.id=e.ai_result_id WHERE ar.id IS NULL"""), 0)
        v.expect("semantic_ratings sin assignment", _scalar(c, """
            SELECT COUNT(*) FROM semantic_ratings sr
            LEFT JOIN video_assignments va ON va.id=sr.assignment_id WHERE va.id IS NULL"""), 0)

        # ---- 3. Unicidad / duplicados ----
        v.expect("processing_runs.clip_id duplicados", _scalar(c, """
            SELECT COUNT(*) FROM (SELECT clip_id FROM processing_runs
            GROUP BY clip_id HAVING COUNT(*)>1) d"""), 0)
        v.expect("ai_results clave duplicada (video,batch,variant,run)", _scalar(c, """
            SELECT COUNT(*) FROM (SELECT video_id,batch_id,batch_variant_id,ai_run_id
            FROM ai_results GROUP BY 1,2,3,4 HAVING COUNT(*)>1) d"""), 0)

        # ---- 4. Vista activa ----
        v.expect("v_active_ai_results: 1 fila activa por (video,batch)", _scalar(c, """
            SELECT COUNT(*) FROM (SELECT video_id,batch_id FROM v_active_ai_results
            GROUP BY video_id,batch_id HAVING COUNT(*)>1) d"""), 0)
        v.expect("Lote 4 overlay variante en vista activa", _scalar(c, """
            SELECT COUNT(*) FILTER (WHERE ar.batch_variant_id IS NOT NULL)
            FROM v_active_ai_results ar JOIN batches b ON b.id=ar.batch_id
            WHERE b.experiment_id='n9_lot_04'"""), 25)

        # ---- 5. ai_runs cobertura ----
        v.check("ai_runs vinculados a batches existentes",
                _scalar(c, """SELECT COUNT(*) FROM ai_runs r
                              LEFT JOIN batches b ON b.id=r.batch_id WHERE b.id IS NULL""") == 0)

        # ---- 6. Paridad con guardia_tic_eval ----
        try:
            econn = _eval_conn(); ecur = econn.cursor()
            pairs = [
                ("evaluator_groups", "evaluator_groups"),
                ("evaluators", "evaluators"),
                ("video_assignments", "video_assignments"),
                ("semantic_ratings", "semantic_ratings"),
                ("progress_tracking", "progress_tracking"),
                ("batch_variants", "batch_variants"),
            ]
            for uni, ev in pairs:
                v.expect(f"paridad {uni} (unificado==eval)",
                         _scalar(c, f"SELECT COUNT(*) FROM {uni}"),
                         _eval_scalar(ecur, f"SELECT COUNT(*) FROM {ev}"))
            # Paridad detallada de ratings confirmados
            uni_conf = _scalar(c, "SELECT COUNT(*) FROM semantic_ratings WHERE status='confirmed'")
            ev_conf = _eval_scalar(ecur, "SELECT COUNT(*) FROM semantic_ratings WHERE status='confirmed'")
            v.expect("ratings confirmados (unificado==eval)", uni_conf, ev_conf)
            ecur.close(); econn.close()
        except Exception as e:
            v.check("conexión a guardia_tic_eval para paridad", False,
                    detail=str(e), critical=False)

        # ---- 7. Reconciliación disco↔BD (muestra) ----
        rows = c.execute(text(f"""
            SELECT abs_path, sha256 FROM video_files
            WHERE sha256 IS NOT NULL ORDER BY random() LIMIT {sample}""")).fetchall()
        missing = mismatch = 0
        for abs_path, sha in rows:
            p = Path(abs_path)
            if not p.is_file():
                missing += 1; continue
            if file_sha256(abs_path) != sha:
                mismatch += 1
        v.expect(f"muestra videos en disco existen (n={len(rows)})", missing, 0)
        v.expect(f"muestra videos sha256 coincide (n={len(rows)})", mismatch, 0)

    ok = v.report()
    return ok


def main() -> None:
    parser = argparse.ArgumentParser(description="Valida integridad de guardia_tic")
    parser.add_argument("--sample", type=int, default=25,
                        help="Tamaño de muestra para reconciliación de checksums")
    args = parser.parse_args()
    ok = run(sample=args.sample)
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
