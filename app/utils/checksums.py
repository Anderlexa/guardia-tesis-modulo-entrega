"""Checksums y metadata de archivos para video_files / processing_artifacts."""
from __future__ import annotations

import hashlib
from pathlib import Path


def file_sha256(path: str | Path, chunk_size: int = 1 << 20) -> str | None:
    """Calcula SHA-256 de un archivo. Devuelve None si no existe."""
    p = Path(path)
    if not p.is_file():
        return None
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(chunk_size), b""):
            h.update(chunk)
    return h.hexdigest()


def file_size_bytes(path: str | Path) -> int | None:
    """Devuelve el tamaño en bytes de un archivo, o None si no existe."""
    p = Path(path)
    if not p.is_file():
        return None
    return p.stat().st_size
