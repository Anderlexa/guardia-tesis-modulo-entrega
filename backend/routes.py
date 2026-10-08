"""Rutas HTTP del backend guardia_tic.

Solo declaración de endpoints y delegación a controllers. NO contiene
lógica de negocio. Cumple `senior-backend.mdc`:

- ``GET /``                              → HMI principal del operador.
- ``GET /health``                        → estado del backend.
- ``POST /process-clip``                 → procesa un clip nuevo.
- ``GET /runs``                          → lista los runs históricos (HMI).
- ``GET /runs/{clip_id}``                → reabre el resumen de un run previo.
- ``GET /runs/{clip_id}/metadata``       → metadata académica completa.

Las URLs estáticas (collage, JSON crudo, CSS/JS) se sirven vía
``StaticFiles`` montados en ``backend.app``.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, File, Form, Request, UploadFile

from backend.controllers.health_controller import handle_health
from backend.controllers.operator_controller import handle_operator_view
from backend.controllers.process_controller import handle_process_clip
from backend.controllers.batch_controller import (
    handle_batch_catalog,
    handle_batch_reanalyze_eligibility,
    handle_batch_reanalyze_start,
    handle_batch_reanalyze_status,
    handle_batch_results,
    handle_batch_start,
    handle_batch_status,
    handle_batch_stop,
    handle_batch_summary,
    handle_batch_variant_clip,
)
from backend.controllers.experiments_controller import (
    handle_compare_experiments,
    handle_compare_lots,
    handle_compare_providers,
    handle_delete_experiment,
    handle_experiment_ai_documentation,
    handle_experiment_results,
    handle_get_experiment,
    handle_list_experiments,
    handle_master_comparison,
)
from backend.controllers.runs_controller import (
    handle_get_run_metadata,
    handle_get_run_summary,
    handle_list_runs,
    handle_save_operator_validation,
)
from backend.controllers.global_analysis_controller import (
    handle_global_analysis_regenerate,
    handle_global_analysis_summary,
)
from backend.controllers.human_eval_controller import handle_human_eval_dashboard
from backend.schemas import (
    BatchReanalyzeFailedRequest,
    BatchStartRequest,
    OperatorValidationRequest,
)


router = APIRouter()


@router.get("/health", tags=["system"])
async def health_endpoint() -> dict[str, Any]:
    """Estado del backend."""
    return await handle_health()


@router.get("/human-eval/dashboard", tags=["human-eval"])
async def human_eval_dashboard_endpoint() -> dict[str, Any]:
    """Panel en vivo: progreso, respuestas recientes y evaluadores activos por grupo."""
    return await handle_human_eval_dashboard()


@router.get("/global-analysis/summary", tags=["global-analysis"])
async def global_analysis_summary_endpoint() -> dict[str, Any]:
    """KPIs consolidados, figuras y metadatos del análisis global de lotes."""
    return await handle_global_analysis_summary()


@router.post("/global-analysis/regenerate", tags=["global-analysis"])
async def global_analysis_regenerate_endpoint() -> dict[str, Any]:
    """Regenera DataFrame maestro, figuras y reporte académico."""
    return await handle_global_analysis_regenerate()


@router.post("/process-clip", tags=["pipeline"])
async def process_clip_endpoint(
    clip: UploadFile = File(..., description="Clip de video a analizar."),
    n: int = Form(..., description="Cantidad de frames del collage (3, 6 o 9)."),
    provider: str | None = Form(None, description="Proveedor IA: 'gemini' o 'local'. Si vacío, usa el configurado."),
    selection_strategy: str | None = Form(
        None,
        description="Estrategia de frames: aufm_global (default) o aufm_equal_windows.",
    ),
) -> dict[str, Any]:
    """Procesa un clip y devuelve collage + análisis IA."""
    return await handle_process_clip(
        clip=clip,
        n=n,
        provider=provider,
        selection_strategy=selection_strategy,
    )


@router.get("/runs", tags=["pipeline"])
async def list_runs_endpoint(
    limit: int = 50,
    provider: str | None = None,
    experiment_id: str | None = None,
    n_frames: int | None = None,
    match: str | None = None,
    ground_truth_category: str | None = None,
    predicted_category: str | None = None,
) -> dict[str, Any]:
    """Lista runs históricos; filtra por experimento, N, categoría y acierto."""
    return await handle_list_runs(
        limit=limit,
        provider=provider,
        experiment_id=experiment_id,
        n_frames=n_frames,
        match=match,
        ground_truth_category=ground_truth_category,
        predicted_category=predicted_category,
    )


@router.get("/runs/{clip_id}", tags=["pipeline"])
async def get_run_summary_endpoint(clip_id: str) -> dict[str, Any]:
    """Reabre el resumen de un run previo (sin reejecutar el pipeline)."""
    return await handle_get_run_summary(clip_id)


@router.get("/runs/{clip_id}/metadata", tags=["pipeline"])
async def get_run_metadata_endpoint(clip_id: str) -> dict[str, Any]:
    """Metadata académica completa de un run previo."""
    return await handle_get_run_metadata(clip_id)


@router.get("/batch/evaluate/catalog", tags=["batch"])
async def batch_catalog_endpoint() -> dict[str, Any]:
    """Inventario de clips del dataset batch (5×50)."""
    return await handle_batch_catalog()


@router.post("/batch/evaluate/start", tags=["batch"])
async def batch_start_endpoint(body: BatchStartRequest) -> dict[str, Any]:
    """Inicia evaluación masiva con Gemini o IA local (Ollama)."""
    return await handle_batch_start(
        n=body.n,
        experiment_id=body.experiment_id,
        force=body.force,
        provider=body.provider,
        resume_from_filename=body.resume_from_filename,
        selection_strategy=body.selection_strategy,
    )


@router.post("/batch/evaluate/stop", tags=["batch"])
async def batch_stop_endpoint() -> dict[str, Any]:
    """Solicita detener el lote tras el clip actual."""
    return await handle_batch_stop()


@router.post("/batch/evaluate/reset", tags=["batch"])
async def batch_reset_endpoint() -> dict[str, Any]:
    """Libera estado en memoria si el lote ya quedó persistido en disco."""
    from backend.controllers.batch_controller import handle_batch_reset

    return await handle_batch_reset()


@router.get("/batch/evaluate/status", tags=["batch"])
async def batch_status_endpoint() -> dict[str, Any]:
    """Progreso en tiempo (casi) real del lote activo o último estado."""
    return await handle_batch_status()


@router.get("/batch/evaluate/results", tags=["batch"])
async def batch_results_endpoint(
    experiment_id: str | None = None,
    category: str | None = None,
    match: str | None = None,
    variant: str | None = None,
) -> dict[str, Any]:
    """Resultados por experimento; ``match`` = ok | fail | error."""
    return await handle_batch_results(
        experiment_id=experiment_id,
        category=category,
        match=match,
        variant=variant,
    )


@router.get("/batch/evaluate/summary", tags=["batch"])
async def batch_summary_endpoint(
    experiment_id: str | None = None,
    variant: str | None = None,
) -> dict[str, Any]:
    """Resumen agregado por experimento."""
    return await handle_batch_summary(experiment_id=experiment_id, variant=variant)


@router.get("/batch/evaluate/reanalyze/eligibility", tags=["batch"])
async def batch_reanalyze_eligibility_endpoint(experiment_id: str) -> dict[str, Any]:
    """Indica si un lote Gemini 3.x admite reanálisis de fallos."""
    return await handle_batch_reanalyze_eligibility(experiment_id=experiment_id)


@router.post("/batch/evaluate/reanalyze-failed", tags=["batch"])
async def batch_reanalyze_failed_endpoint(body: BatchReanalyzeFailedRequest) -> dict[str, Any]:
    """Reanaliza fallos del lote con estrategia de ventanas (no toca baseline)."""
    return await handle_batch_reanalyze_start(
        experiment_id=body.experiment_id,
        selection_strategy=body.selection_strategy,
    )


@router.get("/batch/evaluate/reanalyze/status", tags=["batch"])
async def batch_reanalyze_status_endpoint() -> dict[str, Any]:
    return await handle_batch_reanalyze_status()


@router.get("/batch/evaluate/variant-clip", tags=["batch"])
async def batch_variant_clip_endpoint(
    experiment_id: str,
    video_filename: str,
    variant: str,
) -> dict[str, Any]:
    """Run de un clip reanalizado (toggle de versión en caso individual)."""
    return await handle_batch_variant_clip(
        experiment_id=experiment_id,
        video_filename=video_filename,
        variant=variant,
    )


@router.get("/experiments", tags=["experiments"])
async def list_experiments_endpoint() -> dict[str, Any]:
    return await handle_list_experiments()


@router.get("/experiments/compare", tags=["experiments"])
async def compare_experiments_endpoint(video: str | None = None) -> dict[str, Any]:
    return await handle_compare_experiments(video=video)


@router.get("/experiments/compare/providers", tags=["experiments"])
async def compare_providers_endpoint() -> dict[str, Any]:
    """Comparación Gemini vs IA local (batch + runs individuales)."""
    return await handle_compare_providers()


@router.get("/experiments/compare/lots", tags=["experiments"])
async def compare_lots_endpoint(
    gemini_id: str,
    local_id: str,
    match: str | None = None,
    category: str | None = None,
    limit: int = 200,
    offset: int = 0,
) -> dict[str, Any]:
    """Comparación video a video entre dos lotes (mismo dataset / precompute)."""
    return await handle_compare_lots(
        gemini_id=gemini_id,
        local_id=local_id,
        match=match,
        category=category,
        limit=limit,
        offset=offset,
    )


@router.get("/experiments/master", tags=["experiments"])
async def master_comparison_endpoint() -> dict[str, Any]:
    return await handle_master_comparison()


@router.get("/experiments/{experiment_id}/ai-documentation", tags=["experiments"])
async def experiment_ai_documentation_endpoint(experiment_id: str) -> dict[str, Any]:
    """Prompt y configuración de IA usados en esa corrida (para documentación de tesis)."""
    return await handle_experiment_ai_documentation(experiment_id)


@router.get("/experiments/{experiment_id}/results", tags=["experiments"])
async def experiment_results_endpoint(
    experiment_id: str,
    category: str | None = None,
    match: str | None = None,
) -> dict[str, Any]:
    return await handle_experiment_results(
        experiment_id,
        category=category,
        match=match,
    )


@router.get("/experiments/{experiment_id}", tags=["experiments"])
async def get_experiment_endpoint(experiment_id: str) -> dict[str, Any]:
    return await handle_get_experiment(experiment_id)


@router.delete("/experiments/{experiment_id}", tags=["experiments"])
async def delete_experiment_endpoint(experiment_id: str) -> dict[str, Any]:
    """Elimina un lote numerado (no referencias)."""
    return await handle_delete_experiment(experiment_id)


@router.patch("/runs/{clip_id}/validation", tags=["pipeline"])
async def save_operator_validation_endpoint(
    clip_id: str,
    body: OperatorValidationRequest,
) -> dict[str, Any]:
    """Persiste la validación humana del operador (confirmar, falsa alarma, etc.)."""
    return await handle_save_operator_validation(clip_id, body)


@router.get("/", tags=["hmi"])
async def operator_view_endpoint(request: Request):
    """Renderiza la pantalla principal del operador."""
    return await handle_operator_view(request)
