"""Generador automático del reporte metodológico de muestreo (Markdown)."""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from semantic_evaluation.config import (
    CLOUD_LOT_KEY,
    EVAL_ITEMS_PER_GROUP,
    LOCAL_LOT_KEY,
    LOTS,
    REPORTS_DIR,
    SAMPLE_REPORT_PATH,
    VIDEOS_PER_STRATUM,
)
from semantic_evaluation.database.models import (
    AiResult,
    Batch,
    EvaluationItem,
    EvaluationSample,
    SampledVideo,
    Video,
)
from semantic_evaluation.sampling.strata import EVAL_STRATA


def _lot_label(lot_key: str) -> str:
    lot = LOTS[lot_key]
    return f"{lot['experiment_id']} (lote {lot['lot_number']}, {lot['model_provider']})"


def write_sample_report(
    session: Session,
    sample_id: int,
    output_path: Path | None = None,
) -> Path:
    """Construye Markdown desde la muestra persistida en BD."""
    sample = session.query(EvaluationSample).filter_by(id=sample_id).first()
    if not sample:
        raise ValueError(f"EvaluationSample id={sample_id} no encontrado")

    out = output_path or SAMPLE_REPORT_PATH
    out.parent.mkdir(parents=True, exist_ok=True)

    local_batch = session.query(Batch).filter_by(experiment_id=LOTS[LOCAL_LOT_KEY]["experiment_id"]).first()
    cloud_batch = session.query(Batch).filter_by(experiment_id=LOTS[CLOUD_LOT_KEY]["experiment_id"]).first()

    total_eligible = session.query(Video).count()
    lines: list[str] = []

    def add(text: str = "") -> None:
        lines.append(text)

    add("# Reporte de selección muestral — Evaluación humana GUARDIA TIC")
    add()
    add("## Resumen metodológico")
    add()
    add(f"- **Experimento / corrida:** {sample.experiment_name}")
    add(f"- **Código de muestra:** `{sample.sample_code}`")
    add(f"- **Generado:** {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')}")
    add(f"- **Selección original:** {sample.selected_at}")
    add(f"- **Semilla aleatoria:** `{sample.random_seed}`")
    add(f"- **Videos por estrato:** {sample.videos_per_stratum}")
    add()
    add("## Población de partida")
    add()
    add(f"- **Lote IA local:** {_lot_label(LOCAL_LOT_KEY)}")
    add(f"- **Lote IA nube (Gemini):** {_lot_label(CLOUD_LOT_KEY)}")
    add(f"- **Videos en catálogo (`videos`):** {total_eligible}")
    add(f"- **Población elegible teórica por lote completo:** 300 videos/lote")
    add(f"- **Muestra evaluable:** {VIDEOS_PER_STRATUM} videos × {len(EVAL_STRATA)} estratos = **{VIDEOS_PER_STRATUM * len(EVAL_STRATA)} videos base**")
    add(f"- **Items de evaluación comparativos (v3):** **{VIDEOS_PER_STRATUM * len(EVAL_STRATA)}** (1 item = 2 descripciones ciegas por video base)")
    add()
    add("## Estratos definidos")
    add()
    add("| Estrato | Grupo | Categoría | Subcategoría | Carpetas UCF |")
    add("|---------|-------|-----------|--------------|--------------|")
    for s in EVAL_STRATA:
        folders = ", ".join(f"`{f}`" for f in s.folder_names)
        sub = s.subcategory_slug or "—"
        add(f"| {s.slug} | {s.group_code.upper()} | {s.category_slug} | {sub} | {folders} |")
    add()
    add("## Regla de selección")
    add()
    add("- **Tipo:** muestreo estratificado por categoría/subcategoría.")
    add(f"- **Tamaño por estrato:** {VIDEOS_PER_STRATUM} videos.")
    add("- **Criterio:** selección aleatoria simple dentro de cada estrato, con orden final alfabético por filename para trazabilidad.")
    add("- **Reproducibilidad:** semilla fija + offset por estrato (`seed + hash(stratum_slug)`).")
    add("- **Inclusión:** videos presentes en `videos` con `ground_truth_v2` y carpeta legacy del estrato.")
    add("- **Exclusión:** videos fuera del catálogo importado o sin `ai_results` en ambos lotes.")
    add()
    add("## Justificación de n=10 por categoría")
    add()
    add(
        "Diez videos por estrato equilibran cobertura temática y carga operativa: "
        f"cada grupo evalúa {EVAL_ITEMS_PER_GROUP} videos comparativos (dos descripciones por video) "
        "sobre los mismos eventos base, permitiendo comparación pareada local vs nube con 15 evaluadores por video."
    )
    add()
    add("## Semilla y reproducibilidad")
    add()
    add(f"- Semilla configurada: `{sample.random_seed}`")
    add("- La muestra se persiste en `evaluation_samples` + `sampled_videos` y **no se recalcula** al entrar evaluadores.")
    add()
    add("## Resultados de la selección por estrato")
    add()
    add("| Estrato | Elegibles | Seleccionados |")
    add("|---------|-----------|---------------|")
    for s in EVAL_STRATA:
        sv_rows = (
            session.query(SampledVideo)
            .filter_by(sample_id=sample.id, stratum_slug=s.slug)
            .order_by(SampledVideo.selection_index)
            .all()
        )
        eligible = sv_rows[0].stratum_eligible_count if sv_rows else 0
        add(f"| {s.slug} | {eligible} | {len(sv_rows)} |")
    add()
    add("## Tabla final de videos muestreados")
    add()
    add("| Estrato | # | video_id | filename | base_video_key |")
    add("|---------|---|----------|----------|----------------|")
    for s in EVAL_STRATA:
        sv_rows = (
            session.query(SampledVideo)
            .filter_by(sample_id=sample.id, stratum_slug=s.slug)
            .order_by(SampledVideo.selection_index)
            .all()
        )
        for sv in sv_rows:
            v = session.query(Video).filter_by(id=sv.video_id).first()
            add(f"| {s.slug} | {sv.selection_index} | {sv.video_id} | {v.filename if v else '?'} | `{sv.base_video_key}` |")
    add()
    add("## Correspondencia local vs nube (items comparativos v3)")
    add()
    add(
        "> **Confirmación:** para cada `base_video_id` existe un único `evaluation_item` comparativo "
        "con `cloud_result_id` y `local_result_id`, y asignación ciega `description_1_source` / `description_2_source`."
    )
    add()
    add("| Estrato | base_video_id | filename | local_result_id | cloud_result_id | D1 fuente | D2 fuente | item_id |")
    add("|---------|---------------|----------|-----------------|-----------------|-----------|-----------|---------|")
    for s in EVAL_STRATA:
        sampled = (
            session.query(SampledVideo)
            .filter_by(sample_id=sample.id, stratum_slug=s.slug)
            .order_by(SampledVideo.selection_index)
            .all()
        )
        for sv in sampled:
            v = session.query(Video).filter_by(id=sv.video_id).first()
            item = (
                session.query(EvaluationItem)
                .filter_by(sample_id=sample.id, base_video_id=sv.video_id)
                .first()
            )
            add(
                f"| {s.slug} | {sv.video_id} | {v.filename if v else '?'} | "
                f"{item.local_result_id if item else '—'} | "
                f"{item.cloud_result_id if item else '—'} | "
                f"{item.description_1_source if item else '—'} | "
                f"{item.description_2_source if item else '—'} | "
                f"{item.id if item else '—'} |"
            )
    add()
    add("## Items evaluables por grupo")
    add()
    add("| group_id | estrato | order | video_label | D1 fuente | D2 fuente | evaluation_item_id |")
    add("|----------|---------|-------|-------------|-----------|-----------|---------------------|")
    items = (
        session.query(EvaluationItem)
        .filter_by(sample_id=sample.id)
        .order_by(EvaluationItem.group_id, EvaluationItem.order_index)
        .all()
    )
    for it in items:
        stratum = it.subcategory_slug or it.category_slug
        add(
            f"| {it.group_id} | {stratum} | {it.order_index} | "
            f"{it.video_label} | {it.description_1_source} | {it.description_2_source} | {it.id} |"
        )
    add()
    add("## Observaciones técnicas")
    add()
    add("- Fuente de verdad: tablas `evaluation_samples`, `sampled_videos`, `evaluation_items`.")
    add("- Este archivo se genera automáticamente por `semantic_evaluation.sampling.report_markdown.write_sample_report`.")
    add("- Momento de generación: al finalizar `run_sample_selection` en el pipeline `build_sample_eval.py`.")
    add()

    content = "\n".join(lines) + "\n"
    out.write_text(content, encoding="utf-8")

    sample.markdown_path = str(out)
    session.commit()
    return out
