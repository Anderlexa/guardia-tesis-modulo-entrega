"""Contrato central de trazabilidad por run (``InferenceRecord``).

Coexiste con ``pipeline_metadata/<clip_id>.json`` legacy: los runs nuevos
incluyen la clave ``inference_record``; los antiguos se rehidratan con
``load_inference_record()`` sin migración masiva.
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Final

from pydantic import BaseModel, ConfigDict, Field

from config import constants, settings
from core.category_catalog import TAXONOMY_VERSION
from core.prompt_registry import resolve_prompt_version_for_provider
from core.runtime_context import InferenceRuntimeContext
from core.semantic_contract import resolve_confidence, resolve_fallback, resolve_severity
from core.utils import load_json

INFERENCE_RECORD_SCHEMA_VERSION: Final[str] = "inference_record_v1"
ANOMALY_OUTPUT_SCHEMA_VERSION: Final[str] = "anomaly_output_v2"
NORMALIZER_VERSION: Final[str] = "category_normalizer_v2_incidentes"

INFERENCE_RECORD_METADATA_KEY: Final[str] = "inference_record"
_VLLM_RAW_DIR: Final[Path] = settings.PROCESSED_DIR / "vllm_raw"


class SelectedFrameRecord(BaseModel):
    """Fotograma seleccionado con trazabilidad de movimiento."""

    model_config = ConfigDict(extra="forbid")

    position: int = Field(..., ge=1)
    frame_index: int = Field(..., ge=0)
    timestamp_sec: float = Field(..., ge=0.0)
    motion_score: float | None = None
    delta: float | None = None
    prominence: float | None = None


class InferenceRecordSchema(BaseModel):
    """Contrato único de trazabilidad por ejecución (run)."""

    model_config = ConfigDict(extra="forbid")

    run_id: str = Field(..., min_length=1)
    clip_id: str = Field(..., min_length=1)
    clip_path: str | None = None
    dataset_source: str = Field(
        ...,
        description="Origen: manual_hmi, batch_ucf, script, unknown.",
    )
    timestamp_utc: str = Field(..., min_length=1)

    provider: str = Field(..., description="gemini | local")
    local_inference_backend: str | None = Field(
        default=None,
        description="vllm | ollama cuando provider=local.",
    )
    model_id: str | None = Field(
        default=None,
        description="Identificador real del modelo (p. ej. gemini-3.1-pro-preview).",
    )
    model_label: str | None = Field(
        default=None,
        description="Etiqueta humana persistida en metadata (model_name).",
    )

    prompt_version: str | None = None
    schema_version: str = ANOMALY_OUTPUT_SCHEMA_VERSION
    normalizer_version: str = NORMALIZER_VERSION
    taxonomy_version: str = TAXONOMY_VERSION
    inference_record_schema_version: str = INFERENCE_RECORD_SCHEMA_VERSION

    frame_selection_strategy_id: str | None = None
    frame_selection_strategy_storage: str | None = None
    fallback_used: bool = False
    fallback_reason: str | None = None

    selected_frames: list[SelectedFrameRecord] = Field(default_factory=list)

    raw_output_path: str | None = None
    normalized_output_path: str | None = None
    motion_timeline_path: str | None = None
    collage_path: str | None = None

    category_final: str | None = None
    category_slug_final: str | None = None
    severity_final: str | None = None
    severity_level_final: str | None = None
    confidence_value: float | None = Field(default=None, ge=0.0, le=1.0)
    confidence_origin: str | None = Field(
        default=None,
        description="model_confianza | heuristic_motion | unavailable",
    )
    severity_source: str | None = Field(
        default=None,
        description="taxonomy_v2_slug | legacy_keyword_label | unknown",
    )

    normalization_repairs: list[str] = Field(default_factory=list)
    repair_flags: dict[str, bool] = Field(default_factory=dict)

    provenance_notes: list[str] = Field(
        default_factory=list,
        description="Advertencias cuando un campo se infirió (históricos).",
    )


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def infer_severity_from_category(category: str | None) -> tuple[str, str]:
    """Compat legacy: delega en ``resolve_severity`` (slug/etiqueta)."""
    resolved = resolve_severity(category_label=category)
    return resolved["level"], resolved["label"]


def _latest_artifact_path(directory: Path, clip_id: str, suffix: str) -> str | None:
    if not clip_id or not directory.is_dir():
        return None
    try:
        candidates = sorted(
            directory.glob(f"{clip_id}__*{suffix}"),
            key=lambda p: p.name,
            reverse=True,
        )
    except OSError:
        return None
    if not candidates:
        candidates = sorted(
            directory.glob(f"{clip_id}{suffix}"),
            key=lambda p: p.name,
            reverse=True,
        )
    return str(candidates[0].resolve()) if candidates else None


def _resolve_raw_output_path(clip_id: str, provider: str | None) -> str | None:
    prov = (provider or "").strip().lower()
    if prov == "gemini":
        return _latest_artifact_path(settings.GEMINI_RAW_DIR, clip_id, ".txt")
    if prov == "local":
        backend = (settings.LOCAL_INFERENCE_BACKEND or "vllm").strip().lower()
        if backend == "vllm":
            path = _latest_artifact_path(_VLLM_RAW_DIR, clip_id, ".txt")
            if path:
                return path
        return _latest_artifact_path(settings.OLLAMA_RAW_DIR, clip_id, ".txt")
    for directory in (
        settings.GEMINI_RAW_DIR,
        _VLLM_RAW_DIR,
        settings.OLLAMA_RAW_DIR,
    ):
        path = _latest_artifact_path(directory, clip_id, ".txt")
        if path:
            return path
    return None


def _resolve_normalized_output_path(clip_id: str) -> str | None:
    return _latest_artifact_path(settings.GEMINI_JSON_DIR, clip_id, ".json")


def _resolve_dataset_source(metadata: dict[str, Any]) -> str:
    batch_eval = metadata.get("batch_eval")
    if isinstance(batch_eval, dict) and batch_eval.get("experiment_id"):
        return "batch_ucf"
    clip_path = str(metadata.get("clip_path") or "")
    if "raw_clips" in clip_path.replace("\\", "/"):
        if settings.BATCH_CLIPS_FOLDER_NAME.replace(" ", "") in clip_path.replace(" ", ""):
            return "batch_ucf"
        return "manual_hmi"
    return "unknown"


def _build_selected_frames(metadata: dict[str, Any]) -> list[SelectedFrameRecord]:
    timeline = metadata.get("selected_frame_timeline")
    deltas = metadata.get("selected_deltas") or metadata.get("aufm_selected_deltas") or []
    proms = metadata.get("selected_prominences") or metadata.get("aufm_selected_prominences") or []

    if isinstance(timeline, list) and timeline:
        frames: list[SelectedFrameRecord] = []
        for i, item in enumerate(timeline):
            if not isinstance(item, dict):
                continue
            frames.append(
                SelectedFrameRecord(
                    position=int(item.get("position") or i + 1),
                    frame_index=int(item.get("frame_index") or 0),
                    timestamp_sec=float(item.get("timestamp_sec") or 0.0),
                    motion_score=(
                        float(item["motion_score"])
                        if item.get("motion_score") is not None
                        else None
                    ),
                    delta=float(deltas[i]) if i < len(deltas) else None,
                    prominence=float(proms[i]) if i < len(proms) else None,
                )
            )
        return frames

    indices = metadata.get("selected_indices") or []
    timestamps = metadata.get("selected_timestamps_sec") or []
    scores = metadata.get("motion_scores") or []
    out: list[SelectedFrameRecord] = []
    for i, idx in enumerate(indices):
        out.append(
            SelectedFrameRecord(
                position=i + 1,
                frame_index=int(idx),
                timestamp_sec=float(timestamps[i]) if i < len(timestamps) else 0.0,
                motion_score=float(scores[i]) if i < len(scores) else None,
                delta=float(deltas[i]) if i < len(deltas) else None,
                prominence=float(proms[i]) if i < len(proms) else None,
            )
        )
    return out


def _resolve_model_id(provider: str) -> str | None:
    if provider == "gemini":
        return settings.GEMINI_MODEL_NAME
    backend = (settings.LOCAL_INFERENCE_BACKEND or "vllm").strip().lower()
    if backend == "vllm":
        return settings.VLLM_MODEL
    return settings.OLLAMA_MODEL or settings.DEFAULT_OLLAMA_MODEL


def _fallback_reason(metadata: dict[str, Any]) -> str | None:
    return resolve_fallback(metadata).get("reason")


def _collect_normalization_repairs(model_output: dict[str, Any] | None) -> tuple[list[str], dict[str, bool]]:
    repairs: list[str] = []
    flags: dict[str, bool] = {}
    if not model_output:
        return repairs, flags
    if model_output.get("normalization_corrected"):
        flags["normalization_corrected"] = True
        reason = model_output.get("normalization_reason")
        if reason:
            repairs.append(str(reason))
    return repairs, flags


def build_inference_record(
    metadata: dict[str, Any],
    model_output: dict[str, Any] | None,
    *,
    provider: str,
    recorded_at: str | None = None,
    provenance_notes: list[str] | None = None,
    runtime: InferenceRuntimeContext | None = None,
) -> InferenceRecordSchema:
    """Construye el contrato desde metadata legacy + salida del modelo."""
    clip_id = str(metadata.get("clip_id") or "").strip()
    if not clip_id:
        raise ValueError("metadata sin clip_id; no se puede construir InferenceRecord.")

    prov = (provider or metadata.get("model_provider") or "unknown").strip().lower()
    local_backend: str | None = None
    if runtime is not None:
        prov = runtime.provider
        local_backend = runtime.local_inference_backend
    elif prov == "local":
        local_backend = (settings.LOCAL_INFERENCE_BACKEND or "vllm").strip().lower()

    category_label = None
    category_slug = None
    if model_output:
        category_label = (
            model_output.get("categoria_normalizada")
            or model_output.get("category")
        )
        category_slug = model_output.get("category_slug")
        if not category_slug and category_label:
            from core.category_catalog import spanish_label_to_slug

            category_slug = spanish_label_to_slug(str(category_label))

    severity = resolve_severity(
        category_slug=category_slug,
        category_label=category_label,
    )
    severity_level, severity_label = severity["level"], severity["label"]
    confidence = resolve_confidence(model_output, metadata)
    confidence_value = confidence.get("value")
    confidence_origin = confidence.get("origin")
    repairs, repair_flags = _collect_normalization_repairs(model_output)

    notes = list(provenance_notes or [])
    raw_path = _resolve_raw_output_path(clip_id, prov)
    if raw_path is None:
        notes.append("raw_output_path:inferred_from_disk_missing")
    norm_path = _resolve_normalized_output_path(clip_id)
    if norm_path is None and model_output:
        notes.append("normalized_output_path:inferred_from_disk_missing")

    strategy_id = metadata.get("selection_strategy_id")
    if strategy_id is None and metadata.get("selection_strategy"):
        storage = str(metadata["selection_strategy"])
        for sid, stor in constants.FRAME_SELECTION_STRATEGY_STORAGE.items():
            if stor == storage:
                strategy_id = sid
                break

    motion_path = metadata.get("motion_timeline_png_path") or metadata.get(
        "motion_timeline_csv_path"
    )

    return InferenceRecordSchema(
        run_id=clip_id,
        clip_id=clip_id,
        clip_path=metadata.get("clip_path"),
        dataset_source=_resolve_dataset_source(metadata),
        timestamp_utc=recorded_at or metadata.get("inference_record_timestamp") or _utc_now_iso(),
        provider=prov if prov in ("gemini", "local") else "unknown",
        local_inference_backend=local_backend,
        model_id=(
            runtime.model_id
            if runtime is not None
            else (_resolve_model_id(prov) if prov in ("gemini", "local") else None)
        ),
        model_label=(
            runtime.resolve_model_label()
            if runtime is not None
            else metadata.get("model_name")
        ),
        prompt_version=(
            runtime.prompt_version
            if runtime is not None
            else (
                resolve_prompt_version_for_provider(prov)
                if prov in ("gemini", "local")
                else None
            )
        ),
        frame_selection_strategy_id=strategy_id,
        frame_selection_strategy_storage=metadata.get("selection_strategy"),
        fallback_used=bool(metadata.get("fallback_used")),
        fallback_reason=_fallback_reason(metadata),
        selected_frames=_build_selected_frames(metadata),
        raw_output_path=raw_path,
        normalized_output_path=norm_path,
        motion_timeline_path=str(motion_path) if motion_path else None,
        collage_path=metadata.get("collage_path"),
        category_final=category_label,
        category_slug_final=category_slug,
        severity_final=severity_label,
        severity_level_final=severity_level,
        severity_source=severity.get("source"),
        confidence_value=confidence_value,
        confidence_origin=confidence_origin,
        normalization_repairs=repairs,
        repair_flags=repair_flags,
        provenance_notes=notes,
    )


def attach_inference_record_to_metadata(
    metadata: dict[str, Any],
    model_output: dict[str, Any] | None,
    *,
    provider: str,
    recorded_at: str | None = None,
    runtime: InferenceRuntimeContext | None = None,
) -> dict[str, Any]:
    """Añade ``inference_record`` al dict de metadata sin eliminar claves legacy."""
    record = build_inference_record(
        metadata,
        model_output,
        provider=provider,
        recorded_at=recorded_at,
        runtime=runtime,
    )
    metadata[INFERENCE_RECORD_METADATA_KEY] = record.model_dump()
    metadata["inference_record_schema_version"] = INFERENCE_RECORD_SCHEMA_VERSION
    return metadata


def _is_safe_clip_id(clip_id: str) -> bool:
    return (
        bool(clip_id)
        and len(clip_id) <= 128
        and all(c.isalnum() or c in "_-" for c in clip_id)
    )


def _detect_provider_from_disk(clip_id: str) -> str | None:
    """Huella en raw (sin depender de ``backend.services``)."""
    if not _is_safe_clip_id(clip_id):
        return None

    def _latest_mtime(directory: Path) -> float | None:
        try:
            mtimes = [p.stat().st_mtime for p in directory.glob(f"{clip_id}__*.txt")]
        except OSError:
            return None
        return max(mtimes) if mtimes else None

    gemini_t = _latest_mtime(settings.GEMINI_RAW_DIR)
    ollama_t = _latest_mtime(settings.OLLAMA_RAW_DIR)
    vllm_t = _latest_mtime(_VLLM_RAW_DIR)
    local_candidates = [t for t in (ollama_t, vllm_t) if t is not None]
    local_t = max(local_candidates) if local_candidates else None

    if gemini_t is None and local_t is None:
        return None
    if gemini_t is None:
        return "local"
    if local_t is None:
        return "gemini"
    return "gemini" if gemini_t >= local_t else "local"


def _load_latest_normalized_output(clip_id: str) -> dict[str, Any] | None:
    if not _is_safe_clip_id(clip_id):
        return None
    try:
        candidates = sorted(
            settings.GEMINI_JSON_DIR.glob(f"{clip_id}__*.json"),
            reverse=True,
        )
    except OSError:
        return None
    for path in candidates:
        try:
            loaded = load_json(path)
        except (OSError, TypeError, ValueError):
            continue
        if isinstance(loaded, dict):
            return loaded
    return None


def load_inference_record(
    source: dict[str, Any] | str | Path,
    *,
    model_output: dict[str, Any] | None = None,
    rehydrate_if_missing: bool = True,
) -> InferenceRecordSchema | None:
    """Lector tolerante: usa ``inference_record`` embebido o rehidrata desde legacy."""
    metadata: dict[str, Any] | None
    if isinstance(source, dict):
        metadata = source
    else:
        try:
            loaded = load_json(source)
        except (OSError, TypeError, ValueError):
            return None
        metadata = loaded if isinstance(loaded, dict) else None

    if metadata is None:
        return None

    embedded = metadata.get(INFERENCE_RECORD_METADATA_KEY)
    if isinstance(embedded, dict):
        try:
            return InferenceRecordSchema.model_validate(embedded)
        except Exception:
            if not rehydrate_if_missing:
                return None

    if not rehydrate_if_missing:
        return None

    clip_id = str(metadata.get("clip_id") or "").strip()
    if not clip_id:
        return None

    prov = metadata.get("model_provider")
    if not prov:
        prov = _detect_provider_from_disk(clip_id) or settings.ACTIVE_MODEL_PROVIDER

    if model_output is None:
        model_output = _load_latest_normalized_output(clip_id)

    notes = ["rehydrated_from_legacy_metadata"]
    if not metadata.get("model_provider"):
        notes.append("provider:inferred_from_disk_or_settings")
    if not metadata.get("model_name"):
        notes.append("model_label:missing_in_metadata")
    if not metadata.get("selection_strategy_id"):
        notes.append("frame_selection_strategy_id:missing_in_metadata")

    try:
        return build_inference_record(
            metadata,
            model_output,
            provider=str(prov),
            provenance_notes=notes,
        )
    except (ValueError, TypeError, KeyError, AttributeError):
        return None
