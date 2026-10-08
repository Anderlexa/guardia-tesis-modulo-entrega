"""Genera reporte Markdown del protocolo de evaluación ciega dual."""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy.orm import Session

from semantic_evaluation.config import (
    BLIND_EVAL_REPORT_PATH,
    EVAL_ITEMS_PER_GROUP,
    RUBRIC_VERSION,
    SAMPLE_CODE,
)
from semantic_evaluation.database.models import EvaluationItem, EvaluationSample
from semantic_evaluation.sampling.blind_presentation import UI_PRESENTATION_MODE


def write_blind_protocol_report(
    session: Session,
    sample_id: int,
    *,
    output_path: Path | None = None,
) -> Path:
    """Escribe /reports/blind_evaluation_protocol.md con trazabilidad del cegamiento."""
    sample = session.query(EvaluationSample).filter_by(id=sample_id).first()
    if not sample:
        raise RuntimeError(f"Muestra id={sample_id} no encontrada")

    path = output_path or BLIND_EVAL_REPORT_PATH
    path.parent.mkdir(parents=True, exist_ok=True)

    items = (
        session.query(EvaluationItem)
        .filter_by(sample_id=sample_id, is_active=True)
        .order_by(EvaluationItem.group_id, EvaluationItem.order_index)
        .all()
    )

    lines = [
        "# Protocolo de evaluación ciega dual — guardia_tic",
        "",
        f"Generado: {datetime.now(timezone.utc).isoformat()}",
        f"Muestra: `{sample.sample_code}` (id={sample.id})",
        f"Rúbrica: `{RUBRIC_VERSION}`",
        f"Modo UI: `{UI_PRESENTATION_MODE}`",
        "",
        "## Objetivo",
        "",
        "Cada evaluador califica **dos interpretaciones semánticas** del mismo video en una sola pantalla,",
        "sin conocer cuál proviene de la IA en nube ni cuál de la IA local.",
        "",
        "## Reglas de presentación",
        "",
        "- La posición visual es **fija**: izquierda = Descripción 1, derecha = Descripción 2.",
        "- Lo que alterna entre videos es la **fuente real** asignada a cada descripción.",
        "- Patrón determinístico por `order_index` (1-based):",
        "  - **Ímpar**: Descripción 1 = `cloud`, Descripción 2 = `local`",
        "  - **Par**: Descripción 1 = `local`, Descripción 2 = `cloud`",
        "- El evaluador solo ve etiquetas neutrales; la UI no expone `gemini`, `nube`, `local`, etc.",
        "",
        "## Rúbrica",
        "",
        "Una calificación integral **1–10 por descripción**, considerando antes/durante/después como un todo.",
        f"Items por grupo: **{EVAL_ITEMS_PER_GROUP}** videos comparativos.",
        "",
        "## Campos de trazabilidad (solo backend / análisis)",
        "",
        "| Campo | Uso |",
        "|-------|-----|",
        "| `description_1_source` / `description_2_source` | Fuente real (`cloud` \\| `local`) por descripción visible |",
        "| `cloud_result_id` / `local_result_id` | Vínculo a salidas IA persistidas |",
        "| `base_video_id` | Video base común de la comparación |",
        "| `description_1_score` / `description_2_score` | Notas humanas por descripción visible |",
        "| `ui_presentation_mode` | Versión del protocolo de cegamiento |",
        "",
        "## Asignación por item",
        "",
        "| Grupo | Orden | Video | D1 fuente | D2 fuente | cloud_result_id | local_result_id |",
        "|-------|-------|-------|-----------|-----------|-----------------|-----------------|",
    ]

    for item in items:
        group_num = item.group.group_number if item.group else "?"
        lines.append(
            f"| G{group_num} | {item.order_index} | {item.video_label} | "
            f"`{item.description_1_source}` | `{item.description_2_source}` | "
            f"{item.cloud_result_id} | {item.local_result_id} |"
        )

    lines.extend([
        "",
        "## Análisis posterior",
        "",
        "Para comparar IA local vs nube sin ambigüedad:",
        "",
        "1. Recuperar `description_N_score` junto con `description_N_source`.",
        "2. Mapear cada nota a `cloud` o `local` según la fila del item.",
        "3. Agregar por grupo/categoría usando `base_video_id` como clave común.",
        "",
        f"Código de muestra configurado: `{SAMPLE_CODE}`.",
        "",
    ])

    path.write_text("\n".join(lines), encoding="utf-8")
    return path
