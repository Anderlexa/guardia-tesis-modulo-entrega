"""Figuras publication-quality (DPI=300) para la tesis."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import seaborn as sns
from sklearn.metrics import ConfusionMatrixDisplay

from core.category_catalog import EVAL_CATEGORY_SLUGS
from evaluation.global_analysis.metrics import lot_kpis, per_class_f1

DPI = 300
PALETTE = sns.color_palette("colorblind")


def _setup_style() -> None:
    sns.set_theme(style="whitegrid", context="paper", font_scale=1.1)
    plt.rcParams.update({"figure.dpi": DPI, "savefig.dpi": DPI, "font.size": 10})


def _save(fig: plt.Figure, path: Path) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return path.name


def fig01_dashboard(lot_kpis_list: list[dict[str, Any]], out_dir: Path) -> str:
    _setup_style()
    rows = [
        {
            "lote": r["lote_id"],
            "F1": r.get("f1_macro") or 0,
            "Acc": r.get("accuracy") or 0,
            "Tiempo(s)": (r.get("timing_total_ms") or {}).get("mean", 0) / 1000,
            "Throughput": r.get("throughput_clips_per_hour") or 0,
        }
        for r in lot_kpis_list
        if r.get("lote_completo")
    ]
    if not rows:
        rows = [
            {
                "lote": r["lote_id"],
                "F1": r.get("f1_macro") or 0,
                "Acc": r.get("accuracy") or 0,
                "Tiempo(s)": (r.get("timing_total_ms") or {}).get("mean", 0) / 1000,
                "Throughput": r.get("throughput_clips_per_hour") or 0,
            }
            for r in lot_kpis_list
        ]
    df = pd.DataFrame(rows).set_index("lote")
    fig, ax = plt.subplots(figsize=(12, max(4, len(df) * 0.35)))
    sns.heatmap(df, annot=True, fmt=".2f", cmap="YlGnBu", ax=ax, cbar_kws={"label": "Valor"})
    ax.set_title("Figura 1 — Dashboard KPIs por lote (completos)")
    return _save(fig, out_dir / "fig01_dashboard_kpis_lote.png")


def fig02_radar_prompts(prompt_rows: list[dict[str, Any]], out_dir: Path) -> str:
    _setup_style()
    top = sorted(prompt_rows, key=lambda r: -(r.get("f1_macro") or 0))[:6]
    if not top:
        fig, ax = plt.subplots(figsize=(8, 6))
        ax.text(0.5, 0.5, "Sin datos de prompts", ha="center")
        return _save(fig, out_dir / "fig02_radar_prompts.png")
    metrics = ["accuracy", "precision_macro", "recall_macro", "f1_macro"]
    labels = ["Accuracy", "Precision", "Recall", "F1"]
    angles = np.linspace(0, 2 * np.pi, len(metrics), endpoint=False).tolist()
    angles += angles[:1]
    fig, ax = plt.subplots(figsize=(9, 9), subplot_kw=dict(polar=True))
    for i, row in enumerate(top):
        vals = [row.get(m) or 0 for m in metrics]
        vals += vals[:1]
        ax.plot(angles, vals, "o-", linewidth=1.5, label=row["prompt_id"], color=PALETTE[i % len(PALETTE)])
        ax.fill(angles, vals, alpha=0.08, color=PALETTE[i % len(PALETTE)])
    ax.set_xticks(angles[:-1])
    ax.set_xticklabels(labels)
    ax.set_ylim(0, 1)
    ax.set_title("Figura 2 — Comparativa multidimensional por prompt")
    ax.legend(loc="upper right", bbox_to_anchor=(1.25, 1.1), fontsize=8)
    return _save(fig, out_dir / "fig02_radar_prompts.png")


def fig03_n_vs_f1_tiempo(df: pd.DataFrame, out_dir: Path) -> str:
    _setup_style()
    ok = df[(df["success"] == True) & df["lote_completo"] == True]  # noqa: E712
    if ok.empty:
        ok = df[df["success"] == True]  # noqa: E712
    agg = (
        ok.groupby("n_frames_solicitados")
        .agg(
            f1=("es_correcto", "mean"),
            tiempo_ms=("tiempo_total_pipeline_ms", "mean"),
            n=("clip_id", "count"),
        )
        .reset_index()
    )
    fig, ax1 = plt.subplots(figsize=(10, 6))
    ax2 = ax1.twinx()
    ax1.plot(agg["n_frames_solicitados"], agg["f1"], "o-", color=PALETTE[0], label="F1 (proxy accuracy)")
    ax2.plot(agg["n_frames_solicitados"], agg["tiempo_ms"] / 1000, "s--", color=PALETTE[1], label="Tiempo (s)")
    best_idx = agg["f1"].idxmax() if not agg.empty else None
    if best_idx is not None:
        row = agg.loc[best_idx]
        ax1.scatter([row["n_frames_solicitados"]], [row["f1"]], s=120, c="red", zorder=5, label=f"Óptimo N={int(row['n_frames_solicitados'])}")
    ax1.set_xlabel("N (frames)")
    ax1.set_ylabel("F1 / Accuracy")
    ax2.set_ylabel("Tiempo medio (s)")
    ax1.set_title("Figura 3 — Curva N vs F1 y N vs Tiempo")
    lines1, lab1 = ax1.get_legend_handles_labels()
    lines2, lab2 = ax2.get_legend_handles_labels()
    ax1.legend(lines1 + lines2, lab1 + lab2, loc="best")
    return _save(fig, out_dir / "fig03_n_f1_tiempo.png")


def fig04_violin_modelos(df: pd.DataFrame, out_dir: Path) -> str:
    _setup_style()
    ok = df[df["success"] == True].dropna(subset=["tiempo_inferencia_ia_ms"])  # noqa: E712
    fig, ax = plt.subplots(figsize=(8, 6))
    if ok.empty:
        ax.text(0.5, 0.5, "Sin tiempos de inferencia", ha="center")
    else:
        sns.violinplot(data=ok, x="modelo_ia", y="tiempo_inferencia_ia_ms", palette=PALETTE[:2], ax=ax, cut=0)
        ax.set_ylabel("Tiempo inferencia (ms)")
        ax.set_xlabel("Modelo IA")
    ax.set_title("Figura 4 — Latencia de inferencia: Gemini vs Qwen local")
    return _save(fig, out_dir / "fig04_violin_modelos.png")


def fig05_estrategias(df: pd.DataFrame, out_dir: Path) -> str:
    _setup_style()
    ok = df[df["success"] == True]  # noqa: E712
    records = []
    for (strat, cat), grp in ok.groupby(["estrategia_seleccion", "categoria"]):
        f1s = per_class_f1(grp["clasificacion_real"], grp["clasificacion_predicha"])
        records.append({"estrategia": strat, "categoria": cat, "f1": f1s.get(cat)})
    plot_df = pd.DataFrame(records).dropna()
    fig, ax = plt.subplots(figsize=(10, 6))
    if plot_df.empty:
        ax.text(0.5, 0.5, "Sin comparación estrategias (dato único)", ha="center")
    else:
        sns.barplot(data=plot_df, x="categoria", y="f1", hue="estrategia", palette=PALETTE, ax=ax)
        ax.set_ylabel("F1 por categoría")
        ax.tick_params(axis="x", rotation=20)
    ax.set_title("Figura 5 — Estrategia de selección × categoría")
    return _save(fig, out_dir / "fig05_estrategias_categoria.png")


def fig06_confusion_subplots(lot_kpis_list: list[dict[str, Any]], out_dir: Path) -> str:
    _setup_style()
    top = [r for r in lot_kpis_list if r.get("lote_completo")][:6]
    if not top:
        top = lot_kpis_list[:6]
    n = len(top) or 1
    cols = min(3, n)
    rows = int(np.ceil(n / cols))
    fig, axes = plt.subplots(rows, cols, figsize=(4 * cols, 4 * rows))
    axes_flat = np.array(axes).reshape(-1)
    labels = list(EVAL_CATEGORY_SLUGS)
    for ax, lot in zip(axes_flat, top):
        cm = lot.get("confusion_matrix") or {}
        mat = np.array([[cm.get(gt, {}).get(pred, 0) for pred in labels] for gt in labels])
        disp = ConfusionMatrixDisplay(mat, display_labels=labels)
        disp.plot(ax=ax, cmap="Blues", colorbar=False)
        ax.set_title(lot["lote_id"], fontsize=8)
        ax.tick_params(axis="x", rotation=45, labelsize=7)
        ax.tick_params(axis="y", labelsize=7)
    for ax in axes_flat[len(top):]:
        ax.axis("off")
    fig.suptitle("Figura 6 — Matrices de confusión por lote", y=1.02)
    fig.tight_layout()
    return _save(fig, out_dir / "fig06_confusion_matrices.png")


def fig07_errores(df: pd.DataFrame, out_dir: Path) -> str:
    _setup_style()
    err = df[(df["success"] == True) & (df["es_correcto"] == False)]  # noqa: E712
    pairs = err.groupby(["clasificacion_real", "clasificacion_predicha"]).size().reset_index(name="count")
    if pairs.empty:
        fig, ax = plt.subplots(figsize=(8, 6))
        ax.text(0.5, 0.5, "Sin errores registrados", ha="center")
        return _save(fig, out_dir / "fig07_errores_coocurrencia.png")
    pivot = pairs.pivot(index="clasificacion_real", columns="clasificacion_predicha", values="count").fillna(0)
    fig, ax = plt.subplots(figsize=(9, 7))
    sns.heatmap(pivot, annot=True, fmt=".0f", cmap="Reds", ax=ax)
    ax.set_title("Figura 7 — Co-ocurrencia de errores (GT → predicción)")
    return _save(fig, out_dir / "fig07_errores_coocurrencia.png")


def fig08_pareto(lot_kpis_list: list[dict[str, Any]], out_dir: Path) -> str:
    _setup_style()
    pts = []
    for r in lot_kpis_list:
        t = (r.get("timing_total_ms") or {}).get("mean")
        f1 = r.get("f1_macro")
        if t and f1 is not None:
            pts.append({"lote": r["lote_id"], "tiempo_s": t / 1000, "f1": f1})
    fig, ax = plt.subplots(figsize=(10, 7))
    if not pts:
        ax.text(0.5, 0.5, "Sin datos Pareto", ha="center")
    else:
        pdf = pd.DataFrame(pts)
        sc = ax.scatter(pdf["tiempo_s"], pdf["f1"], c=range(len(pdf)), cmap="viridis", s=80, alpha=0.85)
        for _, row in pdf.iterrows():
            ax.annotate(row["lote"], (row["tiempo_s"], row["f1"]), fontsize=7, alpha=0.8)
        ax.set_xlabel("Tiempo medio por clip (s)")
        ax.set_ylabel("F1 macro")
        fig.colorbar(sc, ax=ax, label="Índice lote")
    ax.set_title("Figura 8 — Pareto F1 vs Tiempo por configuración")
    return _save(fig, out_dir / "fig08_pareto_configuraciones.png")


def fig09_frame_spread(df: pd.DataFrame, out_dir: Path) -> str:
    _setup_style()
    sample = df.dropna(subset=["selected_indices_spread"]).head(200)
    fig, ax = plt.subplots(figsize=(10, 6))
    if sample.empty:
        ax.text(0.5, 0.5, "Sin metadata de índices (pipeline_metadata ausente)", ha="center")
    else:
        sns.scatterplot(
            data=sample,
            x="frame_count",
            y="selected_indices_spread",
            hue="n_frames_solicitados",
            palette=PALETTE,
            ax=ax,
            alpha=0.6,
        )
        ax.set_xlabel("Frame count del clip")
        ax.set_ylabel("Spread índices seleccionados")
    ax.set_title("Figura 9 — Distribución temporal de frames (spread)")
    return _save(fig, out_dir / "fig09_frame_spread.png")


def fig10_resumen(best: dict[str, Any], eda: dict[str, Any], out_dir: Path) -> str:
    _setup_style()
    fig, ax = plt.subplots(figsize=(10, 7))
    ax.axis("off")
    lines = [
        "GUARDIA TIC — Resumen ejecutivo",
        "",
        f"Clips procesados: {eda.get('successful_clips', '—')} / {eda.get('total_clips', '—')}",
        f"F1 global (proxy): {eda.get('global_f1_macro', '—')}",
        f"Lotes completos: {eda.get('lotes_completos', '—')}",
        "",
        "Mejor configuración (F1):",
        f"  Lote: {(best.get('mejor_f1') or {}).get('lote_id', '—')}",
        f"  Prompt: {(best.get('mejor_f1') or {}).get('prompt_id', '—')}",
        f"  N: {(best.get('mejor_f1') or {}).get('n_frames', '—')}",
        f"  Modelo: {(best.get('mejor_f1') or {}).get('modelo_ia', '—')}",
        "",
        "Menor tiempo medio:",
        f"  Lote: {(best.get('menor_tiempo') or {}).get('lote_id', '—')}",
        "",
        "Datos no disponibles: tokens, scores semánticos humanos, CPU/RAM",
    ]
    ax.text(0.05, 0.95, "\n".join(lines), va="top", fontsize=11, family="monospace")
    ax.set_title("Figura 10 — Infografía resumen")
    return _save(fig, out_dir / "fig10_resumen_ejecutivo.png")


def generate_all_figures(
    df: pd.DataFrame,
    lots_df: pd.DataFrame,
    lot_kpis_list: list[dict[str, Any]],
    prompt_rows: list[dict[str, Any]],
    best: dict[str, Any],
    eda: dict[str, Any],
    out_dir: Path,
) -> list[str]:
    return [
        fig01_dashboard(lot_kpis_list, out_dir),
        fig02_radar_prompts(prompt_rows, out_dir),
        fig03_n_vs_f1_tiempo(df, out_dir),
        fig04_violin_modelos(df, out_dir),
        fig05_estrategias(df, out_dir),
        fig06_confusion_subplots(lot_kpis_list, out_dir),
        fig07_errores(df, out_dir),
        fig08_pareto(lot_kpis_list, out_dir),
        fig09_frame_spread(df, out_dir),
        fig10_resumen(best, eda, out_dir),
    ]
