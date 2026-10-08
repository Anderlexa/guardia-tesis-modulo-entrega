"""Comparación agregada Gemini vs IA local (lotes batch + runs manuales)."""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from config import settings
from core.category_catalog import slug_to_spanish_label

from .experiment_registry import (
    OFFICIAL_EXPERIMENTS,
    list_experiments,
    load_experiment_results,
    parse_lot_id,
)


def _aggregate_experiment(eid: str) -> dict[str, Any] | None:
    data = load_experiment_results(eid)
    if not data or not data.get("summary"):
        return None
    summary = data["summary"]
    meta = next((m for m in list_experiments() if m["experiment_id"] == eid), {})
    return {
        "experiment_id": eid,
        "display_name": meta.get("display_name") or OFFICIAL_EXPERIMENTS.get(eid, {}).get("display_name", eid),
        "n_frames": data.get("n_frames") or meta.get("n_frames"),
        "model_provider": data.get("model_provider") or "gemini",
        "model_name": data.get("model_name"),
        "prompt_version": data.get("prompt_version"),
        "status": data.get("status"),
        "accuracy_pct": summary.get("accuracy_pct"),
        "accuracy_canonical_pct": summary.get("accuracy_canonical_pct"),
        "correct": summary.get("correct"),
        "total": summary.get("total"),
        "failed": summary.get("failed"),
        "avg_processing_time_sec": summary.get("avg_processing_time_sec"),
        "per_class": summary.get("per_class") or {},
        "run_config": data.get("run_config"),
        "lot_number": meta.get("lot_number") or (parse_lot_id(eid) or (None, None))[1],
    }


def _experiments_by_provider(provider: str) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for meta in list_experiments():
        eid = meta["experiment_id"]
        block = _aggregate_experiment(eid)
        if not block or block.get("model_provider") != provider:
            continue
        block["is_baseline"] = meta.get("role") == "reference"
        block["role"] = meta.get("role")
        out.append(block)
    out.sort(key=lambda x: (x.get("n_frames") or 0, x.get("lot_number") or 0))
    return out


def _pairwise_same_n(
    gemini_lots: list[dict[str, Any]],
    local_lots: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Compara último lote completo Gemini vs local por cada N."""
    pairs: list[dict[str, Any]] = []
    for n in settings.SUPPORTED_N:
        g_candidates = [
            x for x in gemini_lots
            if x.get("n_frames") == n and x.get("status") == "completed"
        ]
        l_candidates = [
            x for x in local_lots
            if x.get("n_frames") == n and x.get("status") == "completed"
        ]
        g = g_candidates[-1] if g_candidates else None
        l = l_candidates[-1] if l_candidates else None
        if not g and not l:
            continue
        delta = None
        if g and l and g.get("accuracy_pct") is not None and l.get("accuracy_pct") is not None:
            delta = round(float(l["accuracy_pct"]) - float(g["accuracy_pct"]), 2)
        pairs.append({
            "n_frames": n,
            "gemini": g,
            "local": l,
            "accuracy_delta_local_minus_gemini_pct": delta,
        })
    return pairs


def _scan_runs_by_provider(provider: str, *, limit: int = 2000) -> dict[str, Any]:
    from backend.services import list_runs_service

    runs = list_runs_service(limit=limit, provider=provider).get("runs") or []
    total = len(runs)
    with_match = [r for r in runs if r.get("category_match") is not None]
    correct = sum(1 for r in with_match if r.get("category_match") is True)

    by_n: dict[int, dict[str, int]] = defaultdict(lambda: {"total": 0, "correct": 0, "evaluated": 0})
    for r in runs:
        n = r.get("n_requested")
        if isinstance(n, int):
            by_n[n]["total"] += 1
            if r.get("category_match") is not None:
                by_n[n]["evaluated"] += 1
                if r.get("category_match"):
                    by_n[n]["correct"] += 1

    by_n_out: dict[str, Any] = {}
    for n_key, counts in sorted(by_n.items()):
        ev = counts["evaluated"]
        by_n_out[str(n_key)] = {
            **counts,
            "accuracy_pct": round(100.0 * counts["correct"] / ev, 2) if ev else None,
        }

    return {
        "provider": provider,
        "total_runs": total,
        "evaluated_runs": len(with_match),
        "correct": correct,
        "accuracy_pct": round(100.0 * correct / len(with_match), 2) if with_match else None,
        "by_n": by_n_out,
    }


def compare_ai_providers() -> dict[str, Any]:
    """Resumen para pestaña Gemini vs IA local."""
    gemini_lots = _experiments_by_provider("gemini")
    local_lots = _experiments_by_provider("local")
    local_ready = any(
        x.get("status") == "completed" and (x.get("total") or 0) >= 250
        for x in local_lots
    )

    return {
        "gemini_batch": {
            "label": "Gemini · lotes batch (250 clips)",
            "experiments": gemini_lots,
        },
        "local_batch": {
            "label": f"IA local · lotes batch ({settings.OLLAMA_MODEL})",
            "experiments": local_lots,
            "ready_for_thesis": local_ready,
        },
        "pairwise_by_n": _pairwise_same_n(gemini_lots, local_lots),
        "gemini_manual": {
            "label": "Gemini · análisis individuales",
            **_scan_runs_by_provider("gemini"),
        },
        "local_manual": {
            "label": "IA local · análisis individuales",
            **_scan_runs_by_provider("local"),
        },
        "category_labels": {
            slug: slug_to_spanish_label(slug)
            for slug in (
                "disparos",
                "incendios_provocados",
                "accidentes_transito",
                "peleas",
                "robos",
            )
        },
        "comparison_file": str(settings.BATCH_COMPARISON_DIR / "gemini_vs_local.json"),
    }
