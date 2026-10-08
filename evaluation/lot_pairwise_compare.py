"""Comparación video a video entre dos lotes (mismo precompute / mismo dataset)."""

from __future__ import annotations

from typing import Any

from core.category_catalog import slug_to_spanish_label
from evaluation.category_match import normalize_to_slug
from evaluation.experiment_registry import load_experiment_results, validate_experiment_id


def _pred_label(item: dict[str, Any]) -> str:
    return str(
        item.get("categoria_normalizada")
        or item.get("predicted_category_normalized")
        or item.get("predicted_category")
        or "—"
    )


def _items_by_video(data: dict[str, Any]) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for row in data.get("items") or []:
        if not isinstance(row, dict):
            continue
        vf = row.get("video_filename") or row.get("filename")
        if vf:
            out[str(vf)] = row
    return out


def compare_lot_pair(
    gemini_experiment_id: str,
    local_experiment_id: str,
    *,
    match_filter: str | None = None,
    category: str | None = None,
    limit: int = 500,
    offset: int = 0,
) -> dict[str, Any]:
    """Alinea dos lotes por ``video_filename`` y devuelve filas comparativas."""
    gid = validate_experiment_id(gemini_experiment_id.strip())
    lid = validate_experiment_id(local_experiment_id.strip())

    gdata = load_experiment_results(gid)
    ldata = load_experiment_results(lid)
    if not gdata or not ldata:
        raise KeyError("Faltan results.json en uno o ambos lotes.")

    gmap = _items_by_video(gdata)
    lmap = _items_by_video(ldata)
    common = sorted(set(gmap.keys()) & set(lmap.keys()))

    cat_filter: str | None = None
    if category:
        cat_filter, _, _ = normalize_to_slug(category)

    rows: list[dict[str, Any]] = []
    for vf in common:
        g = gmap[vf]
        l = lmap[vf]
        gt = g.get("ground_truth_category") or l.get("ground_truth_category")
        if cat_filter:
            gt_slug, _, _ = normalize_to_slug(gt)
            if gt_slug != cat_filter:
                continue

        g_ok = bool(g.get("category_match"))
        l_ok = bool(l.get("category_match"))
        agreement = (
            g.get("predicted_category_slug") == l.get("predicted_category_slug")
            and g.get("success")
            and l.get("success")
        )

        if match_filter == "both_ok" and not (g_ok and l_ok):
            continue
        if match_filter == "gemini_only" and not (g_ok and not l_ok):
            continue
        if match_filter == "local_only" and not (l_ok and not g_ok):
            continue
        if match_filter == "disagree" and agreement:
            continue
        if match_filter == "both_fail" and not (not g_ok and not l_ok):
            continue

        rows.append(
            {
                "video_filename": vf,
                "ground_truth_category": gt,
                "ground_truth_label": slug_to_spanish_label(
                    normalize_to_slug(gt)[0]
                ),
                "gemini": {
                    "clip_id": g.get("clip_id"),
                    "category": _pred_label(g),
                    "category_slug": g.get("predicted_category_slug"),
                    "category_match": g_ok,
                    "confianza": g.get("confianza"),
                    "success": g.get("success"),
                    "collage_path": g.get("collage_path"),
                },
                "local": {
                    "clip_id": l.get("clip_id"),
                    "category": _pred_label(l),
                    "category_slug": l.get("predicted_category_slug"),
                    "category_match": l_ok,
                    "confianza": l.get("confianza"),
                    "success": l.get("success"),
                    "collage_path": l.get("collage_path"),
                },
                "providers_agree": agreement,
                "gemini_match": g_ok,
                "local_match": l_ok,
            }
        )

    total_filtered = len(rows)
    page = rows[offset : offset + limit] if limit > 0 else rows[offset:]

    gs = gdata.get("summary") or {}
    ls = ldata.get("summary") or {}

    both_ok = sum(1 for r in rows if r["gemini_match"] and r["local_match"])
    gemini_only = sum(1 for r in rows if r["gemini_match"] and not r["local_match"])
    local_only = sum(1 for r in rows if r["local_match"] and not r["gemini_match"])
    neither = sum(1 for r in rows if not r["gemini_match"] and not r["local_match"])
    disagree = sum(1 for r in rows if not r["providers_agree"])

    return {
        "gemini_experiment_id": gid,
        "local_experiment_id": lid,
        "n_frames": gdata.get("n_frames") or ldata.get("n_frames"),
        "gemini_summary": {
            "accuracy_pct": gs.get("accuracy_pct"),
            "correct": gs.get("correct"),
            "total": gs.get("total"),
            "per_class": gs.get("per_class"),
            "prompt_version": gdata.get("prompt_version"),
        },
        "local_summary": {
            "accuracy_pct": ls.get("accuracy_pct"),
            "correct": ls.get("correct"),
            "total": ls.get("total"),
            "per_class": ls.get("per_class"),
            "prompt_version": ldata.get("prompt_version"),
        },
        "pairwise_stats": {
            "videos_aligned": len(common),
            "both_correct": both_ok,
            "gemini_only_correct": gemini_only,
            "local_only_correct": local_only,
            "both_wrong": neither,
            "prediction_disagree": disagree,
            "accuracy_delta_local_minus_gemini_pct": (
                round(float(ls.get("accuracy_pct", 0)) - float(gs.get("accuracy_pct", 0)), 2)
                if gs.get("accuracy_pct") is not None and ls.get("accuracy_pct") is not None
                else None
            ),
        },
        "rows": page,
        "pagination": {
            "offset": offset,
            "limit": limit,
            "total": total_filtered,
            "has_more": offset + len(page) < total_filtered,
        },
        "category_labels": {
            slug: slug_to_spanish_label(slug)
            for slug in (
                "disparos",
                "incendios_provocados",
                "accidentes_transito",
                "peleas",
                "robos",
                "indeterminada",
            )
        },
    }
