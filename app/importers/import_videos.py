r"""Importador de los 300 videos canónicos (dataset UCF-Crime).

Lee `data/raw_clips/clips 5 segundos/<carpeta legacy>/*.mp4` y crea filas en
`videos` (+ `video_files` con ruta absoluta, sha256 y tamaño). Los binarios NO
se copian a la base: solo metadata.

- Idempotente: si el video ya existe (por filename) se omite.
- Seguro: en --dry-run no escribe nada; solo cuenta y valida archivos.
- Trazable: registra un ImportJob (salvo en dry-run).

Uso:
    $env:PYTHONIOENCODING = "utf-8"
    .\.venv\Scripts\python.exe -m app.importers.import_videos --dry-run
    .\.venv\Scripts\python.exe -m app.importers.import_videos --apply
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from app.config.settings import settings, FOLDER_TO_GT_V2
from app.importers.base import ImportRunner
from app.models.media import Video, VideoFile
from app.utils.checksums import file_sha256, file_size_bytes


def _gt_legacy(folder_name: str) -> str:
    return folder_name.replace("clips ", "").replace(" ", "_").lower()


def _relative_path(folder_name: str, filename: str) -> str:
    return f"clips 5 segundos/{folder_name}/{filename}"


def _video_url(folder_name: str, filename: str) -> str:
    folder_enc = folder_name.replace(" ", "%20")
    return f"/artifacts/clips/clips%205%20segundos/{folder_enc}/{filename}"


def run(dry_run: bool, compute_checksum: bool = True) -> dict:
    root = settings.raw_clips_dir
    if not root.exists():
        raise FileNotFoundError(f"No existe el directorio de clips: {root}")

    with ImportRunner(
        source_type="videos",
        source_path=str(root),
        target_domain="media",
        params={"compute_checksum": compute_checksum},
        dry_run=dry_run,
    ) as runner:
        session = runner.session

        # Índice de existentes para idempotencia (una sola consulta).
        existing = {f for (f,) in session.query(Video.filename).all()}

        for folder_name, gt_v2 in FOLDER_TO_GT_V2.items():
            folder_path = root / folder_name
            if not folder_path.exists():
                runner.record("folder", folder_name, "error",
                              error_message="carpeta no encontrada")
                continue

            for video_file in sorted(folder_path.glob("*.mp4")):
                filename = video_file.name
                if filename in existing:
                    runner.record("video", filename, "skipped")
                    continue

                abs_path = str(video_file.resolve())
                if dry_run:
                    # Validar legibilidad sin calcular checksum (rápido).
                    ok = video_file.is_file()
                    runner.record("video", filename, "ok" if ok else "error",
                                  error_message=None if ok else "archivo ilegible")
                    if ok:
                        existing.add(filename)
                    continue

                video = Video(
                    filename=filename,
                    filepath_relative=_relative_path(folder_name, filename),
                    folder_name_legacy=folder_name,
                    ground_truth_legacy=_gt_legacy(folder_name),
                    ground_truth_v2=gt_v2,
                    video_url=_video_url(folder_name, filename),
                )
                session.add(video)
                session.flush()  # asigna video.id

                sha = file_sha256(abs_path) if compute_checksum else None
                size = file_size_bytes(abs_path)
                session.add(VideoFile(
                    video_id=video.id,
                    role="canonical_mp4",
                    abs_path=abs_path,
                    rel_path=_relative_path(folder_name, filename),
                    sha256=sha,
                    size_bytes=size,
                    mime_type="video/mp4",
                    exists_on_disk=True,
                ))
                existing.add(filename)
                runner.record("video", filename, "ok")

        result = runner.summary()

    print("== Importador de videos canónicos ==")
    print(f"  modo:     {'DRY-RUN (sin escritura)' if dry_run else 'APPLY'}")
    print(f"  job_id:   {result['job_id']}")
    print(f"  total:    {result['total']}")
    print(f"  nuevos:   {result['imported']}")
    print(f"  omitidos: {result['skipped']}")
    print(f"  errores:  {result['errors']}")
    if result["error_messages"]:
        print("  detalle errores:")
        for m in result["error_messages"]:
            print(f"    - {m}")
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description="Importa los 300 videos canónicos")
    g = parser.add_mutually_exclusive_group(required=True)
    g.add_argument("--dry-run", action="store_true", help="No escribe; solo reporta")
    g.add_argument("--apply", action="store_true", help="Escribe en la base")
    parser.add_argument("--no-checksum", action="store_true",
                        help="Omite el cálculo de sha256 (más rápido)")
    args = parser.parse_args()

    run(dry_run=args.dry_run, compute_checksum=not args.no_checksum)


if __name__ == "__main__":
    main()
