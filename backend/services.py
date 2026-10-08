"""Capa de servicios del backend guardia_tic.

Concentra la orquestación de negocio que invocan los controllers HTTP.
NO importa FastAPI directamente para los tipos de retorno (devuelve
``dict``), pero sí acepta ``UploadFile`` como entrada porque es la forma
en que la capa HTTP entrega archivos subidos. Esa es la única
concesión: el resto es código framework-agnóstico, reutilizable desde
scripts y desde tests.

Reglas (aplicación estricta de `senior-backend.mdc`)
----------------------------------------------------
- Sin lógica HTTP (sin ``HTTPException``, sin ``Response``).
- Sin lógica OpenCV (delega en `video_pipeline`).
- Sin lógica de prompt o parsing (delega en `ai_clients`).
- Errores de dominio se traducen a respuesta uniforme vía
  ``ai_clients.map_domain_error``; jamás se reescriben aquí.
"""

from __future__ import annotations

import json
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import quote

from fastapi import UploadFile

from ai_clients import (
    analyze_visual_representation,
    map_domain_error,
)
from config import constants, settings
from core import ClipReadError, GuardiaTICError, get_logger
from core.run_record import attach_inference_record_to_metadata, load_inference_record
from core.runtime_context import InferenceRuntimeContext
from core.semantic_contract import build_hmi_semantics
from core.utils import load_json, make_unique_name, save_json, timed
from core.validators import VIDEO_EXTENSIONS, validate_n
from video_pipeline import run_visual_representation_pipeline


_logger = get_logger(__name__)

# Índice en memoria de clips unitarios (sin lote batch) por proveedor.
_manual_runs_index: dict[str, list[tuple[float, str]]] | None = None


# ---------------------------------------------------------------------------
# Helpers internos
# ---------------------------------------------------------------------------

def _is_upload_like(obj: Any) -> bool:
    """Detecta un ``UploadFile`` por duck-typing.

    Razón: ``fastapi.UploadFile`` y ``starlette.datastructures.UploadFile``
    pueden no coincidir en ``isinstance`` según versión/import path. Las
    dos clases siempre exponen los atributos ``file`` (objeto file-like)
    y ``filename`` (str | None). Comprobamos por interfaz, no por
    jerarquía de clases.
    """
    return hasattr(obj, "file") and hasattr(obj, "filename")


def _sanitize_stem(raw_stem: str) -> str:
    """Convierte el stem original del upload en un segmento de ruta seguro."""
    cleaned = "".join(c if (c.isalnum() or c in "._-") else "_" for c in raw_stem)
    return cleaned.strip("_") or "upload"


def _save_upload_to_raw_clips(upload: Any) -> Path:
    """Guarda un ``UploadFile`` en ``data/raw_clips/`` con nombre único seguro.

    Raises:
        ClipReadError: si el upload no tiene extensión de video soportada.
        OSError: si el sistema de archivos falla al escribir.
    """
    original_name = upload.filename or "uploaded.mp4"
    suffix = Path(original_name).suffix.lower()
    if suffix not in VIDEO_EXTENSIONS:
        raise ClipReadError(
            f"Extensión de upload no soportada: '{suffix}'. "
            f"Permitidas: {sorted(VIDEO_EXTENSIONS)}"
        )

    safe_stem = _sanitize_stem(Path(original_name).stem)
    target_name = make_unique_name(prefix=safe_stem, ext=suffix)

    settings.RAW_CLIPS_DIR.mkdir(parents=True, exist_ok=True)
    target_path = (settings.RAW_CLIPS_DIR / target_name).resolve()

    try:
        with target_path.open("wb") as out:
            shutil.copyfileobj(upload.file, out)
    finally:
        try:
            upload.file.close()
        except Exception:  # noqa: BLE001
            pass

    _logger.info(
        "Clip subido guardado: original=%s target=%s",
        original_name, target_path,
    )
    return target_path


_SUMMARY_KEYS: tuple[str, ...] = (
    "clip_id",
    "n_requested",
    "selected_indices",
    "selected_timestamps_sec",
    "motion_scores",
    "fallback_used",
    "fallback_reason",
    "selection_strategy",
    "fps",
    "frame_count",
    "duration_sec",
    "width",
    "height",
    "selected_frame_timeline",
    "processing_timings_sec",
    "motion_timeline_url",
)
"""Claves del ``pipeline_summary`` que consume la HMI.

NO incluye rutas absolutas del filesystem ni listas de rutas
intermedias (frames extraídos, frames numerados, etc.). Esas viven en
la metadata completa expuesta por ``GET /runs/{clip_id}/metadata``.
"""


def _build_collage_url(collage_path: str | Path) -> str:
    """Construye la URL pública del collage a partir de su ruta absoluta.

    Convención: ``data/processed/collages/<name>.png`` se sirve bajo
    ``{ARTIFACTS_URL_PATH}/collages/<name>.png``.
    """
    name = Path(collage_path).name
    return f"{settings.ARTIFACTS_URL_PATH}/collages/{name}"


def _build_metadata_url(clip_id: str) -> str:
    """Construye la URL pública del JSON de metadata del run."""
    return f"{settings.ARTIFACTS_URL_PATH}/metadata/{clip_id}.json"


def _build_motion_timeline_url(path_value: str | Path | None) -> str | None:
    """Construye URL pública para el PNG de flujo óptico/AUFM si existe."""
    if path_value is None:
        return None
    try:
        resolved = Path(path_value).resolve()
        resolved.relative_to(settings.MOTION_TIMELINES_DIR.resolve())
    except (OSError, ValueError):
        return None
    if not resolved.is_file():
        return None
    return f"{settings.ARTIFACTS_URL_PATH}/motion-timelines/{resolved.name}"


def _detect_provider_for(clip_id: str) -> str | None:
    """Deriva el ``model_provider`` de un run histórico inspeccionando disco.

    Cada cliente persiste su respuesta cruda en una carpeta distinta:
    - Gemini → ``data/processed/gemini_raw/<clip_id>__<ts>.txt``
    - Ollama → ``data/processed/ollama_raw/<clip_id>__<ts>.txt``

    Si solo existe una de las dos huellas, devolvemos ese proveedor.
    Si existen ambas (un mismo clip se reprocesó con distinto proveedor),
    elegimos la huella **más reciente** por mtime. Si no existe ninguna,
    devolvemos ``None`` para que la HMI lo represente como "desconocido".
    """
    if not _is_safe_clip_id(clip_id):
        return None

    def _latest_mtime(directory: Path) -> float | None:
        try:
            mtimes = [p.stat().st_mtime for p in directory.glob(f"{clip_id}__*.txt")]
        except OSError:
            return None
        return max(mtimes) if mtimes else None

    gemini_t = _latest_mtime(settings.GEMINI_RAW_DIR)
    local_t  = _latest_mtime(settings.OLLAMA_RAW_DIR)

    if gemini_t is None and local_t is None:
        return None
    if gemini_t is None:
        return "local"
    if local_t is None:
        return "gemini"
    return "gemini" if gemini_t >= local_t else "local"


def _load_latest_model_output_for(clip_id: str) -> dict[str, Any] | None:
    """Devuelve el ``model_output`` normalizado más reciente para un ``clip_id``.

    El normalizador (``ai_clients.json_normalizer.normalize_anomaly_output``)
    persiste cada salida del modelo en
    ``data/processed/gemini_json/<clip_id>__<YYYYMMDD_HHMMSS>.json``.
    El sufijo ``__<timestamp>`` es lexicográficamente comparable, así que
    ordenar por nombre descendente equivale a ordenar cronológicamente.

    Devuelve ``None`` si el ``clip_id`` no es seguro, si no existe ningún
    JSON para ese ``clip_id``, o si todos los candidatos están corruptos.
    """
    if not _is_safe_clip_id(clip_id):
        return None
    try:
        candidates = sorted(
            settings.GEMINI_JSON_DIR.glob(f"{clip_id}__*.json"),
            reverse=True,
        )
    except OSError as exc:
        _logger.warning("No se pudo listar GEMINI_JSON_DIR: %s", exc)
        return None

    for path in candidates:
        try:
            loaded = load_json(path)
        except (OSError, json.JSONDecodeError) as exc:
            _logger.warning(
                "JSON normalizado corrupto, intento siguiente: %s (%s)",
                path, exc,
            )
            continue
        if isinstance(loaded, dict):
            if "category_slug" not in loaded:
                try:
                    from core.validators import validate_anomaly_output_dict
                    return validate_anomaly_output_dict(loaded, n_frames=6)
                except Exception as exc:  # noqa: BLE001
                    _logger.debug(
                        "No se pudo re-normalizar JSON histórico %s: %s",
                        path, exc,
                    )
            return loaded
    return None


def _build_video_url(clip_path: str | Path | None) -> str | None:
    """Construye la URL pública del clip original a partir de su ruta absoluta.

    El clip vive bajo ``settings.RAW_CLIPS_DIR`` (lo garantiza
    ``_save_upload_to_raw_clips`` o el catálogo batch). Convención de
    servido (montaje estático en ``backend.app``):
    ``{ARTIFACTS_URL_PATH}/clips/<ruta_relativa>``, con segmentos
    codificados para subcarpetas y espacios (p. ej. dataset 5 s).

    Devuelve ``None`` si el path no está dentro de ``RAW_CLIPS_DIR`` o
    si el archivo ya no existe; esto evita exponer rutas externas y
    mantiene la HMI consistente cuando un run antiguo se reabre tras
    haberse borrado el clip.
    """
    if clip_path is None:
        return None
    try:
        resolved = Path(clip_path).resolve()
    except (OSError, ValueError):
        return None

    raw_root = settings.RAW_CLIPS_DIR.resolve()
    try:
        rel = resolved.relative_to(raw_root)
    except ValueError:
        return None

    if not resolved.is_file():
        return None

    encoded = quote(rel.as_posix(), safe="/")
    return f"{settings.ARTIFACTS_URL_PATH}/clips/{encoded}"


def _load_pipeline_metadata(metadata_path: str | Path) -> dict[str, Any] | None:
    """Lee el JSON de metadata académica generado por el pipeline visual."""
    try:
        loaded = load_json(metadata_path)
    except (OSError, json.JSONDecodeError) as exc:
        _logger.warning(
            "No se pudo cargar pipeline_metadata desde %s: %s",
            metadata_path, exc,
        )
        return None

    if not isinstance(loaded, dict):
        _logger.warning(
            "pipeline_metadata leído no es dict (es %s) en %s",
            type(loaded).__name__, metadata_path,
        )
        return None
    return loaded


def _build_pipeline_summary(
    metadata: dict[str, Any] | None,
) -> dict[str, Any] | None:
    """Reduce la metadata completa a las claves que consume la HMI."""
    if metadata is None:
        return None
    summary = {key: metadata.get(key) for key in _SUMMARY_KEYS}
    summary["motion_timeline_url"] = _build_motion_timeline_url(
        metadata.get("motion_timeline_png_path")
    )
    return summary


def _build_success_response(
    *,
    collage_url: str,
    video_url: str | None,
    pipeline_summary: dict[str, Any] | None,
    pipeline_metadata_url: str | None,
    model_output: dict[str, Any],
    processing_timings_sec: dict[str, float] | None,
    processing_time_sec: float,
    model_provider: str | None = None,
    pipeline_metadata: dict[str, Any] | None = None,
    runtime: InferenceRuntimeContext | None = None,
) -> dict[str, Any]:
    prov = model_provider or settings.ACTIVE_MODEL_PROVIDER
    model_label = (
        runtime.resolve_model_label()
        if runtime is not None
        else _resolve_model_label_for_provider(prov)
    )
    semantics = build_hmi_semantics(
        pipeline_metadata,
        model_output,
        provider=prov,
        runtime=runtime,
    )
    return {
        "success": True,
        "ui_state": constants.UI_SUCCESS,
        "collage_url": collage_url,
        "video_url": video_url,
        "pipeline_summary": pipeline_summary,
        "pipeline_metadata_url": pipeline_metadata_url,
        "model_output": model_output,
        "processing_timings_sec": processing_timings_sec,
        "model_name": model_label,
        "model_provider": prov,
        "processing_time_sec": processing_time_sec,
        "operator_validation": _default_operator_validation(),
        "hmi_semantics": semantics,
        "error": None,
    }


def _build_error_response(
    exc: BaseException,
    *,
    processing_time_sec: float,
    collage_url: str | None = None,
    video_url: str | None = None,
    pipeline_summary: dict[str, Any] | None = None,
    pipeline_metadata_url: str | None = None,
    model_output: dict[str, Any] | None = None,
    processing_timings_sec: dict[str, float] | None = None,
    model_provider: str | None = None,
) -> dict[str, Any]:
    error_payload = map_domain_error(exc)
    prov = model_provider or settings.ACTIVE_MODEL_PROVIDER
    return {
        "success": False,
        "ui_state": error_payload["ui_state"],
        "collage_url": collage_url,
        "video_url": video_url,
        "pipeline_summary": pipeline_summary,
        "pipeline_metadata_url": pipeline_metadata_url,
        "model_output": model_output,
        "processing_timings_sec": processing_timings_sec,
        "model_name": _resolve_model_label_for_provider(prov),
        "model_provider": prov,
        "processing_time_sec": processing_time_sec,
        "error": error_payload,
    }


# ---------------------------------------------------------------------------
# Servicios públicos
# ---------------------------------------------------------------------------

def _resolve_model_label() -> str:
    return _resolve_model_label_for_provider(settings.ACTIVE_MODEL_PROVIDER)


def _resolve_model_label_for_provider(provider: str) -> str:
    """Etiqueta descriptiva del proveedor para payload JSON."""
    if provider == "gemini":
        return f"gemini ({settings.GEMINI_MODEL_NAME})"
    if provider == "local":
        backend = (settings.LOCAL_INFERENCE_BACKEND or "vllm").strip().lower()
        if backend == "vllm":
            return f"local vLLM ({settings.VLLM_MODEL})"
        model = settings.OLLAMA_MODEL or settings.DEFAULT_OLLAMA_MODEL
        return f"local Ollama ({model})"
    return provider


def process_clip_service(
    clip_source: UploadFile | str | Path,
    n: int,
    *,
    provider_override: str | None = None,
    ollama_unified_stage: bool | None = None,
    selection_strategy: str | None = None,
    runtime: InferenceRuntimeContext | None = None,
) -> dict[str, Any]:
    """Orquesta pipeline visual + análisis IA sobre un clip.

    Acepta tanto un ``UploadFile`` (caso HTTP) como una ruta a un archivo
    ya guardado en disco (caso script o test). Devuelve siempre un dict
    serializable con el contrato uniforme; nunca lanza excepciones a la
    capa HTTP.

    Args:
        clip_source: clip de video (upload o path).
        n: cantidad de frames del collage.
        provider_override: si se provee, se usa como proveedor para
            este run (``"gemini"`` o ``"local"``) vía ``InferenceRuntimeContext``.
        ollama_unified_stage: si no es ``None``, fuerza modo Ollama
            unificado (``True``) o dos etapas (``False``) solo en este clip.
        runtime: contexto explícito; si es ``None``, se deriva de settings
            + overrides sin mutar configuración global.
    """
    pipeline_metadata: dict[str, Any] | None = None
    pipeline_summary: dict[str, Any] | None = None
    pipeline_metadata_url: str | None = None
    model_output: dict[str, Any] | None = None
    processing_timings: dict[str, float] = {}
    collage_url: str | None = None
    video_url: str | None = None
    saved_clip_path: Path | None = None

    ctx = runtime or InferenceRuntimeContext.from_settings(
        provider_override=provider_override,
        ollama_unified_stage=ollama_unified_stage,
    )
    effective_provider = ctx.provider

    with timed("backend.process_clip", _logger) as elapsed:
        try:
            validate_n(n)

            if _is_upload_like(clip_source):
                with timed("backend.clip_receive", _logger) as receive_elapsed:
                    saved_clip_path = _save_upload_to_raw_clips(clip_source)
                processing_timings["clip_receive_sec"] = float(receive_elapsed.elapsed)
            elif isinstance(clip_source, (str, Path)):
                saved_clip_path = Path(clip_source).resolve()
                processing_timings["clip_receive_sec"] = 0.0
            else:
                raise ClipReadError(
                    "Tipo de clip_source no soportado: "
                    f"{type(clip_source).__name__}. "
                    "Se esperaba UploadFile, str o Path."
                )

            pipeline_result = run_visual_representation_pipeline(
                clip_path=saved_clip_path,
                n=n,
                selection_strategy=selection_strategy,
            )
            collage_url = _build_collage_url(pipeline_result.collage_path)
            video_url = _build_video_url(saved_clip_path)
            pipeline_metadata = _load_pipeline_metadata(pipeline_result.metadata_path)
            if pipeline_metadata:
                processing_timings.update(
                    pipeline_metadata.get("processing_timings_sec") or {}
                )
            pipeline_summary = _build_pipeline_summary(pipeline_metadata)
            if pipeline_metadata and pipeline_metadata.get("clip_id"):
                pipeline_metadata_url = _build_metadata_url(
                    pipeline_metadata["clip_id"]
                )

            ai_result = analyze_visual_representation(
                pipeline_result,
                return_timings=True,
                runtime=ctx,
            )
            model_output, ai_timings = ai_result
            processing_timings.update(ai_timings)

            if pipeline_metadata is not None:
                pipeline_metadata["processing_timings_sec"] = processing_timings
                pipeline_metadata["model_provider"] = effective_provider
                pipeline_metadata["model_name"] = ctx.resolve_model_label()
                save_json(pipeline_result.metadata_path, pipeline_metadata)
                pipeline_summary = _build_pipeline_summary(pipeline_metadata)

        except GuardiaTICError as exc:
            _logger.error(
                "process_clip_service falló (dominio): %s: %s",
                type(exc).__name__, exc,
            )
            return _build_error_response(
                exc,
                processing_time_sec=float(elapsed.elapsed),
                collage_url=collage_url,
                video_url=video_url,
                pipeline_summary=pipeline_summary,
                pipeline_metadata_url=pipeline_metadata_url,
                model_output=model_output,
                processing_timings_sec=processing_timings,
                model_provider=effective_provider,
            )
        except Exception as exc:  # noqa: BLE001
            _logger.exception("process_clip_service falló (inesperado).")
            return _build_error_response(
                exc,
                processing_time_sec=float(elapsed.elapsed),
                collage_url=collage_url,
                video_url=video_url,
                pipeline_summary=pipeline_summary,
                pipeline_metadata_url=pipeline_metadata_url,
                model_output=model_output,
                processing_timings_sec=processing_timings,
                model_provider=effective_provider,
            )
    if pipeline_metadata is not None and pipeline_metadata.get("metadata_path"):
        pipeline_metadata["processing_time_sec"] = float(elapsed.elapsed)
        pipeline_metadata["processing_timings_sec"] = processing_timings
        pipeline_metadata["model_provider"] = effective_provider
        pipeline_metadata["model_name"] = ctx.resolve_model_label()
        _ensure_operator_validation_on_metadata(pipeline_metadata)
        if model_output:
            attach_inference_record_to_metadata(
                pipeline_metadata,
                model_output,
                provider=effective_provider,
                recorded_at=datetime.now(timezone.utc).isoformat(),
                runtime=ctx,
            )
        save_json(pipeline_metadata["metadata_path"], pipeline_metadata)
        pipeline_summary = _build_pipeline_summary(pipeline_metadata)
        batch_eval = pipeline_metadata.get("batch_eval")
        if not (isinstance(batch_eval, dict) and batch_eval.get("experiment_id")):
            invalidate_manual_runs_index()

    success_payload = _build_success_response(
        collage_url=collage_url or "",
        video_url=video_url,
        pipeline_summary=pipeline_summary,
        pipeline_metadata_url=pipeline_metadata_url,
        model_output=model_output or {},
        processing_timings_sec=processing_timings,
        processing_time_sec=float(elapsed.elapsed),
        model_provider=effective_provider,
        pipeline_metadata=pipeline_metadata,
        runtime=ctx,
    )
    if pipeline_metadata is not None:
        success_payload["operator_validation"] = _operator_validation_from_metadata(
            pipeline_metadata
        )
    return success_payload


def health_service() -> dict[str, Any]:
    """Devuelve el estado de salud del backend.

    Incluye información mínima útil para que la HMI muestre estado y para
    que herramientas de monitoreo verifiquen disponibilidad.
    """
    payload: dict[str, Any] = {
        "status": "ok",
        "service": "guardia-tic-backend",
        "active_model": settings.ACTIVE_MODEL,
        "active_model_provider": settings.ACTIVE_MODEL_PROVIDER,
        "model_label": _resolve_model_label(),
        "supported_n": settings.SUPPORTED_N,
        "default_n": settings.DEFAULT_N,
    }
    backend = (settings.LOCAL_INFERENCE_BACKEND or "vllm").strip().lower()
    payload["local_inference_backend"] = backend

    if backend == "vllm":
        try:
            from ai_clients.vllm_client import get_vllm_status

            vllm = get_vllm_status()
            payload["vllm"] = vllm
            payload["ollama"] = None
            if settings.ACTIVE_MODEL_PROVIDER == "local":
                if not vllm.get("reachable"):
                    payload["status"] = "degraded"
                    payload["vllm_hint"] = vllm.get("tunnel_hint")
                elif vllm.get("model_available") is False:
                    payload["status"] = "degraded"
                    payload["vllm_hint"] = vllm.get("error") or "Modelo vLLM no listo"
        except Exception as exc:  # noqa: BLE001
            payload["vllm"] = {"reachable": False, "error": str(exc)}
            if settings.ACTIVE_MODEL_PROVIDER == "local":
                payload["status"] = "degraded"
    else:
        try:
            from ai_clients.ollama_client import get_ollama_status

            ollama = get_ollama_status()
            payload["ollama"] = ollama
            payload["vllm"] = None
            payload["ollama_unified_stage"] = settings.OLLAMA_UNIFIED_STAGE
            payload["ollama_two_stage"] = (
                settings.OLLAMA_TWO_STAGE and not settings.OLLAMA_UNIFIED_STAGE
            )
            if settings.ACTIVE_MODEL_PROVIDER == "local":
                if not ollama.get("reachable"):
                    payload["status"] = "degraded"
                elif ollama.get("using_pc_ollama_by_mistake"):
                    payload["status"] = "degraded"
                    payload["ollama_hint"] = ollama.get("hint")
                elif ollama.get("model_available") is False:
                    payload["status"] = "degraded"
                    payload["ollama_hint"] = (
                        f"Modelo {ollama.get('model_configured')} no disponible. "
                        f"Instalados: {ollama.get('installed_models')}. "
                        "Servicio local en puerto "
                        f"{settings.OLLAMA_SERVICE_PORT}."
                    )
        except Exception as exc:  # noqa: BLE001
            payload["ollama"] = {"reachable": False, "error": str(exc)}
            if settings.ACTIVE_MODEL_PROVIDER == "local":
                payload["status"] = "degraded"
    return payload


# ---------------------------------------------------------------------------
# Servicios de lectura de runs previos (read-only, sin lógica HTTP)
# ---------------------------------------------------------------------------

class RunNotFoundError(GuardiaTICError):
    """Se solicitó un ``clip_id`` que no existe en disco."""


class InvalidOperatorValidationError(GuardiaTICError):
    """Estado de validación del operador no reconocido."""


def _default_operator_validation() -> dict[str, Any]:
    return {
        "status": constants.OPERATOR_VALIDATION_PENDING,
        "updated_at": None,
        "action": None,
        "note": None,
    }


def _normalize_operator_validation(raw: Any) -> dict[str, Any]:
    """Devuelve un dict de validación con forma estable para la HMI."""
    default = _default_operator_validation()
    if not isinstance(raw, dict):
        return default
    status = raw.get("status") or default["status"]
    if status not in constants.OPERATOR_VALIDATIONS:
        status = default["status"]
    return {
        "status": status,
        "updated_at": raw.get("updated_at"),
        "action": raw.get("action"),
        "note": raw.get("note"),
    }


def _operator_validation_from_metadata(metadata: dict[str, Any] | None) -> dict[str, Any]:
    if metadata is None:
        return _default_operator_validation()
    return _normalize_operator_validation(metadata.get("operator_validation"))


def _ensure_operator_validation_on_metadata(metadata: dict[str, Any]) -> None:
    if "operator_validation" not in metadata:
        metadata["operator_validation"] = _default_operator_validation()


def _metadata_path_for(clip_id: str) -> Path:
    return (settings.PIPELINE_METADATA_DIR / f"{clip_id}.json").resolve()


def _is_safe_clip_id(clip_id: str) -> bool:
    """Restringe ``clip_id`` a tokens seguros para componer rutas.

    El generador (``run_visual_representation_pipeline``) emite tokens
    alfanuméricos con guiones bajos; validamos ese alfabeto para evitar
    path traversal en endpoints públicos.
    """
    return (
        bool(clip_id)
        and len(clip_id) <= 128
        and all(c.isalnum() or c in "_-" for c in clip_id)
    )


def get_run_summary_service(clip_id: str) -> dict[str, Any]:
    """Devuelve el ``pipeline_summary`` reabierto a partir de un ``clip_id``.

    No vuelve a ejecutar el pipeline. Lee el JSON persistido.
    """
    if not _is_safe_clip_id(clip_id):
        raise RunNotFoundError(f"clip_id no válido: '{clip_id}'.")

    metadata_path = _metadata_path_for(clip_id)
    if not metadata_path.is_file():
        raise RunNotFoundError(f"No existe metadata para clip_id='{clip_id}'.")

    metadata = _load_pipeline_metadata(metadata_path)
    if metadata is None:
        raise RunNotFoundError(
            f"Metadata corrupta o ilegible para clip_id='{clip_id}'."
        )

    collage_path = metadata.get("collage_path")
    collage_url = _build_collage_url(collage_path) if collage_path else None
    video_url = _build_video_url(metadata.get("clip_path"))
    model_output = _load_latest_model_output_for(clip_id)
    processing_time_sec = metadata.get("processing_time_sec")
    processing_timings = metadata.get("processing_timings_sec")
    run_provider = _detect_provider_for(clip_id)

    model_name = metadata.get("model_name")
    if not model_name and run_provider:
        model_name = _resolve_model_label_for_provider(run_provider)

    record = load_inference_record(metadata, model_output=model_output)
    semantics = build_hmi_semantics(
        metadata,
        model_output,
        provider=run_provider,
    )
    if record is not None:
        semantics["provider"] = {
            "provider": record.provider,
            "local_inference_backend": record.local_inference_backend,
            "model_id": record.model_id,
            "model_label": record.model_label or model_name,
            "prompt_version": record.prompt_version,
            "display_name": "Gemini" if record.provider == "gemini" else "IA Local",
            "display_sub": record.model_id or record.model_label or record.provider,
        }
        if record.severity_level_final:
            semantics["severity"] = {
                "level": record.severity_level_final,
                "label": record.severity_final or record.severity_level_final,
                "source": record.severity_source or "inference_record",
            }
        if record.confidence_origin:
            semantics["confidence"] = {
                "value": record.confidence_value,
                "origin": record.confidence_origin,
                "display_percent": round((record.confidence_value or 0) * 100),
                "label": (
                    f"{round((record.confidence_value or 0) * 100)}% conf. "
                    f"({'modelo' if record.confidence_origin == 'model_confianza' else 'estimada'})"
                ),
            }

    return {
        "clip_id": clip_id,
        "pipeline_summary": _build_pipeline_summary(metadata),
        "pipeline_metadata_url": _build_metadata_url(clip_id),
        "collage_url": collage_url,
        "video_url": video_url,
        "model_output": model_output,
        "model_name": model_name,
        "model_provider": run_provider,
        "hmi_semantics": semantics,
        "processing_timings_sec": (
            processing_timings if isinstance(processing_timings, dict) else None
        ),
        "processing_time_sec": (
            float(processing_time_sec)
            if isinstance(processing_time_sec, (int, float))
            else None
        ),
        "operator_validation": _operator_validation_from_metadata(metadata),
    }


def save_operator_validation_service(
    clip_id: str,
    status: str,
    *,
    action: str | None = None,
    note: str | None = None,
) -> dict[str, Any]:
    """Persiste la validación humana del operador en ``pipeline_metadata``."""
    if not _is_safe_clip_id(clip_id):
        raise RunNotFoundError(f"clip_id no válido: '{clip_id}'.")

    normalized = status.strip().lower()
    if normalized not in constants.OPERATOR_VALIDATIONS:
        raise InvalidOperatorValidationError(
            f"status de validación inválido: '{status}'. "
            f"Válidos: {list(constants.OPERATOR_VALIDATIONS)}"
        )

    metadata_path = _metadata_path_for(clip_id)
    if not metadata_path.is_file():
        raise RunNotFoundError(f"No existe metadata para clip_id='{clip_id}'.")

    metadata = _load_pipeline_metadata(metadata_path)
    if metadata is None:
        raise RunNotFoundError(
            f"Metadata corrupta o ilegible para clip_id='{clip_id}'."
        )

    validation = {
        "status": normalized,
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "action": action,
        "note": (note.strip() if note else None),
    }
    metadata["operator_validation"] = validation
    save_json(metadata_path, metadata)

    _logger.info(
        "Validación operador: clip_id=%s status=%s action=%s",
        clip_id, normalized, action,
    )
    return {
        "clip_id": clip_id,
        "operator_validation": validation,
    }


def _metadata_paths_newest_first() -> list[tuple[float, Path]]:
    """Rutas de metadata ordenadas por mtime (solo ``stat``, sin leer JSON)."""
    metadata_dir = settings.PIPELINE_METADATA_DIR
    if not metadata_dir.is_dir():
        return []
    scored: list[tuple[float, Path]] = []
    for path in metadata_dir.glob("*.json"):
        if not _is_safe_clip_id(path.stem):
            continue
        try:
            scored.append((path.stat().st_mtime, path))
        except OSError as exc:
            _logger.warning("No se pudo stat() %s: %s", path, exc)
    scored.sort(key=lambda x: x[0], reverse=True)
    return scored


def _run_provider_from_metadata(metadata: dict[str, Any], clip_id: str) -> str | None:
    stored = metadata.get("model_provider")
    if isinstance(stored, str) and stored.strip():
        return stored.strip().lower()
    return _detect_provider_for(clip_id)


def _list_category_fields(
    metadata: dict[str, Any],
    batch_eval: dict[str, Any],
) -> tuple[str | None, str | None]:
    """Categoría y slug sin abrir ``gemini_json`` (listado ligero)."""
    category = None
    for key in (
        "categoria_normalizada",
        "predicted_category_normalized",
        "predicted_category",
        "predicted_category_raw",
    ):
        val = batch_eval.get(key) or metadata.get(key)
        if val:
            category = str(val)
            break
    pred_slug = batch_eval.get("predicted_category_slug")
    if not pred_slug and category:
        from evaluation.category_match import normalize_to_slug

        pred_slug, _, _ = normalize_to_slug(category)
    return category, str(pred_slug) if pred_slug else None


def _build_manual_runs_index() -> dict[str, list[tuple[float, str]]]:
    """Construye una vez el índice de análisis unitarios (clip_id por proveedor)."""
    global _manual_runs_index
    if _manual_runs_index is not None:
        return _manual_runs_index

    by_provider: dict[str, list[tuple[float, str]]] = {"gemini": [], "local": []}
    for mtime, path in _metadata_paths_newest_first():
        if _metadata_head_is_batch_lot(path):
            continue
        metadata = _load_pipeline_metadata(path)
        if metadata is None:
            continue
        batch_eval = (
            metadata.get("batch_eval")
            if isinstance(metadata.get("batch_eval"), dict)
            else {}
        )
        if batch_eval.get("experiment_id"):
            continue
        clip_id = path.stem
        prov = _run_provider_from_metadata(metadata, clip_id) or "gemini"
        if prov not in by_provider:
            by_provider[prov] = []
        by_provider[prov].append((mtime, clip_id))

    for rows in by_provider.values():
        rows.sort(key=lambda x: x[0], reverse=True)

    _manual_runs_index = by_provider
    _logger.info(
        "Índice manual runs: gemini=%d local=%d",
        len(by_provider.get("gemini", [])),
        len(by_provider.get("local", [])),
    )
    return _manual_runs_index


def invalidate_manual_runs_index() -> None:
    """Invalida el índice tras un nuevo análisis unitario."""
    global _manual_runs_index
    _manual_runs_index = None


def _metadata_head_is_batch_lot(path: Path) -> bool:
    """Heurística rápida: metadata de clip perteneciente a un lote batch."""
    try:
        head = path.read_text(encoding="utf-8")[:4096]
    except OSError:
        return False
    if '"batch_eval"' not in head:
        return False
    return '"experiment_id"' in head


def _experiment_provider_matches(exp: dict[str, Any], provider: str | None) -> bool:
    if not provider:
        return True
    prov = (exp.get("model_provider") or "").lower()
    if prov in ("gemini", "local"):
        return prov == provider.lower()
    eid = str(exp.get("experiment_id") or "")
    if provider.lower() == "local":
        return "_local_lot_" in eid
    return "_local_lot_" not in eid and (exp.get("role") == "lot" or exp.get("role") == "reference")


def _list_runs_all_scopes(
    *,
    limit: int,
    provider_filter: str | None,
    n_frames: int | None,
    match: str | None,
    gt_filter: str | None,
    pred_filter: str | None,
) -> list[dict[str, Any]]:
    """Unitarios + todos los lotes del proveedor/N visibles en el catálogo."""
    from evaluation.experiment_registry import list_experiments
    from evaluation.experiment_runs import list_runs_from_experiment

    gt_param = gt_filter
    pred_param = pred_filter
    merged: list[dict[str, Any]] = []
    seen: set[str] = set()

    manual = _list_runs_from_metadata_scan(
        limit=limit,
        provider_filter=provider_filter,
        experiment_filter="manual",
        n_frames=n_frames,
        match=match,
        gt_filter=gt_filter,
        pred_filter=pred_filter,
    )
    for row in manual:
        cid = row.get("clip_id")
        if cid and cid not in seen:
            seen.add(cid)
            merged.append(row)

    for exp in list_experiments():
        role = exp.get("role")
        if role not in ("lot", "reference"):
            continue
        if n_frames is not None and exp.get("n_frames") != n_frames:
            continue
        if not _experiment_provider_matches(exp, provider_filter):
            continue
        eid = exp.get("experiment_id")
        if not eid:
            continue
        try:
            lot_runs = list_runs_from_experiment(
                eid,
                limit=min(limit, 80),
                provider=provider_filter,
                n_frames=n_frames,
                match=match,
                ground_truth_category=gt_param,
                predicted_category=pred_param,
            )
        except ValueError:
            continue
        for row in lot_runs:
            cid = row.get("clip_id")
            if cid and cid not in seen:
                seen.add(cid)
                merged.append(row)

    merged.sort(key=lambda r: str(r.get("created_at") or ""), reverse=True)
    return merged[:limit]


def _list_runs_from_metadata_scan(
    *,
    limit: int,
    provider_filter: str | None,
    experiment_filter: str,
    n_frames: int | None,
    match: str | None,
    gt_filter: str | None,
    pred_filter: str | None,
) -> list[dict[str, Any]]:
    """Escaneo de metadata para análisis unitarios (sin leer miles de JSON de modelo)."""
    from evaluation.category_match import categories_match, normalize_to_slug

    items: list[dict[str, Any]] = []
    manual_only = experiment_filter == "manual"

    if manual_only:
        index = _build_manual_runs_index()
        candidates: list[tuple[float, str]] = []
        if provider_filter:
            candidates = list(index.get(provider_filter, []))
        else:
            for rows in index.values():
                candidates.extend(rows)
            candidates.sort(key=lambda x: x[0], reverse=True)

        for mtime, clip_id in candidates:
            if len(items) >= limit:
                break
            path = settings.PIPELINE_METADATA_DIR / f"{clip_id}.json"
            if not path.is_file():
                continue
            metadata = _load_pipeline_metadata(path)
            if metadata is None:
                continue
            batch_eval = (
                metadata.get("batch_eval")
                if isinstance(metadata.get("batch_eval"), dict)
                else {}
            )
            if batch_eval.get("experiment_id"):
                continue
            run_provider = _run_provider_from_metadata(metadata, clip_id)
            if provider_filter is not None and run_provider != provider_filter:
                continue
            run_n = metadata.get("n_requested")
            if n_frames is not None and run_n != n_frames:
                continue
            category, pred_slug = _list_category_fields(metadata, batch_eval)
            cat_match = batch_eval.get("category_match")
            if match == "ok" and cat_match is not True:
                continue
            if match == "fail" and cat_match is not False:
                continue
            if gt_filter and batch_eval.get("ground_truth_category"):
                row_gt, _, _ = normalize_to_slug(batch_eval.get("ground_truth_category"))
                if row_gt != gt_filter:
                    continue
            if pred_filter and pred_slug and pred_slug != pred_filter:
                continue
            collage_path = metadata.get("collage_path")
            items.append(
                {
                    "clip_id": clip_id,
                    "pipeline_metadata_url": _build_metadata_url(clip_id),
                    "collage_url": _build_collage_url(collage_path) if collage_path else None,
                    "video_url": _build_video_url(metadata.get("clip_path")),
                    "n_requested": run_n,
                    "model_provider": run_provider,
                    "category": category,
                    "experiment_id": None,
                    "video_filename": batch_eval.get("video_filename"),
                    "ground_truth_category": batch_eval.get("ground_truth_category"),
                    "category_match": cat_match,
                    "operator_validation": _operator_validation_from_metadata(metadata),
                    "created_at": datetime.fromtimestamp(
                        mtime, tz=timezone.utc
                    ).isoformat(),
                }
            )
        return items

    for mtime, path in _metadata_paths_newest_first():
        if len(items) >= limit:
            break

        clip_id = path.stem

        metadata = _load_pipeline_metadata(path)
        if metadata is None:
            continue

        batch_eval = (
            metadata.get("batch_eval")
            if isinstance(metadata.get("batch_eval"), dict)
            else {}
        )
        run_experiment = batch_eval.get("experiment_id")

        if run_experiment != experiment_filter:
            continue

        run_provider = _run_provider_from_metadata(metadata, clip_id)
        if provider_filter is not None and run_provider != provider_filter:
            continue

        run_n = batch_eval.get("n_frames") or metadata.get("n_requested")
        if n_frames is not None and run_n != n_frames:
            continue

        category, pred_slug = _list_category_fields(metadata, batch_eval)
        cat_match = batch_eval.get("category_match")
        if cat_match is None and pred_slug and batch_eval.get("ground_truth_category"):
            cat_match = categories_match(
                batch_eval.get("ground_truth_category"),
                pred_slug,
            )

        if match == "ok" and cat_match is not True:
            continue
        if match == "fail" and cat_match is not False:
            continue

        if gt_filter and batch_eval.get("ground_truth_category"):
            row_gt, _, _ = normalize_to_slug(batch_eval.get("ground_truth_category"))
            if row_gt != gt_filter:
                continue

        if pred_filter and pred_slug and pred_slug != pred_filter:
            continue

        collage_path = metadata.get("collage_path")
        items.append(
            {
                "clip_id": clip_id,
                "pipeline_metadata_url": _build_metadata_url(clip_id),
                "collage_url": _build_collage_url(collage_path) if collage_path else None,
                "video_url": _build_video_url(metadata.get("clip_path")),
                "n_requested": run_n,
                "model_provider": run_provider,
                "category": category,
                "experiment_id": run_experiment,
                "video_filename": batch_eval.get("video_filename"),
                "ground_truth_category": batch_eval.get("ground_truth_category"),
                "category_match": cat_match,
                "operator_validation": _operator_validation_from_metadata(metadata),
                "created_at": datetime.fromtimestamp(
                    mtime, tz=timezone.utc
                ).isoformat(),
            }
        )

    return items


def list_runs_service(
    limit: int = 50,
    *,
    provider: str | None = None,
    experiment_id: str | None = None,
    n_frames: int | None = None,
    match: str | None = None,
    ground_truth_category: str | None = None,
    predicted_category: str | None = None,
) -> dict[str, Any]:
    """Lista los runs persistidos, ordenados por fecha desc.

    Args:
        limit: tope superior de runs devueltos.
        provider: si se proporciona y vale ``"gemini"`` o ``"local"``,
            filtra el listado a los runs cuya huella en disco apunta a
            ese proveedor (ver ``_detect_provider_for``). Cualquier otro
            valor se ignora silenciosamente para no romper la HMI.

    Itera sobre ``settings.PIPELINE_METADATA_DIR/*.json``, extrae los
    campos visibles para la HMI y devuelve un payload acotado por
    ``limit`` (default 50). Cualquier JSON corrupto se omite y se
    registra en logs, en vez de tumbar el endpoint completo.
    """
    if limit <= 0:
        limit = 50

    provider_filter: str | None = None
    if provider:
        normalized = provider.strip().lower()
        if normalized in ("gemini", "local"):
            provider_filter = normalized

    experiment_filter: str | None = None
    if experiment_id:
        exp = experiment_id.strip()
        if exp == "manual":
            experiment_filter = "manual"
        elif exp == "all":
            experiment_filter = "all"
        elif exp:
            experiment_filter = exp

    from evaluation.category_match import normalize_to_slug

    gt_filter: str | None = None
    if ground_truth_category:
        gt_filter, _, _ = normalize_to_slug(ground_truth_category)

    pred_filter: str | None = None
    if predicted_category:
        pred_filter, _, _ = normalize_to_slug(predicted_category)

    # Lotes versionados: los casos viven en el JSON del experimento (rápido).
    if experiment_filter == "all":
        runs = _list_runs_all_scopes(
            limit=limit,
            provider_filter=provider_filter,
            n_frames=n_frames,
            match=match,
            gt_filter=gt_filter,
            pred_filter=pred_filter,
        )
        return {"runs": runs}

    if experiment_filter and experiment_filter != "manual":
        try:
            from evaluation.experiment_registry import is_known_experiment_id
            from evaluation.experiment_runs import list_runs_from_experiment

            if is_known_experiment_id(experiment_filter):
                runs = list_runs_from_experiment(
                    experiment_filter,
                    limit=limit,
                    provider=provider_filter,
                    n_frames=n_frames,
                    match=match,
                    ground_truth_category=ground_truth_category,
                    predicted_category=predicted_category,
                )
                return {"runs": runs}
        except ValueError:
            pass

    runs = _list_runs_from_metadata_scan(
        limit=limit,
        provider_filter=provider_filter,
        experiment_filter=experiment_filter or "manual",
        n_frames=n_frames,
        match=match,
        gt_filter=gt_filter,
        pred_filter=pred_filter,
    )
    return {"runs": runs}


def get_run_metadata_service(clip_id: str) -> dict[str, Any]:
    """Devuelve la metadata completa de un run previo.

    Pensado para usuarios académicos o herramientas de inspección, no
    para la HMI principal (que sólo consume ``pipeline_summary``).
    """
    if not _is_safe_clip_id(clip_id):
        raise RunNotFoundError(f"clip_id no válido: '{clip_id}'.")

    metadata_path = _metadata_path_for(clip_id)
    if not metadata_path.is_file():
        raise RunNotFoundError(f"No existe metadata para clip_id='{clip_id}'.")

    metadata = _load_pipeline_metadata(metadata_path)
    if metadata is None:
        raise RunNotFoundError(
            f"Metadata corrupta o ilegible para clip_id='{clip_id}'."
        )
    return metadata
