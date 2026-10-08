"""Métricas agregadas para lotes batch (sin alterar resultados históricos en disco)."""

from __future__ import annotations

from typing import Any

from core.category_catalog import (
    EVAL_CATEGORY_SLUGS,
    canonicalize_for_metrics,
    categories_match,
    categories_match_canonical,
    slug_to_eval_slug,
)


def _slug_from_item(item: dict[str, Any], *, field: str) -> str:
    val = item.get(field)
    if val is None:
        return ""
    return str(val).strip()


def compute_confusion_matrix(
    items: list[dict[str, Any]],
    *,
    match_key: str = "category_match_canonical",
) -> dict[str, dict[str, int]]:
    """Matriz filas=GT, columnas=predicción (solo ítems exitosos con match_key falso o verdadero)."""
    labels = list(EVAL_CATEGORY_SLUGS)
    matrix: dict[str, dict[str, int]] = {
        gt: {pred: 0 for pred in labels} for gt in labels
    }
    for item in items:
        if not item.get("success"):
            continue
        gt = canonicalize_for_metrics(
            item.get("ground_truth_eval_category") or item.get("ground_truth_category")
        )
        pred = canonicalize_for_metrics(
            item.get("categoria_normalizada") or item.get("predicted_category_slug")
        )
        if gt not in matrix:
            matrix[gt] = {pred: 0 for pred in labels}
        if pred not in matrix[gt]:
            matrix[gt][pred] = 0
        matrix[gt][pred] = matrix[gt].get(pred, 0) + 1
    return matrix


def top_confusion_pairs(
    matrix: dict[str, dict[str, int]],
    *,
    limit: int = 10,
) -> list[dict[str, Any]]:
    """Pares GT→pred más frecuentes con predicción incorrecta."""
    pairs: list[tuple[str, str, int]] = []
    for gt, row in matrix.items():
        for pred, count in row.items():
            if count and gt != pred:
                pairs.append((gt, pred, count))
    pairs.sort(key=lambda x: -x[2])
    return [
        {"ground_truth": gt, "predicted": pred, "count": count}
        for gt, pred, count in pairs[:limit]
    ]


def _per_class_breakdown(
    items: list[dict[str, Any]],
    category_field: str,
) -> dict[str, dict[str, float | int]]:
    by_class: dict[str, dict[str, int]] = {}
    for item in items:
        cat = item.get(category_field) or "unknown"
        bucket = by_class.setdefault(cat, {"total": 0, "correct": 0, "incorrect": 0, "failed": 0})
        bucket["total"] += 1
        if not item.get("success"):
            bucket["failed"] += 1
        elif item.get("category_match_canonical") or item.get("category_match"):
            bucket["correct"] += 1
        else:
            bucket["incorrect"] += 1
    out: dict[str, dict[str, float | int]] = {}
    for cat, counts in by_class.items():
        denom = counts["total"] or 1
        out[cat] = {**counts, "accuracy_pct": round(100.0 * counts["correct"] / denom, 2)}
    return out


def compute_batch_summary(items: list[dict[str, Any]]) -> dict[str, Any]:
    """Resumen agregado de un lote (legacy por carpeta + v2 eval)."""
    total = len(items)
    succeeded = sum(1 for i in items if i.get("success"))
    failed = total - succeeded
    correct = sum(1 for i in items if i.get("category_match_canonical") or i.get("category_match"))
    incorrect = succeeded - correct
    times = [
        float(i["processing_time_sec"])
        for i in items
        if i.get("success") and isinstance(i.get("processing_time_sec"), (int, float))
    ]
    avg_time = sum(times) / len(times) if times else 0.0
    accuracy_pct = round(100.0 * correct / total, 2) if total else 0.0
    base = {
        "total": total,
        "succeeded": succeeded,
        "failed": failed,
        "correct": correct,
        "incorrect": incorrect,
        "accuracy_pct": accuracy_pct,
        "avg_processing_time_sec": round(avg_time, 3),
        "per_class": _per_class_breakdown(items, "ground_truth_category"),
        "per_class_eval": _per_class_breakdown(items, "ground_truth_eval_category"),
    }
    return enrich_batch_summary(items, base)


def enrich_batch_summary(items: list[dict[str, Any]], base: dict[str, Any]) -> dict[str, Any]:
    """Extiende el resumen con exactitud canonizada, matriz y métricas por N."""
    total = len(items)
    succeeded = sum(1 for i in items if i.get("success"))
    canonical_correct = sum(1 for i in items if i.get("category_match_canonical"))
    strict_correct = sum(1 for i in items if i.get("category_match_strict"))

    by_n: dict[int, dict[str, Any]] = {}
    for item in items:
        n = item.get("n_frames")
        if n is None:
            continue
        try:
            n_key = int(n)
        except (TypeError, ValueError):
            continue
        bucket = by_n.setdefault(
            n_key,
            {"total": 0, "correct": 0, "correct_canonical": 0, "correct_strict": 0},
        )
        bucket["total"] += 1
        if item.get("category_match"):
            bucket["correct"] += 1
        if item.get("category_match_canonical"):
            bucket["correct_canonical"] += 1
        if item.get("category_match_strict"):
            bucket["correct_strict"] += 1

    per_n_pct: dict[str, dict[str, float | int]] = {}
    for n_key, counts in sorted(by_n.items()):
        denom = counts["total"] or 1
        per_n_pct[str(n_key)] = {
            **counts,
            "accuracy_pct": round(100.0 * counts["correct"] / denom, 2),
            "accuracy_canonical_pct": round(100.0 * counts["correct_canonical"] / denom, 2),
            "accuracy_strict_pct": round(100.0 * counts["correct_strict"] / denom, 2),
        }

    matrix = compute_confusion_matrix(items)
    out = dict(base)
    out["accuracy_canonical_pct"] = (
        round(100.0 * canonical_correct / total, 2) if total else 0.0
    )
    out["correct_canonical"] = canonical_correct
    out["accuracy_strict_pct"] = (
        round(100.0 * strict_correct / total, 2) if total else 0.0
    )
    out["correct_strict"] = strict_correct
    out["confusion_matrix_canonical"] = matrix
    out["top_confusions_canonical"] = top_confusion_pairs(matrix)
    out["per_n"] = per_n_pct
    return out


def match_flags_for_item(
    ground_truth_slug: str,
    model_output: dict[str, Any],
    *,
    ground_truth_eval_slug: str | None = None,
) -> dict[str, bool]:
    """Calcula banderas de acierto (taxonomía v2 para métricas)."""
    gt_eval = ground_truth_eval_slug or slug_to_eval_slug(ground_truth_slug)
    predicted_slug = model_output.get("category_slug")
    predicted_norm = model_output.get("categoria_normalizada") or model_output.get("category")
    canonical_match = categories_match_canonical(gt_eval, predicted_norm)
    return {
        "category_match": canonical_match,
        "category_match_canonical": canonical_match,
        "category_match_strict": categories_match(gt_eval, predicted_slug),
    }
