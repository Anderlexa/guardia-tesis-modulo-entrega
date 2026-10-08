"""Import AI results, narratives, and evidences from results.json + overlay."""
import json
import re
import sys
from pathlib import Path
from datetime import datetime, timezone

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from semantic_evaluation.config import EXPERIMENTS_DIR, LOTS
from semantic_evaluation.database.connection import get_session
from semantic_evaluation.database.models import (
    Batch, BatchVariant, Video, AiResult, Narrative, Evidence, ImportJob, ImportJobItem,
)


def _parse_dt(dt_str: str | None) -> datetime | None:
    if not dt_str:
        return None
    return datetime.fromisoformat(dt_str)


def _parse_evidence(ev_str: str) -> tuple[str | None, str]:
    """Parse 'f2:gran destello' -> ('f2', 'gran destello')."""
    match = re.match(r"^(f\d+):(.+)$", ev_str, re.IGNORECASE)
    if match:
        return match.group(1), match.group(2).strip()
    return None, ev_str.strip()


def _import_items_for_batch(session, batch: Batch, items: list, variant: BatchVariant | None = None):
    """Import a list of result items for a given batch."""
    imported = 0
    skipped = 0
    errors = []

    variant_id_val = variant.id if variant else None

    for item in items:
        video_filename = item.get("video_filename") or item.get("filename")
        if not video_filename:
            errors.append("Item without video_filename")
            continue

        video = session.query(Video).filter_by(filename=video_filename).first()
        if not video:
            errors.append(f"Video not found in DB: {video_filename}")
            continue

        existing = session.query(AiResult).filter_by(
            video_id=video.id,
            batch_id=batch.id,
            batch_variant_id=variant_id_val,
        ).first()
        if existing:
            skipped += 1
            continue

        timings = item.get("processing_timings_sec", {})

        ai_result = AiResult(
            video_id=video.id,
            batch_id=batch.id,
            batch_variant_id=variant_id_val,
            index_in_batch=item.get("index", 0),
            clip_id=item.get("clip_id", ""),
            collage_url=item.get("collage_url"),
            predicted_category_raw=item.get("predicted_category_raw"),
            categoria_normalizada=item.get("categoria_normalizada", "indeterminada"),
            confianza=item.get("confianza", 0.0),
            justificacion_breve=item.get("justificacion_breve"),
            trigger_frame_index=item.get("trigger_frame_index"),
            senales_json=item.get("senales") if isinstance(item.get("senales"), dict) else None,
            punt_json=item.get("punt") if isinstance(item.get("punt"), list) else None,
            category_match_canonical=item.get("category_match_canonical", False),
            normalization_corrected=item.get("normalization_corrected", False),
            normalization_reason=item.get("normalization_reason"),
            processing_time_sec=item.get("processing_time_sec"),
            visual_pipeline_sec=timings.get("visual_pipeline_total_sec"),
            ai_analysis_sec=timings.get("ai_analysis_total_sec"),
            selection_strategy=item.get("selection_strategy"),
            reanalysis_of_clip_id=item.get("reanalysis_of_clip_id"),
            processed_at=_parse_dt(item.get("processed_at") or item.get("timestamp")),
            success=item.get("success", True),
            error_message=item.get("error"),
        )
        session.add(ai_result)
        session.flush()

        # Narrative
        nb = item.get("narrative_before")
        nd = item.get("narrative_during")
        na = item.get("narrative_after")
        if nb or nd or na:
            narrative = Narrative(
                ai_result_id=ai_result.id,
                narrative_before=nb,
                narrative_during=nd,
                narrative_after=na,
            )
            session.add(narrative)

        # Evidences
        evidences_raw = item.get("evidences") or item.get("evidencias_clave") or []
        for pos, ev_str in enumerate(evidences_raw, start=1):
            frame_ref, desc = _parse_evidence(ev_str)
            evidence = Evidence(
                ai_result_id=ai_result.id,
                position=pos,
                frame_ref=frame_ref,
                description=desc,
            )
            session.add(evidence)

        imported += 1

    return imported, skipped, errors


def import_ai_results() -> dict:
    session = get_session()
    total_stats = {"imported": 0, "skipped": 0, "errors": []}

    try:
        for lot_key, lot_cfg in LOTS.items():
            exp_id = lot_cfg["experiment_id"]
            results_path = EXPERIMENTS_DIR / exp_id / "results.json"

            batch = session.query(Batch).filter_by(experiment_id=exp_id).first()
            if not batch:
                total_stats["errors"].append(f"Batch not found: {exp_id}")
                continue

            print(f"\n{'='*60}")
            print(f"Importing base results for: {exp_id}")
            print(f"{'='*60}")

            # Record import job
            job = ImportJob(
                source_type="results_json",
                source_path=str(results_path),
                batch_id=batch.id,
                status="running",
                started_at=datetime.now(timezone.utc),
            )
            session.add(job)
            session.flush()

            with open(results_path, "r", encoding="utf-8") as f:
                data = json.load(f)

            items = data.get("items", [])
            job.total_items = len(items)

            imported, skipped, errors = _import_items_for_batch(session, batch, items, variant=None)

            job.imported_items = imported
            job.skipped_items = skipped
            job.error_items = len(errors)
            job.status = "completed"
            job.finished_at = datetime.now(timezone.utc)
            if errors:
                job.error_log = "\n".join(errors[:50])

            total_stats["imported"] += imported
            total_stats["skipped"] += skipped
            total_stats["errors"].extend(errors)
            print(f"  Base: {imported} imported, {skipped} skipped, {len(errors)} errors")

            # Import variant overlay if applicable
            variant_id = lot_cfg.get("variant_id")
            if variant_id:
                variant = session.query(BatchVariant).filter_by(
                    batch_id=batch.id, variant_id=variant_id
                ).first()

                if variant:
                    overlay_path = EXPERIMENTS_DIR / exp_id / "variants" / variant_id / "overlay.json"
                    if overlay_path.exists():
                        print(f"\n  Importing overlay variant: {variant_id}")

                        job_v = ImportJob(
                            source_type="overlay_json",
                            source_path=str(overlay_path),
                            batch_id=batch.id,
                            variant_id=variant.id,
                            status="running",
                            started_at=datetime.now(timezone.utc),
                        )
                        session.add(job_v)
                        session.flush()

                        with open(overlay_path, "r", encoding="utf-8") as f:
                            overlay_data = json.load(f)

                        # overlay.json is a dict keyed by video_filename
                        overlay_items = list(overlay_data.values())
                        job_v.total_items = len(overlay_items)

                        imp_v, skip_v, err_v = _import_items_for_batch(
                            session, batch, overlay_items, variant=variant
                        )

                        job_v.imported_items = imp_v
                        job_v.skipped_items = skip_v
                        job_v.error_items = len(err_v)
                        job_v.status = "completed"
                        job_v.finished_at = datetime.now(timezone.utc)
                        if err_v:
                            job_v.error_log = "\n".join(err_v[:50])

                        total_stats["imported"] += imp_v
                        total_stats["skipped"] += skip_v
                        total_stats["errors"].extend(err_v)
                        print(f"  Overlay: {imp_v} imported, {skip_v} skipped, {len(err_v)} errors")
                    else:
                        print(f"  WARNING: Overlay file not found: {overlay_path}")

        session.commit()
        print(f"\n{'='*60}")
        print(f"TOTAL: {total_stats['imported']} imported, {total_stats['skipped']} skipped, {len(total_stats['errors'])} errors")
    except Exception as e:
        session.rollback()
        print(f"FATAL ERROR: {e}")
        raise
    finally:
        session.close()

    return total_stats


if __name__ == "__main__":
    import_ai_results()
