"""Generación del reporte académico en Markdown (y PDF si hay dependencia)."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd


def _fmt(v: Any) -> str:
    if v is None:
        return "—"
    if isinstance(v, float):
        return f"{v:.4f}".rstrip("0").rstrip(".")
    return str(v)


def build_markdown_report(
    df: pd.DataFrame,
    lots_df: pd.DataFrame,
    eda: dict[str, Any],
    lot_kpis_list: list[dict[str, Any]],
    prompt_rows: list[dict[str, Any]],
    stats_prompt: dict[str, Any],
    stats_n: dict[str, Any],
    stats_model: dict[str, Any],
    best: dict[str, Any],
    figures: list[str],
) -> str:
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    lines = [
        "# Reporte de resultados globales — GUARDIA TIC",
        "",
        f"*Generado: {now}*",
        "",
        "## 1. Resumen ejecutivo",
        "",
        f"- **Clips totales en DataFrame maestro:** {eda.get('total_clips')}",
        f"- **Clips exitosos:** {eda.get('successful_clips')}",
        f"- **Lotes con resultados:** {eda.get('total_lotes')} ({eda.get('lotes_completos')} completos a 300 clips)",
        f"- **Accuracy global (canónica):** {_fmt(eda.get('global_accuracy'))}",
        f"- **F1 macro global:** {_fmt(eda.get('global_f1_macro'))}",
        "",
        "### Mejor configuración por dimensión",
        "",
        f"| Dimensión | Valor |",
        f"|-----------|-------|",
        f"| Mejor prompt (por F1 agregado) | {(prompt_rows[0]['prompt_id'] if prompt_rows else '—')} |",
        f"| Mejor N (proxy F1 en lotes completos) | {(best.get('mejor_f1') or {}).get('n_frames', '—')} |",
        f"| Mejor modelo (lote top F1) | {(best.get('mejor_f1') or {}).get('modelo_ia', '—')} |",
        f"| Mejor estrategia selección | *Ver nota §5 — dato no persistido en results.json* |",
        f"| Mejor lote global (F1) | {(best.get('mejor_f1') or {}).get('lote_id', '—')} |",
        "",
        "## 2. Tabla de lotes procesados",
        "",
        "| Lote | N | Modelo | Prompt | Clips | Completo | F1 | Acc | Tiempo medio (s) |",
        "|------|---|--------|--------|-------|----------|-----|-----|------------------|",
    ]
    for r in lot_kpis_list:
        t = (r.get("timing_total_ms") or {}).get("mean")
        lines.append(
            f"| {r.get('lote_id')} | {r.get('n_frames')} | {r.get('modelo_ia')} | "
            f"{r.get('prompt_id') or '—'} | {r.get('clips')} | "
            f"{'Sí' if r.get('lote_completo') else 'No'} | {_fmt(r.get('f1_macro'))} | "
            f"{_fmt(r.get('accuracy'))} | {_fmt(t / 1000 if t else None)} |"
        )

    lines += [
        "",
        "## 3. Análisis por prompt",
        "",
    ]
    for pr in prompt_rows[:12]:
        lines += [
            f"### `{pr.get('prompt_id')}`",
            f"- Clips: {pr.get('clips')} · Lotes: {pr.get('lotes')}",
            f"- F1 macro: {_fmt(pr.get('f1_macro'))} · Accuracy: {_fmt(pr.get('accuracy'))}",
            f"- Longitud prompt: {pr.get('prompt_longitud') or '—'} caracteres",
            "",
        ]
    lines += [
        f"**Prueba estadística entre prompts (proxy accuracy):** {stats_prompt.get('test') or 'N/D'} "
        f"(p={_fmt(stats_prompt.get('p_value'))}, significativo={stats_prompt.get('significant')})",
        "",
        "## 4. Desempeño computacional",
        "",
        "Percentiles y throughput por lote están en `datos/lot_kpis.json`.",
        "El overhead se estima como `tiempo_total − selección − inferencia` por clip.",
        "",
        "**Columnas no disponibles en archivos actuales:** uso CPU/RAM, tokens de entrada/salida.",
        "",
        "## 5. Comparativa Gemini vs Qwen local",
        "",
        f"- Test: {stats_model.get('test') or 'N/D'}",
        f"- p-value: {_fmt(stats_model.get('p_value'))}",
        f"- Media inferencia Gemini (ms): {_fmt(stats_model.get('gemini_mean_ms'))}",
        f"- Media inferencia Qwen local (ms): {_fmt(stats_model.get('qwen_mean_ms'))}",
        f"- IC95 Gemini: {stats_model.get('gemini_ci95')}",
        f"- IC95 Qwen: {stats_model.get('qwen_ci95')}",
        "",
        "## 6. Estrategias de selección de frames",
        "",
        f"Distribución observada: `{eda.get('estrategia_distribucion')}`",
        "",
        "> **Limitación:** `selection_strategy` no está persistido en `results.json` de los lotes "
        "analizados. Se asume estrategia por defecto Farneback/AUFM global salvo variantes explícitas. "
        "La comparación ventanas ópticas vs denso requiere lotes etiquetados o metadata de pipeline.",
        "",
        "## 7. Parámetro N",
        "",
        f"**ANOVA/Kruskal sobre N:** {stats_n.get('test') or 'N/D'} (p={_fmt(stats_n.get('p_value'))})",
        "",
        "Ver Figura 3 (curva N vs F1 y tiempo) y Figura 8 (frente Pareto).",
        "",
        "## 8. Análisis de errores y eficiencia",
        "",
        f"- Distribución GT: `{eda.get('categoria_distribucion')}`",
        f"- Tasa de fallo pipeline: {eda.get('failed_clips')} clips",
        f"- Scores semánticos humanos: **no disponibles** en export actual (`semantic_scores_disponibles=false`)",
        "",
        "## 9. Figuras generadas",
        "",
    ]
    for fig in figures:
        lines.append(f"- `figuras/{fig}`")

    lines += [
        "",
        "## 10. Conclusiones y recomendación",
        "",
        "1. **Prompt:** Priorizar el prompt con mayor F1 macro en lotes completos (ver tabla §3).",
        "2. **N:** Usar la curva §7 para equilibrar F1 y latencia; el punto marcado en Fig. 3 indica el N con mejor proxy F1 agregado.",
        "3. **Modelo:** Contrastar latencia (§5) con F1 por lote; la configuración cloud/local óptima depende del presupuesto de tiempo.",
        "4. **Selección:** Re-etiquetar lotes con `selection_strategy` en `results.json` para comparación rigurosa Farneback vs ventanas.",
        "",
        "---",
        "*Documento generado automáticamente por `evaluation.global_analysis`.*",
    ]
    return "\n".join(lines)


def write_report(md: str, md_path: Path, pdf_path: Path) -> None:
    md_path.write_text(md, encoding="utf-8")
    try:
        import markdown
        from weasyprint import HTML

        html = markdown.markdown(md, extensions=["tables"])
        HTML(string=f"<html><body>{html}</body></html>").write_pdf(str(pdf_path))
    except Exception:
        # PDF opcional si no hay weasyprint/markdown instalados.
        pass
