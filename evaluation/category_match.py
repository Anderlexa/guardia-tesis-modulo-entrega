"""Compatibilidad batch: delega en ``core.category_catalog``."""

from core.category_catalog import (
    CANONICAL_CATEGORY_SLUGS,
    EVAL_CATEGORY_SLUGS,
    TAXONOMY_VERSION,
    canonicalize_for_metrics,
    categories_match,
    categories_match_canonical,
    category_from_folder_name,
    ground_truth_eval_from_folder,
    normalize_to_slug,
    slug_to_eval_slug,
    slug_to_spanish_label,
)

# Alias histórico usado por batch_runner.
normalize_category = normalize_to_slug

__all__ = [
    "CANONICAL_CATEGORY_SLUGS",
    "EVAL_CATEGORY_SLUGS",
    "TAXONOMY_VERSION",
    "canonicalize_for_metrics",
    "categories_match",
    "categories_match_canonical",
    "category_from_folder_name",
    "ground_truth_eval_from_folder",
    "normalize_category",
    "normalize_to_slug",
    "slug_to_eval_slug",
    "slug_to_spanish_label",
]
