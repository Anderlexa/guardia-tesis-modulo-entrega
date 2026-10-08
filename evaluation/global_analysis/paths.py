"""Rutas de salida del análisis global."""

from __future__ import annotations

from pathlib import Path

from config import settings

OUTPUT_ROOT: Path = settings.BASE_DIR / "resultados" / "analisis_global"
FIGURES_DIR: Path = OUTPUT_ROOT / "figuras"
DATA_DIR: Path = OUTPUT_ROOT / "datos"

MASTER_CSV: Path = OUTPUT_ROOT / "master_dataframe.csv"
MASTER_PARQUET: Path = DATA_DIR / "master_dataframe.parquet"
SUMMARY_JSON: Path = DATA_DIR / "summary.json"
EDA_JSON: Path = DATA_DIR / "eda_report.json"
LOT_KPIS_JSON: Path = DATA_DIR / "lot_kpis.json"
REPORT_MD: Path = OUTPUT_ROOT / "reporte_resultados_globales.md"
REPORT_PDF: Path = OUTPUT_ROOT / "reporte_resultados_globales.pdf"


def ensure_output_dirs() -> None:
    for path in (OUTPUT_ROOT, FIGURES_DIR, DATA_DIR):
        path.mkdir(parents=True, exist_ok=True)
