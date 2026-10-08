"""Descubrimiento de clips del dataset batch (6×50 = 300)."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path

from config import settings
from core import get_logger

from .category_match import category_from_folder_name, ground_truth_eval_from_folder


_logger = get_logger(__name__)


@dataclass(frozen=True)
class BatchClipItem:
    """Un clip del lote con su categoría ground-truth."""

    index: int
    filename: str
    filepath: str
    folder_name: str
    ground_truth_category: str
    ground_truth_eval_category: str


def resolve_batch_root(root: Path | None = None) -> Path:
    """Ruta base del dataset; crea el directorio si no existe."""
    base = (root or settings.BATCH_CLIPS_ROOT).resolve()
    base.mkdir(parents=True, exist_ok=True)
    return base


def discover_batch_clips(root: Path | None = None) -> list[BatchClipItem]:
    """Recorre subcarpetas de categoría y lista todos los ``.mp4``."""
    base = resolve_batch_root(root)
    items: list[BatchClipItem] = []
    idx = 0

    if not base.is_dir():
        _logger.warning("Directorio batch inexistente: %s", base)
        return items

    for folder in sorted(base.iterdir(), key=lambda p: p.name.lower()):
        if not folder.is_dir():
            continue
        ground = category_from_folder_name(folder.name)
        ground_eval = ground_truth_eval_from_folder(folder.name)
        for video in sorted(folder.glob("*.mp4"), key=lambda p: p.name.lower()):
            idx += 1
            items.append(
                BatchClipItem(
                    index=idx,
                    filename=video.name,
                    filepath=str(video.resolve()),
                    folder_name=folder.name,
                    ground_truth_category=ground,
                    ground_truth_eval_category=ground_eval,
                )
            )

    _logger.info(
        "Catálogo batch: %d clips en %s (%d carpetas)",
        len(items),
        base,
        len({i.folder_name for i in items}),
    )
    return items


def catalog_to_dicts(items: list[BatchClipItem]) -> list[dict]:
    return [asdict(item) for item in items]
