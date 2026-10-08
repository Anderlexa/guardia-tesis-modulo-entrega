"""Repositorio de lectura de lotes/experimentos y resultados de IA (guardia_tic).

Expone los datos que hoy la HMI 8000 lee desde archivos (registry.json,
results.json) pero desde PostgreSQL. Pensado para cablearse de forma reversible
(detrás de un flag) sin cambiar las URLs de descarga de artefactos.

`active=True` usa la vista `v_active_ai_results` (overlay con prioridad), igual
que la vista que ven los evaluadores. `active=False` usa el baseline del lote.
"""
from __future__ import annotations

from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session


def list_experiments(session: Session) -> list[dict[str, Any]]:
    rows = session.execute(text("""
        SELECT b.experiment_id, b.lot_number, b.display_name, b.n_frames,
               b.model_provider, b.model_name, b.selection_strategy,
               b.total_items, b.accuracy_pct, b.status, b.batch_type
        FROM batches b
        ORDER BY b.lot_number NULLS FIRST, b.experiment_id
    """)).mappings().all()
    return [dict(r) for r in rows]


def get_experiment(session: Session, experiment_id: str) -> dict[str, Any] | None:
    row = session.execute(text("""
        SELECT b.experiment_id, b.lot_number, b.display_name, b.n_frames,
               b.model_provider, b.model_name, b.selection_strategy,
               b.total_items, b.accuracy_pct, b.status, b.batch_type
        FROM batches b WHERE b.experiment_id = :eid
    """), {"eid": experiment_id}).mappings().first()
    return dict(row) if row else None


def _items_query(active: bool) -> str:
    if active:
        # Una fila por (video, lote): overlay tiene prioridad sobre baseline.
        return """
            SELECT ar.id, v.filename AS video_filename, ar.clip_id,
                   ar.categoria_normalizada, ar.confianza,
                   ar.category_match_canonical, ar.ground_truth_category,
                   ar.success, ar.index_in_batch
            FROM v_active_ai_results ar
            JOIN videos v ON v.id = ar.video_id
            JOIN batches b ON b.id = ar.batch_id
            WHERE b.experiment_id = :eid
            ORDER BY ar.index_in_batch NULLS LAST, v.filename
        """
    # Baseline: solo resultados sin variante.
    return """
        SELECT ar.id, v.filename AS video_filename, ar.clip_id,
               ar.categoria_normalizada, ar.confianza,
               ar.category_match_canonical, ar.ground_truth_category,
               ar.success, ar.index_in_batch
        FROM ai_results ar
        JOIN videos v ON v.id = ar.video_id
        JOIN batches b ON b.id = ar.batch_id
        WHERE b.experiment_id = :eid AND ar.batch_variant_id IS NULL
        ORDER BY ar.index_in_batch NULLS LAST, v.filename
    """


def get_experiment_items(session: Session, experiment_id: str,
                         active: bool = True) -> list[dict[str, Any]]:
    rows = session.execute(text(_items_query(active)), {"eid": experiment_id}).mappings().all()
    out = []
    for r in rows:
        d = dict(r)
        if d.get("confianza") is not None:
            d["confianza"] = float(d["confianza"])
        out.append(d)
    return out


def get_experiment_summary(session: Session, experiment_id: str,
                           active: bool = True) -> dict[str, Any]:
    items = get_experiment_items(session, experiment_id, active=active)
    total = len(items)
    matched = sum(1 for i in items if i["category_match_canonical"])
    errors = sum(1 for i in items if not i["success"])
    by_category: dict[str, dict[str, int]] = {}
    for i in items:
        gt = i.get("ground_truth_category") or "(sin gt)"
        slot = by_category.setdefault(gt, {"total": 0, "matched": 0})
        slot["total"] += 1
        if i["category_match_canonical"]:
            slot["matched"] += 1
    accuracy_pct = round(100.0 * matched / total, 2) if total else None
    return {
        "experiment_id": experiment_id,
        "active": active,
        "total_items": total,
        "matched": matched,
        "errors": errors,
        "accuracy_pct": accuracy_pct,
        "by_category": by_category,
    }
