"""KPIs y pruebas estadísticas para el análisis global."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd
from scipy import stats
from sklearn.metrics import (
    accuracy_score,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
)

from core.category_catalog import EVAL_CATEGORY_SLUGS


EVAL_LABELS = list(EVAL_CATEGORY_SLUGS)


def _safe_metrics(y_true: pd.Series, y_pred: pd.Series) -> dict[str, float | None]:
    mask = y_true.notna() & y_pred.notna()
    if not mask.any():
        return {
            "accuracy": None,
            "precision_macro": None,
            "recall_macro": None,
            "f1_macro": None,
        }
    yt = y_true[mask].astype(str)
    yp = y_pred[mask].astype(str)
    return {
        "accuracy": round(float(accuracy_score(yt, yp)), 4),
        "precision_macro": round(float(precision_score(yt, yp, average="macro", zero_division=0)), 4),
        "recall_macro": round(float(recall_score(yt, yp, average="macro", zero_division=0)), 4),
        "f1_macro": round(float(f1_score(yt, yp, average="macro", zero_division=0)), 4),
    }


def per_class_f1(y_true: pd.Series, y_pred: pd.Series) -> dict[str, float | None]:
    mask = y_true.notna() & y_pred.notna()
    if not mask.any():
        return {c: None for c in EVAL_LABELS}
    yt = y_true[mask].astype(str)
    yp = y_pred[mask].astype(str)
    out: dict[str, float | None] = {}
    for label in EVAL_LABELS:
        yt_bin = (yt == label).astype(int)
        yp_bin = (yp == label).astype(int)
        if yt_bin.sum() == 0 and yp_bin.sum() == 0:
            out[label] = None
        else:
            out[label] = round(float(f1_score(yt_bin, yp_bin, zero_division=0)), 4)
    return out


def confusion_dict(y_true: pd.Series, y_pred: pd.Series) -> dict[str, dict[str, int]]:
    mask = y_true.notna() & y_pred.notna()
    labels = EVAL_LABELS
    if not mask.any():
        return {gt: {pred: 0 for pred in labels} for gt in labels}
    yt = y_true[mask].astype(str)
    yp = y_pred[mask].astype(str)
    present = sorted(set(yt) | set(yp))
    cm = confusion_matrix(yt, yp, labels=present)
    matrix: dict[str, dict[str, int]] = {gt: {pred: 0 for pred in labels} for gt in labels}
    for i, gt in enumerate(present):
        for j, pred in enumerate(present):
            if gt in matrix and pred in matrix[gt]:
                matrix[gt][pred] = int(cm[i, j])
    return matrix


def timing_percentiles(series: pd.Series) -> dict[str, float | None]:
    clean = series.dropna()
    if clean.empty:
        return {k: None for k in ("p50", "p75", "p90", "p95", "p99", "mean", "std", "cv")}
    arr = clean.astype(float)
    return {
        "p50": round(float(np.percentile(arr, 50)), 3),
        "p75": round(float(np.percentile(arr, 75)), 3),
        "p90": round(float(np.percentile(arr, 90)), 3),
        "p95": round(float(np.percentile(arr, 95)), 3),
        "p99": round(float(np.percentile(arr, 99)), 3),
        "mean": round(float(arr.mean()), 3),
        "std": round(float(arr.std(ddof=1)) if len(arr) > 1 else 0.0, 3),
        "cv": round(float(arr.std(ddof=1) / arr.mean()) if arr.mean() else 0.0, 4),
    }


def lot_kpis(df: pd.DataFrame, lots_df: pd.DataFrame) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    ok = df[df["success"] == True]  # noqa: E712
    for lote_id, grp in ok.groupby("lote_id"):
        meta = lots_df[lots_df["lote_id"] == lote_id]
        meta_row = meta.iloc[0].to_dict() if not meta.empty else {}
        metrics = _safe_metrics(grp["clasificacion_real"], grp["clasificacion_predicha"])
        timing = timing_percentiles(grp["tiempo_total_pipeline_ms"])
        inf = timing_percentiles(grp["tiempo_inferencia_ia_ms"])
        sel = timing_percentiles(grp["tiempo_seleccion_frames_ms"])
        rows.append(
            {
                "lote_id": lote_id,
                "lot_number": meta_row.get("lot_number"),
                "n_frames": meta_row.get("n_frames"),
                "model_provider": meta_row.get("model_provider"),
                "modelo_ia": grp["modelo_ia"].iloc[0] if len(grp) else None,
                "prompt_id": meta_row.get("prompt_id"),
                "estrategia_seleccion": meta_row.get("estrategia_seleccion"),
                "clips": int(len(grp)),
                "lote_completo": bool(meta_row.get("lote_completo")),
                "accuracy": metrics["accuracy"],
                "f1_macro": metrics["f1_macro"],
                "per_class_f1": per_class_f1(grp["clasificacion_real"], grp["clasificacion_predicha"]),
                "confusion_matrix": confusion_dict(
                    grp["clasificacion_real"], grp["clasificacion_predicha"]
                ),
                "timing_total_ms": timing,
                "timing_inference_ms": inf,
                "timing_selection_ms": sel,
                "throughput_clips_per_hour": round(
                    3_600_000.0 / timing["mean"], 2
                )
                if timing.get("mean")
                else None,
                "efficiency_f1_per_sec": round(
                    (metrics["f1_macro"] or 0) / (timing["mean"] / 1000.0), 6
                )
                if timing.get("mean") and metrics.get("f1_macro") is not None
                else None,
            }
        )
    return sorted(rows, key=lambda r: (-(r.get("f1_macro") or 0), r.get("lote_id") or ""))


def prompt_kpis(df: pd.DataFrame) -> list[dict[str, Any]]:
    ok = df[(df["success"] == True) & df["prompt_id"].notna()]  # noqa: E712
    rows: list[dict[str, Any]] = []
    for prompt_id, grp in ok.groupby("prompt_id"):
        metrics = _safe_metrics(grp["clasificacion_real"], grp["clasificacion_predicha"])
        text = grp["prompt_texto"].dropna().iloc[0] if grp["prompt_texto"].notna().any() else None
        rows.append(
            {
                "prompt_id": prompt_id,
                "prompt_texto_resumen": (text[:200] + "…") if text and len(text) > 200 else text,
                "prompt_longitud": len(text) if text else None,
                "clips": int(len(grp)),
                "lotes": int(grp["lote_id"].nunique()),
                **metrics,
                "per_class_f1": per_class_f1(grp["clasificacion_real"], grp["clasificacion_predicha"]),
            }
        )
    return sorted(rows, key=lambda r: (-(r.get("f1_macro") or 0), r.get("prompt_id") or ""))


def compare_groups_f1(
    df: pd.DataFrame,
    group_col: str,
    min_n: int = 30,
) -> dict[str, Any]:
    ok = df[(df["success"] == True) & df[group_col].notna()]  # noqa: E712
    groups = [g for g, sub in ok.groupby(group_col) if len(sub) >= min_n]
    if len(groups) < 2:
        return {"test": None, "p_value": None, "significant": None, "groups": groups}
    samples = [
        sub["es_correcto"].astype(float).values
        for _, sub in ok.groupby(group_col)
        if _ in groups
    ]
    if len(samples) < 2:
        return {"test": None, "p_value": None, "significant": None, "groups": groups}
    normal_ok = all(
        stats.shapiro(s)[1] > 0.05 for s in samples if len(s) >= 8
    ) if all(len(s) >= 8 for s in samples) else False
    if normal_ok:
        stat, p = stats.f_oneway(*samples)
        test = "anova_one_way"
    else:
        stat, p = stats.kruskal(*samples)
        test = "kruskal_wallis"
    return {
        "test": test,
        "statistic": round(float(stat), 4),
        "p_value": round(float(p), 6),
        "significant": bool(p < 0.05),
        "groups": groups,
    }


def mann_whitney_inference(df: pd.DataFrame) -> dict[str, Any]:
    ok = df[df["success"] == True]  # noqa: E712
    gem = ok.loc[ok["modelo_ia"] == "gemini_cloud", "tiempo_inferencia_ia_ms"].dropna()
    qwen = ok.loc[ok["modelo_ia"] == "qwen_local", "tiempo_inferencia_ia_ms"].dropna()
    if len(gem) < 5 or len(qwen) < 5:
        return {"test": None, "p_value": None, "gemini_ci95": None, "qwen_ci95": None}
    stat, p = stats.mannwhitneyu(gem, qwen, alternative="two-sided")
    def ci95(s: pd.Series) -> list[float]:
        m = float(s.mean())
        se = float(s.std(ddof=1) / np.sqrt(len(s)))
        return [round(m - 1.96 * se, 3), round(m + 1.96 * se, 3)]
    return {
        "test": "mann_whitney_u",
        "statistic": round(float(stat), 4),
        "p_value": round(float(p), 6),
        "significant": bool(p < 0.05),
        "gemini_mean_ms": round(float(gem.mean()), 3),
        "qwen_mean_ms": round(float(qwen.mean()), 3),
        "gemini_ci95": ci95(gem),
        "qwen_ci95": ci95(qwen),
    }


def eda_report(df: pd.DataFrame, lots_df: pd.DataFrame) -> dict[str, Any]:
    ok = df[df["success"] == True]  # noqa: E712
    return {
        "total_clips": int(len(df)),
        "successful_clips": int(ok.shape[0]),
        "failed_clips": int((~df["success"]).sum()),
        "total_lotes": int(lots_df["lote_id"].nunique()),
        "lotes_completos": int(lots_df["lote_completo"].sum()),
        "global_accuracy": round(float(ok["es_correcto"].mean()), 4) if len(ok) else None,
        "global_f1_macro": _safe_metrics(
            ok["clasificacion_real"], ok["clasificacion_predicha"]
        ).get("f1_macro"),
        "categoria_distribucion": ok["categoria"].value_counts().to_dict(),
        "modelo_distribucion": ok["modelo_ia"].value_counts().to_dict(),
        "n_distribucion": ok["n_frames_solicitados"].value_counts().to_dict(),
        "estrategia_distribucion": ok["estrategia_seleccion"].value_counts().to_dict(),
        "columnas_faltantes": {
            col: int(df[col].isna().sum())
            for col in (
                "tokens_entrada",
                "tokens_salida",
                "fps",
                "duracion_sec",
                "resolucion",
                "motion_score_promedio",
            )
        },
        "semantic_scores_disponibles": False,
    }


def best_configurations(lot_kpis_list: list[dict[str, Any]]) -> dict[str, Any]:
    complete = [r for r in lot_kpis_list if r.get("lote_completo")]
    pool = complete or lot_kpis_list
    if not pool:
        return {}
    by_f1 = max(pool, key=lambda r: r.get("f1_macro") or 0)
    by_time = min(
        [r for r in pool if r.get("timing_total_ms", {}).get("mean")],
        key=lambda r: r["timing_total_ms"]["mean"],
        default=None,
    )
    by_eff = max(
        [r for r in pool if r.get("efficiency_f1_per_sec")],
        key=lambda r: r["efficiency_f1_per_sec"],
        default=None,
    )
    return {
        "mejor_f1": {
            "lote_id": by_f1.get("lote_id"),
            "f1_macro": by_f1.get("f1_macro"),
            "prompt_id": by_f1.get("prompt_id"),
            "n_frames": by_f1.get("n_frames"),
            "modelo_ia": by_f1.get("modelo_ia"),
        },
        "menor_tiempo": {
            "lote_id": by_time.get("lote_id") if by_time else None,
            "mean_ms": (by_time or {}).get("timing_total_ms", {}).get("mean"),
        },
        "mejor_eficiencia": {
            "lote_id": by_eff.get("lote_id") if by_eff else None,
            "ratio": by_eff.get("efficiency_f1_per_sec") if by_eff else None,
        },
    }
