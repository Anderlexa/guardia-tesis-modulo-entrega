r"""Importador de resultados de IA por clip (items de cada results.json).

Para cada experimento (según registry.json) recorre los `items[]` de su archivo
de resultados y crea:
  - `ai_results` (predicción del modelo por video/lote/corrida),
  - `narratives` (antes/durante/después),
  - `evidences` (lista ordenada, con frame_ref si viene como "fN:...").

Vincula cada item a: video (por filename), batch (experiment_id), ai_run
(run_uid) y processing_run (clip_id).

- Idempotente: clave (batch, video, variante=None, run). Omite duplicados.
- Seguro: en --dry-run no escribe nada.
- Tolerante a variaciones entre lotes (baseline sin confianza, etc.).

Uso:
    $env:PYTHONIOENCODING = "utf-8"
    .\.venv\Scripts\python.exe -m app.importers.import_ai_results --dry-run
    .\.venv\Scripts\python.exe -m app.importers.import_ai_results --apply
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from app.config.settings import settings
from app.importers.base import ImportRunner
from app.models.batch import Batch, AiRun
from app.models.media import Video, ProcessingRun
from app.models.ai import AiResult, Narrative, Evidence
from app.utils.jsonsafe import safe_float

_EVIDENCE_PREFIX = re.compile(r"^\s*(f\d+)\s*:\s*(.*)$", re.IGNORECASE)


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


def _norm_category(item: dict) -> str:
    for key in ("categoria_normalizada", "predicted_category_normalized",
                "predicted_category_slug", "predicted_category_raw",
                "predicted_category"):
        v = item.get(key)
        if v:
            return str(v)[:100]
    return "sin_normalizar"


def _match_canonical(item: dict) -> bool:
    for key in ("category_match_canonical", "category_match_strict", "category_match"):
        if key in item and item[key] is not None:
            return bool(item[key])
    return False


def _split_evidence(text: str) -> tuple[str | None, str]:
    m = _EVIDENCE_PREFIX.match(text or "")
    if m:
        return m.group(1).lower(), m.group(2).strip()
    return None, (text or "").strip()


def run(dry_run: bool) -> dict:
    exp_root = settings.experiments_dir
    registry_path = exp_root / "registry.json"
    if not registry_path.exists():
        raise FileNotFoundError(f"No existe registry.json: {registry_path}")
    with registry_path.open("r", encoding="utf-8") as fh:
        experiments = json.load(fh).get("experiments", [])

    with ImportRunner(
        source_type="ai_results",
        source_path=str(exp_root),
        target_domain="ai",
        dry_run=dry_run,
        record_items=False,
    ) as runner:
        session = runner.session

        video_id_by_name = {n: i for (i, n) in session.query(Video.id, Video.filename).all()}
        batch_id_by_exp = {e: i for (i, e) in session.query(Batch.id, Batch.experiment_id).all()}
        run_id_by_uid = {u: i for (i, u) in session.query(AiRun.id, AiRun.run_uid).all()}
        run_id_by_batch: dict[int, int] = {}
        for rid, bid in session.query(AiRun.id, AiRun.batch_id).all():
            run_id_by_batch.setdefault(bid, rid)
        proc_id_by_clip = {c: i for (i, c) in
                           session.query(ProcessingRun.id, ProcessingRun.clip_id).all()}
        existing_keys = {
            (b, v, r) for (b, v, r) in
            session.query(AiResult.batch_id, AiResult.video_id, AiResult.ai_run_id).all()
        }

        no_video = 0
        processed = 0
        for entry in experiments:
            exp_id = entry.get("experiment_id")
            batch_db_id = batch_id_by_exp.get(exp_id)
            if not exp_id or batch_db_id is None:
                continue
            rp = _results_path(exp_root / exp_id)
            if rp is None:
                continue
            try:
                with rp.open("r", encoding="utf-8") as fh:
                    data = json.load(fh)
            except Exception as e:
                runner.record("experiment", exp_id, "error", error_message=f"json: {e}")
                continue

            items = data.get("items") or []
            for item in items:
                vfilename = item.get("video_filename") or item.get("filename")
                video_id = video_id_by_name.get(vfilename)
                if video_id is None:
                    no_video += 1
                    runner.record("item", f"{exp_id}:{vfilename}", "error",
                                  error_message="video no encontrado")
                    continue

                run_uid = item.get("batch_id")
                ai_run_id = (run_id_by_uid.get(run_uid)
                             or run_id_by_uid.get(exp_id)
                             or run_id_by_batch.get(batch_db_id))

                key = (batch_db_id, video_id, ai_run_id)
                if key in existing_keys:
                    runner.record("item", f"{exp_id}:{vfilename}", "skipped")
                    continue

                if dry_run:
                    existing_keys.add(key)
                    runner.record("item", f"{exp_id}:{vfilename}", "ok")
                    continue

                clip_id = item.get("clip_id") or ""
                timings = item.get("processing_timings_sec") or {}
                try:
                    ar = AiResult(
                        video_id=video_id,
                        batch_id=batch_db_id,
                        batch_variant_id=None,
                        ai_run_id=ai_run_id,
                        processing_run_id=proc_id_by_clip.get(clip_id),
                        index_in_batch=item.get("index"),
                        clip_id=clip_id,
                        collage_url=item.get("collage_url"),
                        video_url=item.get("video_url"),
                        ground_truth_category=(item.get("ground_truth_category")
                                               or item.get("ground_truth_eval_category")),
                        predicted_category_raw=(item.get("predicted_category_raw")
                                                or item.get("predicted_category")),
                        categoria_normalizada=_norm_category(item),
                        confianza=safe_float(item.get("confianza")),
                        justificacion_breve=item.get("justificacion_breve"),
                        trigger_frame_index=item.get("trigger_frame_index"),
                        category_match_canonical=_match_canonical(item),
                        normalization_corrected=bool(item.get("normalization_corrected") or False),
                        normalization_reason=item.get("normalization_reason"),
                        processing_time_sec=safe_float(item.get("processing_time_sec")),
                        visual_pipeline_sec=safe_float(
                            item.get("pipeline_sec") or timings.get("visual_pipeline_total_sec")),
                        ai_analysis_sec=safe_float(
                            item.get("ai_model_sec") or timings.get("ai_analysis_total_sec")),
                        selection_strategy=item.get("selection_strategy"),
                        reanalysis_of_clip_id=item.get("reanalysis_of_clip_id"),
                        processed_at=_parse_dt(item.get("processed_at") or item.get("timestamp")),
                        success=bool(item.get("success", True)),
                        error_message=item.get("error"),
                    )
                    session.add(ar)
                    session.flush()

                    nb = item.get("narrative_before")
                    nd = item.get("narrative_during")
                    na = item.get("narrative_after")
                    if nb or nd or na:
                        session.add(Narrative(
                            ai_result_id=ar.id,
                            narrative_before=nb, narrative_during=nd, narrative_after=na,
                        ))

                    for pos, ev in enumerate(item.get("evidences") or [], start=1):
                        if not isinstance(ev, str):
                            ev = json.dumps(ev, ensure_ascii=False)
                        frame_ref, desc = _split_evidence(ev)
                        session.add(Evidence(
                            ai_result_id=ar.id, position=pos,
                            frame_ref=frame_ref, description=desc or ev,
                        ))

                    existing_keys.add(key)
                    runner.record("item", f"{exp_id}:{vfilename}", "ok")
                    processed += 1
                    if processed % 1000 == 0:
                        session.commit()
                        print(f"  ... {processed} resultados importados")
                except Exception as e:
                    session.rollback()
                    runner.record("item", f"{exp_id}:{vfilename}", "error",
                                  error_message=str(e))

        result = runner.summary()
        result["no_video"] = no_video

    print("== Importador de resultados IA ==")
    print(f"  modo:        {'DRY-RUN (sin escritura)' if dry_run else 'APPLY'}")
    print(f"  job_id:      {result['job_id']}")
    print(f"  items:       {result['total']}")
    print(f"  importados:  {result['imported']}")
    print(f"  omitidos:    {result['skipped']}")
    print(f"  errores:     {result['errors']}")
    print(f"  sin video:   {result['no_video']}")
    if result["error_messages"]:
        print("  primeros errores:")
        for m in result["error_messages"]:
            print(f"    - {m}")
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description="Importa resultados IA + narrativas + evidencias")
    g = parser.add_mutually_exclusive_group(required=True)
    g.add_argument("--dry-run", action="store_true")
    g.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    run(dry_run=args.dry_run)


if __name__ == "__main__":
    main()
