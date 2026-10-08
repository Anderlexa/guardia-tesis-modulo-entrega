"""Import batch and variant metadata into PostgreSQL."""
import json
import sys
from pathlib import Path
from datetime import datetime, timezone

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from semantic_evaluation.config import EXPERIMENTS_DIR, LOTS
from semantic_evaluation.database.connection import get_session
from semantic_evaluation.database.models import Batch, BatchVariant


def _parse_dt(dt_str: str | None) -> datetime | None:
    if not dt_str:
        return None
    return datetime.fromisoformat(dt_str)


def import_batches() -> dict:
    session = get_session()
    stats = {"batches_created": 0, "variants_created": 0, "skipped": 0}

    try:
        for lot_key, lot_cfg in LOTS.items():
            exp_id = lot_cfg["experiment_id"]
            results_path = EXPERIMENTS_DIR / exp_id / "results.json"

            existing = session.query(Batch).filter_by(experiment_id=exp_id).first()
            if existing:
                stats["skipped"] += 1
                print(f"  Batch '{exp_id}' already exists, skipping.")
                continue

            with open(results_path, "r", encoding="utf-8") as f:
                data = json.load(f)

            batch = Batch(
                experiment_id=exp_id,
                lot_number=lot_cfg["lot_number"],
                display_name=f"Lote {lot_cfg['lot_number']} - N={lot_cfg['n_frames']} - {lot_cfg['model_provider']}",
                n_frames=lot_cfg["n_frames"],
                model_provider=lot_cfg["model_provider"],
                model_name=lot_cfg["model_name"],
                prompt_version=lot_cfg["prompt_version"],
                taxonomy_version=data.get("taxonomy_version", "v2_incidentes_4clases"),
                selection_strategy=data.get("ai_documentation", {}).get("prompt_version", "unknown"),
                total_items=data["summary"]["total"],
                accuracy_pct=data["summary"]["accuracy_pct"],
                status="completed",
                started_at=_parse_dt(data.get("started_at")),
                finished_at=_parse_dt(data.get("finished_at")),
                metadata_json={
                    "ai_documentation": data.get("ai_documentation"),
                    "run_config": data.get("run_config"),
                    "summary": data.get("summary"),
                },
            )
            session.add(batch)
            session.flush()
            stats["batches_created"] += 1
            print(f"  Batch '{exp_id}' created (id={batch.id})")

            # Import variant if configured
            variant_id = lot_cfg.get("variant_id")
            if variant_id:
                variant_dir = EXPERIMENTS_DIR / exp_id / "variants" / variant_id
                manifest_path = variant_dir / "manifest.json"

                if manifest_path.exists():
                    with open(manifest_path, "r", encoding="utf-8") as f:
                        manifest = json.load(f)

                    bv = BatchVariant(
                        batch_id=batch.id,
                        variant_id=variant_id,
                        selection_strategy=manifest.get("selection_strategy_storage", manifest.get("selection_strategy", "")),
                        baseline_accuracy=manifest["baseline_accuracy_pct"],
                        variant_accuracy=manifest["variant_accuracy_pct"],
                        recovered=manifest["comparison"]["recovered"],
                        regressed=manifest["comparison"]["regressed"],
                        unchanged_fail=manifest["comparison"]["unchanged_fail"],
                        reanalyzed_count=manifest["comparison"]["reanalyzed_count"],
                        is_active_for_eval=True,
                        created_at=_parse_dt(manifest.get("created_at")) or datetime.now(timezone.utc),
                    )
                    session.add(bv)
                    stats["variants_created"] += 1
                    print(f"    Variant '{variant_id}' created (active_for_eval=True, accuracy={manifest['variant_accuracy_pct']}%)")
                else:
                    print(f"    WARNING: Variant manifest not found at {manifest_path}")

        session.commit()
        print(f"\nBatches: {stats['batches_created']} created, {stats['skipped']} skipped")
        print(f"Variants: {stats['variants_created']} created")
    except Exception as e:
        session.rollback()
        raise
    finally:
        session.close()

    return stats


if __name__ == "__main__":
    import_batches()
