r"""Importador de la evaluación humana desde la base `guardia_tic_eval`.

Migra a la base unificada `guardia_tic`, mapeando IDs por CLAVE NATURAL
(código de evaluador, filename de video, experiment_id de lote), de modo que
no se pierda ninguna calificación ya realizada.

Orden (respeta dependencias):
  1. evaluator_groups   (por group_number)
  2. evaluators         (por evaluator_code)
  3. batch_variants     (por experiment_id + variant_id)
  4. ai_results overlay de variante (+ narratives + evidences)  -> 97.33%
  5. video_assignments  (por evaluador+video+lote)
  6. semantic_ratings   (por evaluador+video+lote)  <- trabajo humano
  7. progress_tracking  (por evaluador)

- Idempotente en cada sección.
- Seguro: en --dry-run no escribe nada.
- Solo LEE de guardia_tic_eval; nunca la modifica.

Uso:
    $env:PYTHONIOENCODING = "utf-8"
    .\.venv\Scripts\python.exe -m app.importers.import_evaluation --dry-run
    .\.venv\Scripts\python.exe -m app.importers.import_evaluation --apply
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

import psycopg

from app.config.settings import settings
from app.importers.base import ImportRunner
from app.models.batch import Batch, BatchVariant
from app.models.media import Video
from app.models.ai import AiResult, Narrative, Evidence
from app.models.evaluation import (
    EvaluatorGroup, Evaluator, VideoAssignment, SemanticRating, ProgressTracking,
)

EVAL_DB = "guardia_tic_eval"


def _eval_conn():
    return psycopg.connect(host=settings.pg_host, port=settings.pg_port,
                           dbname=EVAL_DB, user=settings.pg_user,
                           **({"password": settings.pg_password} if settings.pg_password else {}))


def _rows(cur, sql: str) -> list[dict]:
    cur.execute(sql)
    cols = [d.name for d in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


def run(dry_run: bool) -> dict:
    counts: dict[str, dict[str, int]] = {}

    def tally(section: str, action: str) -> None:
        counts.setdefault(section, {"new": 0, "skip": 0, "err": 0})
        counts[section][action] += 1

    econn = _eval_conn()
    ecur = econn.cursor()

    with ImportRunner(
        source_type="evaluation",
        source_path=f"postgresql://{EVAL_DB}",
        target_domain="evaluation",
        dry_run=dry_run,
        record_items=False,
    ) as runner:
        session = runner.session

        # ---- lookups en unificado ----
        video_id_by_name = {n: i for (i, n) in session.query(Video.id, Video.filename).all()}
        batch_id_by_exp = {e: i for (i, e) in session.query(Batch.id, Batch.experiment_id).all()}

        # ---- 1. evaluator_groups ----
        group_id_by_number = {g: i for (i, g) in
                              session.query(EvaluatorGroup.id, EvaluatorGroup.group_number).all()}
        for r in _rows(ecur, "SELECT group_number, name FROM evaluator_groups"):
            gn = r["group_number"]
            if gn in group_id_by_number:
                tally("groups", "skip"); continue
            if dry_run:
                tally("groups", "new"); group_id_by_number[gn] = -1; continue
            g = EvaluatorGroup(group_number=gn, name=r["name"])
            session.add(g); session.flush()
            group_id_by_number[gn] = g.id
            tally("groups", "new")
        if not dry_run:
            session.commit()

        # ---- 2. evaluators ----
        eval_id_by_code = {c: i for (i, c) in
                           session.query(Evaluator.id, Evaluator.evaluator_code).all()}
        ev_rows = _rows(ecur, """
            SELECT e.evaluator_code, eg.group_number, e.display_name, e.email,
                   e.position_in_group, e.is_active
            FROM evaluators e JOIN evaluator_groups eg ON eg.id = e.group_id""")
        for r in ev_rows:
            code = r["evaluator_code"]
            if code in eval_id_by_code:
                tally("evaluators", "skip"); continue
            gid = group_id_by_number.get(r["group_number"])
            if dry_run:
                tally("evaluators", "new"); eval_id_by_code[code] = -1; continue
            e = Evaluator(group_id=gid, evaluator_code=code, display_name=r["display_name"],
                          email=r["email"], position_in_group=r["position_in_group"],
                          is_active=r["is_active"])
            session.add(e); session.flush()
            eval_id_by_code[code] = e.id
            tally("evaluators", "new")
        if not dry_run:
            session.commit()

        # ---- 3. batch_variants ----
        existing_variants = {(bid, vid) for (bid, vid) in
                             session.query(BatchVariant.batch_id, BatchVariant.variant_id).all()}
        variant_id_by_key: dict[tuple[str, str], int] = {}
        bv_rows = _rows(ecur, """
            SELECT bv.variant_id, b.experiment_id, bv.selection_strategy,
                   bv.baseline_accuracy, bv.variant_accuracy, bv.recovered, bv.regressed,
                   bv.unchanged_fail, bv.reanalyzed_count, bv.is_active_for_eval
            FROM batch_variants bv JOIN batches b ON b.id = bv.batch_id""")
        for r in bv_rows:
            exp = r["experiment_id"]
            bid = batch_id_by_exp.get(exp)
            if bid is None:
                tally("variants", "err"); continue
            if (bid, r["variant_id"]) in existing_variants:
                # recuperar id para overlay
                bv = session.query(BatchVariant).filter_by(
                    batch_id=bid, variant_id=r["variant_id"]).first()
                if bv:
                    variant_id_by_key[(exp, r["variant_id"])] = bv.id
                tally("variants", "skip"); continue
            if dry_run:
                tally("variants", "new"); variant_id_by_key[(exp, r["variant_id"])] = -1; continue
            bv = BatchVariant(
                batch_id=bid, variant_id=r["variant_id"],
                selection_strategy=r["selection_strategy"],
                baseline_accuracy=r["baseline_accuracy"], variant_accuracy=r["variant_accuracy"],
                recovered=r["recovered"], regressed=r["regressed"],
                unchanged_fail=r["unchanged_fail"], reanalyzed_count=r["reanalyzed_count"],
                is_active_for_eval=r["is_active_for_eval"],
            )
            session.add(bv); session.flush()
            variant_id_by_key[(exp, r["variant_id"])] = bv.id
            tally("variants", "new")
        if not dry_run:
            session.commit()

        # ---- 4. ai_results overlay de variante (+ narratives + evidences) ----
        overlay = _rows(ecur, """
            SELECT ar.id AS eval_ar_id, v.filename, b.experiment_id, bv.variant_id AS variant_str,
                   ar.index_in_batch, ar.clip_id, ar.collage_url,
                   ar.predicted_category_raw, ar.categoria_normalizada, ar.confianza,
                   ar.justificacion_breve, ar.trigger_frame_index, ar.senales_json, ar.punt_json,
                   ar.category_match_canonical, ar.normalization_corrected, ar.normalization_reason,
                   ar.processing_time_sec, ar.visual_pipeline_sec, ar.ai_analysis_sec,
                   ar.selection_strategy, ar.reanalysis_of_clip_id, ar.processed_at,
                   ar.success, ar.error_message
            FROM ai_results ar
            JOIN videos v ON v.id = ar.video_id
            JOIN batches b ON b.id = ar.batch_id
            JOIN batch_variants bv ON bv.id = ar.batch_variant_id
            WHERE ar.batch_variant_id IS NOT NULL""")

        existing_ar = {(b, v, vr, rn) for (b, v, vr, rn) in session.query(
            AiResult.batch_id, AiResult.video_id, AiResult.batch_variant_id,
            AiResult.ai_run_id).all()}

        for r in overlay:
            bid = batch_id_by_exp.get(r["experiment_id"])
            vid = video_id_by_name.get(r["filename"])
            uvid_variant = variant_id_by_key.get((r["experiment_id"], r["variant_str"]))
            if bid is None or vid is None or uvid_variant is None:
                tally("variant_ai", "err"); continue
            if not dry_run and (bid, vid, uvid_variant, None) in existing_ar:
                tally("variant_ai", "skip"); continue
            if dry_run:
                tally("variant_ai", "new"); continue
            ar = AiResult(
                video_id=vid, batch_id=bid, batch_variant_id=uvid_variant, ai_run_id=None,
                processing_run_id=None,
                index_in_batch=r["index_in_batch"], clip_id=r["clip_id"] or "",
                collage_url=r["collage_url"],
                predicted_category_raw=r["predicted_category_raw"],
                categoria_normalizada=r["categoria_normalizada"] or "sin_normalizar",
                confianza=r["confianza"], justificacion_breve=r["justificacion_breve"],
                trigger_frame_index=r["trigger_frame_index"],
                senales_json=r["senales_json"], punt_json=r["punt_json"],
                category_match_canonical=bool(r["category_match_canonical"]),
                normalization_corrected=bool(r["normalization_corrected"]),
                normalization_reason=r["normalization_reason"],
                processing_time_sec=r["processing_time_sec"],
                visual_pipeline_sec=r["visual_pipeline_sec"],
                ai_analysis_sec=r["ai_analysis_sec"],
                selection_strategy=r["selection_strategy"],
                reanalysis_of_clip_id=r["reanalysis_of_clip_id"],
                processed_at=r["processed_at"], success=bool(r["success"]),
                error_message=r["error_message"],
            )
            session.add(ar); session.flush()

            nr = _rows(ecur, f"""SELECT narrative_before, narrative_during, narrative_after
                                 FROM narratives WHERE ai_result_id = {r['eval_ar_id']}""")
            if nr and (nr[0]["narrative_before"] or nr[0]["narrative_during"] or nr[0]["narrative_after"]):
                session.add(Narrative(ai_result_id=ar.id, **nr[0]))
            for ev in _rows(ecur, f"""SELECT position, frame_ref, description
                                      FROM evidences WHERE ai_result_id = {r['eval_ar_id']}
                                      ORDER BY position"""):
                session.add(Evidence(ai_result_id=ar.id, position=ev["position"],
                                     frame_ref=ev["frame_ref"], description=ev["description"]))
            existing_ar.add((bid, vid, uvid_variant, None))
            tally("variant_ai", "new")
        if not dry_run:
            session.commit()

        # ---- 5. video_assignments ----
        existing_assign = {(e, v, b) for (e, v, b) in session.query(
            VideoAssignment.evaluator_id, VideoAssignment.video_id,
            VideoAssignment.batch_id).all()}
        assign_id_by_key: dict[tuple[str, str, str], int] = {}
        a_rows = _rows(ecur, """
            SELECT e.evaluator_code, v.filename, b.experiment_id, va.assignment_order
            FROM video_assignments va
            JOIN evaluators e ON e.id = va.evaluator_id
            JOIN videos v ON v.id = va.video_id
            JOIN batches b ON b.id = va.batch_id""")
        for i, r in enumerate(a_rows, start=1):
            eid = eval_id_by_code.get(r["evaluator_code"])
            vid = video_id_by_name.get(r["filename"])
            bid = batch_id_by_exp.get(r["experiment_id"])
            if eid is None or vid is None or bid is None:
                tally("assignments", "err"); continue
            nat = (r["evaluator_code"], r["filename"], r["experiment_id"])
            if not dry_run and (eid, vid, bid) in existing_assign:
                a = session.query(VideoAssignment).filter_by(
                    evaluator_id=eid, video_id=vid, batch_id=bid).first()
                if a:
                    assign_id_by_key[nat] = a.id
                tally("assignments", "skip"); continue
            if dry_run:
                tally("assignments", "new"); assign_id_by_key[nat] = -1; continue
            a = VideoAssignment(evaluator_id=eid, video_id=vid, batch_id=bid,
                                assignment_order=r["assignment_order"])
            session.add(a); session.flush()
            assign_id_by_key[nat] = a.id
            existing_assign.add((eid, vid, bid))
            tally("assignments", "new")
            if i % 3000 == 0 and not dry_run:
                session.commit()
        if not dry_run:
            session.commit()

        # ---- 6. semantic_ratings (trabajo humano) ----
        existing_rating = {(e, v, b) for (e, v, b) in session.query(
            SemanticRating.evaluator_id, SemanticRating.video_id,
            SemanticRating.batch_id).all()}
        r_rows = _rows(ecur, """
            SELECT e.evaluator_code, v.filename, b.experiment_id,
                   sr.rating_category, sr.agrees_with_ai, sr.confidence_level, sr.notes,
                   sr.status, sr.started_at, sr.confirmed_at, sr.is_locked, sr.locked_at
            FROM semantic_ratings sr
            JOIN evaluators e ON e.id = sr.evaluator_id
            JOIN videos v ON v.id = sr.video_id
            JOIN batches b ON b.id = sr.batch_id""")
        for r in r_rows:
            eid = eval_id_by_code.get(r["evaluator_code"])
            vid = video_id_by_name.get(r["filename"])
            bid = batch_id_by_exp.get(r["experiment_id"])
            nat = (r["evaluator_code"], r["filename"], r["experiment_id"])
            aid = assign_id_by_key.get(nat)
            if eid is None or vid is None or bid is None or aid is None:
                tally("ratings", "err"); continue
            if not dry_run and (eid, vid, bid) in existing_rating:
                tally("ratings", "skip"); continue
            if dry_run:
                tally("ratings", "new"); continue
            session.add(SemanticRating(
                assignment_id=aid, evaluator_id=eid, video_id=vid, batch_id=bid,
                rating_category=r["rating_category"], agrees_with_ai=r["agrees_with_ai"],
                confidence_level=r["confidence_level"], notes=r["notes"],
                status=r["status"], started_at=r["started_at"], confirmed_at=r["confirmed_at"],
                is_locked=r["is_locked"], locked_at=r["locked_at"],
            ))
            existing_rating.add((eid, vid, bid))
            tally("ratings", "new")
        if not dry_run:
            session.commit()

        # ---- 7. progress_tracking ----
        existing_progress = {e for (e,) in session.query(ProgressTracking.evaluator_id).all()}
        p_rows = _rows(ecur, """
            SELECT e.evaluator_code, pt.total_assigned, pt.completed,
                   lv.filename AS last_filename, pt.last_activity
            FROM progress_tracking pt
            JOIN evaluators e ON e.id = pt.evaluator_id
            LEFT JOIN videos lv ON lv.id = pt.last_video_id""")
        for r in p_rows:
            eid = eval_id_by_code.get(r["evaluator_code"])
            if eid is None:
                tally("progress", "err"); continue
            if not dry_run and eid in existing_progress:
                tally("progress", "skip"); continue
            if dry_run:
                tally("progress", "new"); continue
            session.add(ProgressTracking(
                evaluator_id=eid, total_assigned=r["total_assigned"], completed=r["completed"],
                last_video_id=video_id_by_name.get(r["last_filename"]),
                last_activity=r["last_activity"],
            ))
            existing_progress.add(eid)
            tally("progress", "new")
        if not dry_run:
            session.commit()

        result = runner.summary()

    ecur.close()
    econn.close()

    print("== Importador de evaluación humana (desde guardia_tic_eval) ==")
    print(f"  modo: {'DRY-RUN (sin escritura)' if dry_run else 'APPLY'} | job_id: {result['job_id']}")
    for section in ("groups", "evaluators", "variants", "variant_ai",
                    "assignments", "ratings", "progress"):
        c = counts.get(section, {"new": 0, "skip": 0, "err": 0})
        print(f"  {section:12s} nuevos={c['new']:5d} omitidos={c['skip']:5d} errores={c['err']}")
    result["sections"] = counts
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description="Importa evaluación humana desde guardia_tic_eval")
    g = parser.add_mutually_exclusive_group(required=True)
    g.add_argument("--dry-run", action="store_true")
    g.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    run(dry_run=args.dry_run)


if __name__ == "__main__":
    main()
