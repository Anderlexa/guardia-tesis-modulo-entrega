"""Comparación entre experimentos (baseline, N=3, N=6, N=9)."""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from core.category_catalog import CANONICAL_CATEGORY_SLUGS, slug_to_spanish_label

from .experiment_registry import load_experiment_results, list_experiments


def _confusion_matrix(items: list[dict[str, Any]]) -> dict[str, dict[str, int]]:
    pred_cols = list(CANONICAL_CATEGORY_SLUGS) + ["indeterminada", "_error"]
    matrix: dict[str, dict[str, int]] = {
        gt: {pred: 0 for pred in pred_cols}
        for gt in CANONICAL_CATEGORY_SLUGS
    }
    for row in items:
        gt = row.get("ground_truth_category") or "unknown"
        if gt not in matrix:
            continue
        if not row.get("success"):
            matrix[gt]["_error"] += 1
            continue
        pred = row.get("predicted_category_slug") or row.get("predicted_category_normalized") or "indeterminada"
        if pred not in matrix[gt]:
            pred = "indeterminada"
        matrix[gt][pred] = matrix[gt].get(pred, 0) + 1
    return matrix


def compare_experiments(
    *,
    video_filename: str | None = None,
) -> dict[str, Any]:
    """Comparación global y/o detalle de un video."""
    experiments_meta = list_experiments()
    per_experiment: dict[str, Any] = {}
    by_video: dict[str, dict[str, Any]] = defaultdict(dict)

    for meta in experiments_meta:
        eid = meta["experiment_id"]
        data = load_experiment_results(eid)
        if not data:
            per_experiment[eid] = {
                "experiment_id": eid,
                "display_name": meta.get("display_name"),
                "n_frames": meta.get("n_frames"),
                "has_results": False,
            }
            continue

        items = data.get("items") if isinstance(data.get("items"), list) else []
        summary = data.get("summary") or {}
        per_experiment[eid] = {
            "experiment_id": eid,
            "display_name": meta.get("display_name"),
            "n_frames": meta.get("n_frames"),
            "has_results": True,
            "status": data.get("status"),
            "summary": summary,
            "confusion_matrix": _confusion_matrix(items),
        }

        for row in items:
            fname = row.get("video_filename") or row.get("filename")
            if not fname:
                continue
            by_video[fname][eid] = {
                "experiment_id": eid,
                "n_frames": row.get("n_frames") or meta.get("n_frames"),
                "predicted_category_raw": row.get("predicted_category_raw") or row.get("predicted_category"),
                "predicted_category_normalized": row.get("predicted_category_normalized"),
                "predicted_category_slug": row.get("predicted_category_slug"),
                "category_match": row.get("category_match"),
                "confianza": row.get("confianza"),
                "justificacion_breve": row.get("justificacion_breve"),
                "normalization_corrected": row.get("normalization_corrected"),
                "clip_id": row.get("clip_id"),
                "success": row.get("success"),
            }

    global_comparison = []
    for meta in experiments_meta:
        eid = meta["experiment_id"]
        block = per_experiment.get(eid, {"experiment_id": eid, "has_results": False})
        if not block.get("summary"):
            continue
        data_full = load_experiment_results(eid) or {}
        global_comparison.append({
            "experiment_id": eid,
            "display_name": meta.get("display_name") or eid,
            "n_frames": meta.get("n_frames"),
            "lot_number": meta.get("lot_number"),
            "role": meta.get("role"),
            "model_provider": data_full.get("model_provider") or "gemini",
            "model_name": data_full.get("model_name"),
            "prompt_version": data_full.get("prompt_version"),
            "accuracy_pct": block["summary"].get("accuracy_pct"),
            "accuracy_canonical_pct": block["summary"].get("accuracy_canonical_pct"),
            "correct": block["summary"].get("correct"),
            "total": block["summary"].get("total"),
            "failed": block["summary"].get("failed"),
            "avg_processing_time_sec": block["summary"].get("avg_processing_time_sec"),
        })

    lots_n3 = [r for r in global_comparison if r.get("n_frames") == 3 and r.get("role") == "lot"]
    lots_n6 = [r for r in global_comparison if r.get("n_frames") == 6 and r.get("role") == "lot"]
    lots_n9 = [r for r in global_comparison if r.get("n_frames") == 9 and r.get("role") == "lot"]
    n_delta = _accuracy_delta_lots(lots_n3, lots_n6, lots_n9)
    latest_n3 = max(lots_n3, key=lambda r: r.get("lot_number") or 0) if lots_n3 else None
    n3_ref_delta = _accuracy_delta_ref(
        global_comparison,
        ref_id="baseline_N3",
        target_id=latest_n3["experiment_id"] if latest_n3 else None,
    )

    payload: dict[str, Any] = {
        "experiments": experiments_meta,
        "per_experiment": per_experiment,
        "global_comparison": global_comparison,
        "accuracy_delta_vs_baseline": n_delta,
        "accuracy_delta_exp_N3_vs_baseline_N3": n3_ref_delta,
        "video_count": len(by_video),
    }

    if video_filename:
        row = by_video.get(video_filename)
        if row:
            gt = None
            for eid, cell in row.items():
                if eid == "baseline":
                    pass
                res = load_experiment_results(eid)
                if res:
                    for it in res.get("items", []):
                        if (it.get("filename") or it.get("video_filename")) == video_filename:
                            gt = it.get("ground_truth_category")
                            break
            payload["video_detail"] = {
                "video_filename": video_filename,
                "ground_truth_category": gt,
                "ground_truth_label": slug_to_spanish_label(gt) if gt else None,
                "by_experiment": row,
            }
        else:
            payload["video_detail"] = None
    else:
        # Muestra videos con discordancia entre exp N3/N6/N9 y baseline
        disagreements = []
        for fname, cells in by_video.items():
            base = cells.get("baseline", {})
            base_pred = base.get("predicted_category_slug") or base.get("predicted_category_normalized")
            for eid, cur in cells.items():
                if eid == "baseline" or not cur:
                    continue
                cur_pred = cur.get("predicted_category_slug") or cur.get("predicted_category_normalized")
                if base_pred and cur_pred and base_pred != cur_pred:
                    disagreements.append({
                        "video_filename": fname,
                        "baseline": base_pred,
                        eid: cur_pred,
                    })
        payload["sample_disagreements"] = disagreements[:30]

    return payload


def _accuracy_delta_lots(
    lots_n3: list[dict[str, Any]],
    lots_n6: list[dict[str, Any]],
    lots_n9: list[dict[str, Any]],
) -> dict[str, Any]:
    def _latest(lots: list[dict[str, Any]]) -> dict[str, Any] | None:
        if not lots:
            return None
        return max(lots, key=lambda r: r.get("lot_number") or 0)

    latest = [x for x in (_latest(lots_n3), _latest(lots_n6), _latest(lots_n9)) if x]
    if not latest:
        return {}
    ids = tuple(r["experiment_id"] for r in latest)
    return {**_accuracy_delta(latest, *ids), "latest_by_n": latest}


def _accuracy_delta_ref(
    rows: list[dict[str, Any]],
    *,
    ref_id: str,
    target_id: str | None,
) -> dict[str, Any]:
    if not target_id:
        return {
            "reference_id": ref_id,
            "target_id": None,
            "reference_accuracy_pct": None,
            "target_accuracy_pct": None,
            "delta": None,
        }
    by_id = {r["experiment_id"]: r for r in rows}
    ref_acc = by_id.get(ref_id, {}).get("accuracy_pct")
    tgt_acc = by_id.get(target_id, {}).get("accuracy_pct")
    delta = round(tgt_acc - ref_acc, 2) if ref_acc is not None and tgt_acc is not None else None
    return {
        "reference_id": ref_id,
        "target_id": target_id,
        "reference_accuracy_pct": ref_acc,
        "target_accuracy_pct": tgt_acc,
        "delta": delta,
    }


def _accuracy_delta(
    rows: list[dict[str, Any]],
    *exp_ids: str,
) -> dict[str, Any]:
    by_id = {r["experiment_id"]: r for r in rows}
    base = by_id.get("baseline", {}).get("accuracy_pct")
    out: dict[str, Any] = {"baseline_accuracy_pct": base}
    for eid in exp_ids:
        acc = by_id.get(eid, {}).get("accuracy_pct")
        if base is not None and acc is not None:
            out[eid] = {"accuracy_pct": acc, "delta_vs_baseline": round(acc - base, 2)}
        else:
            out[eid] = {"accuracy_pct": acc, "delta_vs_baseline": None}
    pairs = []
    ids = list(exp_ids)
    for i, a in enumerate(ids):
        for b in ids[i + 1 :]:
            aa = by_id.get(a, {}).get("accuracy_pct")
            bb = by_id.get(b, {}).get("accuracy_pct")
            if aa is not None and bb is not None:
                pairs.append({f"{a}_vs_{b}": round(aa - bb, 2)})
    out["pairwise_deltas"] = pairs
    return out


def build_master_comparison_file() -> dict[str, Any]:
    return compare_experiments()
