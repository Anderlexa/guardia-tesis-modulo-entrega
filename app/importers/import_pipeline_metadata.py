r"""Importador de pipeline_metadata (una corrida del pipeline visual por clip_id).

Lee cada JSON en `data/processed/pipeline_metadata/*.json` y crea:
  - `processing_runs` (1 por clip_id), con arreglos de selección en JSONB.
  - `selected_frames` (filas normalizadas de `selected_frame_timeline`).
  - `processing_artifacts` (collage, metadata, timeline csv/png, frames).

Características:
  - Idempotente: si el `clip_id` ya existe, se omite.
  - Seguro: en --dry-run no escribe nada; solo cuenta y valida.
  - Saneo de NaN/Inf antes de persistir en JSONB.
  - Vincula cada clip a su `video_id` por el nombre de archivo del clip.

Por volumen (~5.6k JSON), por defecto NO calcula sha256 de artefactos ni los
verifica en disco (usar --stat-artifacts / --checksum si se desea).

Uso:
    $env:PYTHONIOENCODING = "utf-8"
    .\.venv\Scripts\python.exe -m app.importers.import_pipeline_metadata --dry-run
    .\.venv\Scripts\python.exe -m app.importers.import_pipeline_metadata --apply
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from app.config.settings import settings
from app.importers.base import ImportRunner
from app.models.media import (
    Video, ProcessingRun, SelectedFrame, ProcessingArtifact,
)
from app.utils.checksums import file_sha256, file_size_bytes
from app.utils.jsonsafe import clean_json, safe_float


def _video_filename_from_meta(meta: dict) -> str | None:
    clip_path = meta.get("clip_path")
    if clip_path:
        name = Path(clip_path.replace("\\", "/")).name
        if name:
            return name
    be = meta.get("batch_eval") or {}
    if be.get("video_filename"):
        return be["video_filename"]
    return None


def _artifact_specs(meta: dict) -> list[tuple[str, int, str]]:
    """Devuelve (artifact_type, position, abs_path) para cada artefacto."""
    specs: list[tuple[str, int, str]] = []
    single = {
        "collage": meta.get("collage_path"),
        "metadata_json": meta.get("metadata_path"),
        "motion_timeline_csv": meta.get("motion_timeline_csv_path"),
        "motion_timeline_png": meta.get("motion_timeline_png_path"),
    }
    for atype, path in single.items():
        if path:
            specs.append((atype, 0, path))
    for i, p in enumerate(meta.get("extracted_frame_paths") or [], start=1):
        if p:
            specs.append(("extracted_frame", i, p))
    for i, p in enumerate(meta.get("numbered_frame_paths") or [], start=1):
        if p:
            specs.append(("numbered_frame", i, p))
    return specs


def run(dry_run: bool, checksum: bool = False, stat_artifacts: bool = False,
        limit: int | None = None) -> dict:
    src = settings.pipeline_metadata_dir
    if not src.exists():
        raise FileNotFoundError(f"No existe el directorio: {src}")

    json_files = sorted(p for p in src.glob("*.json"))
    if limit:
        json_files = json_files[:limit]

    with ImportRunner(
        source_type="pipeline_metadata",
        source_path=str(src),
        target_domain="media",
        params={"checksum": checksum, "stat_artifacts": stat_artifacts,
                "limit": limit},
        dry_run=dry_run,
        record_items=False,  # ~5.6k elementos: se usan contadores + error_log
    ) as runner:
        session = runner.session

        existing_clip_ids = {c for (c,) in session.query(ProcessingRun.clip_id).all()}
        video_id_by_name = {n: i for (i, n) in session.query(Video.id, Video.filename).all()}

        no_video = 0
        processed = 0
        for jf in json_files:
            clip_id = jf.stem
            if clip_id in existing_clip_ids:
                runner.record("clip", clip_id, "skipped")
                continue

            try:
                with jf.open("r", encoding="utf-8") as fh:
                    meta = json.load(fh)  # json acepta NaN; se sanea luego
            except Exception as e:
                runner.record("clip", clip_id, "error", error_message=f"json: {e}")
                continue

            vfilename = _video_filename_from_meta(meta)
            video_id = video_id_by_name.get(vfilename) if vfilename else None
            if video_id is None:
                no_video += 1

            if dry_run:
                runner.record("clip", clip_id, "ok")
                existing_clip_ids.add(clip_id)
                continue

            try:
                pr = ProcessingRun(
                    clip_id=meta.get("clip_id") or clip_id,
                    video_id=video_id,
                    n_requested=meta.get("n_requested"),
                    selection_strategy=meta.get("selection_strategy"),
                    fallback_used=meta.get("fallback_used"),
                    fps=safe_float(meta.get("fps")),
                    frame_count=meta.get("frame_count"),
                    duration_sec=safe_float(meta.get("duration_sec")),
                    width=meta.get("width"),
                    height=meta.get("height"),
                    clip_path=meta.get("clip_path"),
                    collage_path=meta.get("collage_path"),
                    metadata_path=meta.get("metadata_path"),
                    motion_timeline_csv_path=meta.get("motion_timeline_csv_path"),
                    motion_timeline_png_path=meta.get("motion_timeline_png_path"),
                    selected_indices=clean_json(meta.get("selected_indices")),
                    selected_timestamps_sec=clean_json(meta.get("selected_timestamps_sec")),
                    motion_scores=clean_json(meta.get("motion_scores")),
                    selected_deltas=clean_json(meta.get("selected_deltas")),
                    selected_prominences=clean_json(meta.get("selected_prominences")),
                    processing_time_sec=safe_float(meta.get("processing_time_sec")),
                    processing_timings_sec=clean_json(meta.get("processing_timings_sec")),
                    operator_validation=clean_json(meta.get("operator_validation")),
                    batch_eval=clean_json(meta.get("batch_eval")),
                )
                session.add(pr)
                session.flush()

                for fr in (meta.get("selected_frame_timeline") or []):
                    session.add(SelectedFrame(
                        processing_run_id=pr.id,
                        position=fr.get("position"),
                        frame_index=fr.get("frame_index"),
                        timestamp_sec=safe_float(fr.get("timestamp_sec")),
                        motion_score=safe_float(fr.get("motion_score")),
                    ))

                seen_keys: set[tuple[str, int]] = set()
                for atype, pos, apath in _artifact_specs(meta):
                    key = (atype, pos)
                    if key in seen_keys:
                        continue
                    seen_keys.add(key)
                    exists = True
                    size = None
                    sha = None
                    if stat_artifacts or checksum:
                        exists = Path(apath).is_file()
                        if exists:
                            size = file_size_bytes(apath)
                            if checksum:
                                sha = file_sha256(apath)
                    session.add(ProcessingArtifact(
                        processing_run_id=pr.id,
                        artifact_type=atype,
                        position=pos,
                        abs_path=apath,
                        sha256=sha,
                        size_bytes=size,
                        exists_on_disk=exists,
                    ))

                existing_clip_ids.add(clip_id)
                runner.record("clip", clip_id, "ok")
                processed += 1
                if processed % 500 == 0:
                    session.commit()
                    print(f"  ... {processed} corridas importadas")
            except Exception as e:
                session.rollback()
                runner.record("clip", clip_id, "error", error_message=str(e))

        result = runner.summary()
        result["no_video_link"] = no_video

    print("== Importador de pipeline_metadata ==")
    print(f"  modo:         {'DRY-RUN (sin escritura)' if dry_run else 'APPLY'}")
    print(f"  job_id:       {result['job_id']}")
    print(f"  archivos:     {result['total']}")
    print(f"  importados:   {result['imported']}")
    print(f"  omitidos:     {result['skipped']}")
    print(f"  errores:      {result['errors']}")
    print(f"  sin video FK: {result['no_video_link']} (clips fuera del dataset canónico)")
    if result["error_messages"]:
        print("  primeros errores:")
        for m in result["error_messages"]:
            print(f"    - {m}")
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description="Importa pipeline_metadata")
    g = parser.add_mutually_exclusive_group(required=True)
    g.add_argument("--dry-run", action="store_true")
    g.add_argument("--apply", action="store_true")
    parser.add_argument("--checksum", action="store_true",
                        help="Calcula sha256 de cada artefacto (lento)")
    parser.add_argument("--stat-artifacts", action="store_true",
                        help="Verifica existencia y tamaño de cada artefacto")
    parser.add_argument("--limit", type=int, default=None,
                        help="Procesa solo los primeros N JSON (pruebas)")
    args = parser.parse_args()

    run(dry_run=args.dry_run, checksum=args.checksum,
        stat_artifacts=args.stat_artifacts, limit=args.limit)


if __name__ == "__main__":
    main()
