"""Orquestación oficial del pipeline visual del sistema guardia_tic.

Séptimo y último eslabón del pipeline antes de IA. Encadena las piezas
ya implementadas en Fases 2A y 2B en un único punto de entrada:

    video -> frames -> optical flow -> frame selection
          -> extracted frames -> numbered frames -> collage
          -> metadata.json

NO conoce Gemini, NO conoce FastAPI, NO toca frontend.

Responsabilidades exclusivas
----------------------------
1. Generar un ``clip_id`` único por ejecución.
2. Validar entradas y orquestar las etapas anteriores.
3. Producir un JSON de trazabilidad con TODA la metadata académica de
   la ejecución (selección, scores, rutas, dimensiones, duración).
4. Devolver un resultado validado contra ``PipelineResultSchema``.

Prohibiciones (regla crítica de la tesis)
-----------------------------------------
- Ningún tipo de fallback equidistante.
- Ningún muestreo uniforme.
- Ningún relleno temporal.
- ``fallback_used`` siempre es ``False`` por diseño.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from time import perf_counter
from typing import Any

from config import settings
from core import (
    GuardiaTICError,
    PipelineResultSchema,
    get_logger,
)
from core.utils import ensure_dir, make_unique_name, save_json, timed
from core.validators import validate_clip_path, validate_n
from video_pipeline.clip_loader import get_video_metadata, read_all_frames
from video_pipeline.collage_builder import build_collage
from video_pipeline.frame_extractor import extract_selected_frames
from video_pipeline.frame_selector import (
    save_motion_timeline_artifacts,
    select_significant_frames,
)
from video_pipeline.overlay_numbering import overlay_frame_numbers


_logger = get_logger(__name__)


def _generate_clip_id(clip_path: Path) -> str:
    """Construye un ``clip_id`` único, seguro como nombre de carpeta.

    Combina el stem saneado del archivo original con un sello temporal y
    un UUID corto (vía ``make_unique_name``), asegurando trazabilidad y
    unicidad entre ejecuciones del mismo clip.
    """
    raw_stem = clip_path.stem
    safe_stem = "".join(c if (c.isalnum() or c in "._-") else "_" for c in raw_stem)
    return make_unique_name(prefix=safe_stem or "clip")


def _build_metadata_payload(
    *,
    clip_id: str,
    n: int,
    selection: dict[str, Any],
    video_metadata: dict[str, Any],
    extracted_paths: list[str],
    numbered_paths: list[str],
    collage_path: str,
    metadata_path: str,
    processing_time_sec: float,
    processing_timings_sec: dict[str, float],
) -> dict[str, Any]:
    """Construye el payload de metadata académica del run.

    Incluye los campos obligatorios exigidos por
    ``senior-computer-vision.mdc`` y campos auxiliares para análisis
    posterior (rutas intermedias, tiempo de procesamiento, ruta del
    clip original).
    """
    selected_frame_timeline = [
        {
            "position": idx + 1,
            "frame_index": int(frame_index),
            "timestamp_sec": float(timestamp_sec),
            "motion_score": float(score),
        }
        for idx, (frame_index, timestamp_sec, score) in enumerate(
            zip(
                selection["selected_indices"],
                selection["selected_timestamps_sec"],
                selection["motion_scores"],
                strict=True,
            )
        )
    ]

    return {
        "clip_id": clip_id,
        "n_requested": n,
        "selected_indices": selection["selected_indices"],
        "selected_timestamps_sec": selection["selected_timestamps_sec"],
        "motion_scores": selection["motion_scores"],
        "selected_frame_timeline": selected_frame_timeline,
        "fallback_used": bool(selection.get("fallback_used")),
        "fallback_reason": selection.get("fallback_reason"),
        "selection_strategy": selection["selection_strategy"],
        "selection_strategy_id": selection.get("selection_strategy_id"),
        "collage_path": collage_path,
        "metadata_path": metadata_path,
        "motion_timeline_csv_path": selection.get("aufm_timeline_csv"),
        "motion_timeline_png_path": selection.get("aufm_timeline_png"),
        "selected_deltas": selection.get("aufm_selected_deltas"),
        "selected_prominences": selection.get("aufm_selected_prominences"),
        "fps": video_metadata["fps"],
        "frame_count": video_metadata["frame_count"],
        "duration_sec": video_metadata["duration_sec"],
        "width": video_metadata["width"],
        "height": video_metadata["height"],
        "clip_path": video_metadata["clip_path"],
        "extracted_frame_paths": extracted_paths,
        "numbered_frame_paths": numbered_paths,
        "processing_time_sec": processing_time_sec,
        "processing_timings_sec": processing_timings_sec,
    }


def run_visual_representation_pipeline(
    clip_path: str | Path,
    n: int,
    *,
    selection_strategy: str | None = None,
) -> PipelineResultSchema:
    """Ejecuta el pipeline visual completo y devuelve un resultado validado.

    Args:
        clip_path: ruta del clip de entrada (archivo de video).
        n: cantidad de frames a seleccionar; debe pertenecer a
            ``settings.SUPPORTED_N``.

    Returns:
        Instancia de ``PipelineResultSchema`` con los índices, timestamps,
        scores, ruta del collage y ruta de la metadata persistida.

    Raises:
        ClipReadError: si el clip no se puede abrir.
        FrameSelectionError: si N es inválido o el clip no tiene
            suficientes frames candidatos.
        CollageBuildError: si la composición del collage falla.
        GuardiaTICError: para cualquier otro fallo del dominio.
    """
    clip_path_obj = validate_clip_path(clip_path)
    n = validate_n(n)

    clip_id = _generate_clip_id(clip_path_obj)
    _logger.info(
        "Iniciando pipeline visual: clip=%s clip_id=%s n=%d",
        clip_path_obj.name, clip_id, n,
    )

    ensure_dir(settings.PIPELINE_METADATA_DIR)
    metadata_target = (settings.PIPELINE_METADATA_DIR / f"{clip_id}.json").resolve()
    collage_target = (settings.COLLAGES_DIR / f"{clip_id}.png").resolve()
    stage_timings: dict[str, float] = {}

    def _time_stage(label: str, func, *args, **kwargs):
        start = perf_counter()
        try:
            return func(*args, **kwargs)
        finally:
            stage_timings[label] = perf_counter() - start

    with timed("pipeline_visual", _logger) as elapsed:
        video_metadata = _time_stage(
            "video_metadata_sec",
            get_video_metadata,
            clip_path_obj,
        )
        frames = _time_stage(
            "frame_loading_sec",
            read_all_frames,
            clip_path_obj,
        )

        parallel_timeline = bool(getattr(settings, "MOTION_TIMELINE_PARALLEL", True))
        if parallel_timeline:
            t_of0 = perf_counter()
            selection = select_significant_frames(
                frames=frames,
                n=n,
                fps=video_metadata["fps"],
                persist_timeline=False,
                strategy=selection_strategy,
            )
            stage_timings["optical_flow_compute_sec"] = perf_counter() - t_of0
            timeline_ctx = selection.pop("_timeline_artifact_ctx", None)
            timeline_future = None
            executor: ThreadPoolExecutor | None = None
            if timeline_ctx:
                executor = ThreadPoolExecutor(max_workers=1)
                timeline_future = executor.submit(
                    save_motion_timeline_artifacts,
                    **timeline_ctx,
                )
        else:
            selection = _time_stage(
                "optical_flow_selection_sec",
                select_significant_frames,
                frames=frames,
                n=n,
                fps=video_metadata["fps"],
                strategy=selection_strategy,
            )
            timeline_future = None
            executor = None

        extracted_paths = _time_stage(
            "frame_extraction_sec",
            extract_selected_frames,
            frames=frames,
            selected_indices=selection["selected_indices"],
            clip_id=clip_id,
        )
        numbered_paths = _time_stage(
            "frame_numbering_sec",
            overlay_frame_numbers,
            frame_paths=extracted_paths,
            clip_id=clip_id,
        )
        collage_path = _time_stage(
            "collage_build_sec",
            build_collage,
            frame_paths=numbered_paths,
            n=n,
            output_path=collage_target,
        )

        if timeline_future is not None:
            t_tl0 = perf_counter()
            csv_p, png_p = timeline_future.result()
            stage_timings["motion_timeline_artifacts_sec"] = perf_counter() - t_tl0
            selection["aufm_timeline_csv"] = str(csv_p) if csv_p else None
            selection["aufm_timeline_png"] = str(png_p) if png_p else None
            if executor is not None:
                executor.shutdown(wait=False)
            compute_sec = float(stage_timings.get("optical_flow_compute_sec", 0.0))
            stage_timings["optical_flow_selection_sec"] = compute_sec + stage_timings[
                "motion_timeline_artifacts_sec"
            ]

    processing_time_sec = float(elapsed.elapsed)
    stage_timings["visual_pipeline_total_sec"] = processing_time_sec

    payload = _build_metadata_payload(
        clip_id=clip_id,
        n=n,
        selection=selection,
        video_metadata=video_metadata,
        extracted_paths=extracted_paths,
        numbered_paths=numbered_paths,
        collage_path=collage_path,
        metadata_path=str(metadata_target),
        processing_time_sec=processing_time_sec,
        processing_timings_sec=stage_timings,
    )
    save_json(metadata_target, payload)

    try:
        result = PipelineResultSchema(
            clip_id=clip_id,
            n_requested=n,
            selected_indices=selection["selected_indices"],
            selected_timestamps_sec=selection["selected_timestamps_sec"],
            motion_scores=selection["motion_scores"],
            fallback_used=False,
            collage_path=collage_path,
            metadata_path=str(metadata_target),
        )
    except Exception as exc:
        raise GuardiaTICError(
            f"Resultado del pipeline no cumple PipelineResultSchema: {exc}"
        ) from exc

    _logger.info(
        "Pipeline visual finalizado: clip_id=%s elapsed=%.3fs collage=%s metadata=%s",
        clip_id, processing_time_sec, collage_path, metadata_target,
    )
    return result
