"""Orquestación del análisis global de lotes."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

import pandas as pd

from core import get_logger
from evaluation.global_analysis.figures import generate_all_figures
from evaluation.global_analysis.loader import build_master_rows
from evaluation.global_analysis.metrics import (
    best_configurations,
    compare_groups_f1,
    eda_report,
    lot_kpis,
    mann_whitney_inference,
    prompt_kpis,
)
from evaluation.global_analysis.paths import (
    DATA_DIR,
    EDA_JSON,
    FIGURES_DIR,
    LOT_KPIS_JSON,
    MASTER_CSV,
    MASTER_PARQUET,
    OUTPUT_ROOT,
    REPORT_MD,
    REPORT_PDF,
    SUMMARY_JSON,
    ensure_output_dirs,
)
from evaluation.global_analysis.report import build_markdown_report, write_report

_logger = get_logger(__name__)


def run_global_analysis(*, write_parquet: bool = True) -> dict[str, Any]:
    """Ejecuta pipeline completo y devuelve resumen JSON para la HMI."""
    ensure_output_dirs()
    clip_rows, lot_rows = build_master_rows()
    df = pd.DataFrame(clip_rows)
    lots_df = pd.DataFrame(lot_rows)

    df.to_csv(MASTER_CSV, index=False, encoding="utf-8")
    if write_parquet:
        try:
            df.to_parquet(MASTER_PARQUET, index=False)
        except Exception as exc:
            _logger.warning("Parquet omitido: %s", exc)

    eda = eda_report(df, lots_df)
    lots_kpi = lot_kpis(df, lots_df)
    prompts = prompt_kpis(df)
    stats_prompt = compare_groups_f1(df, "prompt_id", min_n=50)
    stats_n = compare_groups_f1(df, "n_frames_solicitados", min_n=50)
    stats_model = mann_whitney_inference(df)
    best = best_configurations(lots_kpi)

    figures = generate_all_figures(df, lots_df, lots_kpi, prompts, best, eda, FIGURES_DIR)

    report_md = build_markdown_report(
        df,
        lots_df,
        eda,
        lots_kpi,
        prompts,
        stats_prompt,
        stats_n,
        stats_model,
        best,
        figures,
    )
    write_report(report_md, REPORT_MD, REPORT_PDF)

    summary: dict[str, Any] = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "eda": eda,
        "best": best,
        "stats": {
            "prompts": stats_prompt,
            "n_frames": stats_n,
            "models_inference": stats_model,
        },
        "lot_kpis": lots_kpi,
        "prompt_kpis": prompts,
        "figures": [f"/resultados/analisis_global/figuras/{f}" for f in figures],
        "paths": {
            "master_csv": str(MASTER_CSV.relative_to(OUTPUT_ROOT.parent.parent)),
            "report_md": str(REPORT_MD.relative_to(OUTPUT_ROOT.parent.parent)),
        },
        "top_prompt": prompts[0] if prompts else None,
    }

    (DATA_DIR / "lots_meta.json").write_text(
        json.dumps(lot_rows, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    EDA_JSON.write_text(json.dumps(eda, ensure_ascii=False, indent=2), encoding="utf-8")
    LOT_KPIS_JSON.write_text(json.dumps(lots_kpi, ensure_ascii=False, indent=2), encoding="utf-8")
    SUMMARY_JSON.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")

    _print_console_summary(best, prompts, lots_kpi, eda)
    return summary


def _print_console_summary(
    best: dict[str, Any],
    prompts: list[dict[str, Any]],
    lots_kpi: list[dict[str, Any]],
    eda: dict[str, Any],
) -> None:
    print("\n" + "=" * 60)
    print("RESUMEN ANÁLISIS GLOBAL GUARDIA TIC")
    print("=" * 60)
    print(f"Clips: {eda.get('successful_clips')}/{eda.get('total_clips')} exitosos")
    print(f"F1 global: {eda.get('global_f1_macro')}")
    if prompts:
        print(f"Mejor PROMPT: {prompts[0].get('prompt_id')} (F1={prompts[0].get('f1_macro')})")
    bf = best.get("mejor_f1") or {}
    print(
        f"Mejor LOTE (F1): {bf.get('lote_id')} | N={bf.get('n_frames')} | "
        f"modelo={bf.get('modelo_ia')} | prompt={bf.get('prompt_id')}"
    )
    bt = best.get("menor_tiempo") or {}
    print(f"Menor TIEMPO medio: lote {bt.get('lote_id')} ({bt.get('mean_ms')} ms)")
    print("ESTRATEGIA selección: dato no persistido — asumido Farneback por defecto")
    print(f"Salida: {OUTPUT_ROOT}")
    print("=" * 60 + "\n")


if __name__ == "__main__":
    run_global_analysis()
