"""Política de ejecución batch para IA local (Ollama): anti-saturación y reintentos."""

from __future__ import annotations

import time
from typing import Any

from config import settings
from core import get_logger


_logger = get_logger(__name__)

_RETRYABLE_CODES = frozenset({
    "local_vlm_request_error",
    "invalid_json_output",
    "unexpected_error",
})


def local_batch_preflight() -> dict[str, Any]:
    """Comprueba túnel + modelo antes de iniciar el lote completo (300 clips)."""
    backend = (settings.LOCAL_INFERENCE_BACKEND or "vllm").strip().lower()
    if backend == "vllm":
        from ai_clients.vllm_client import ping_vllm

        ok = ping_vllm()
        return {
            "ok": ok,
            "inference_backend": "vllm",
            "vllm_base_url": settings.VLLM_BASE_URL,
            "vllm_model": settings.VLLM_MODEL,
            "message": None if ok else (
                "vLLM no responde en "
                f"{settings.VLLM_BASE_URL}. "
                "Verifica VLLM_BASE_URL y el servicio de inferencia "
                "(ventana aparte) y verifica GET /v1/models."
            ),
        }

    from ai_clients.ollama_client import get_ollama_status

    status = get_ollama_status(settings.OLLAMA_BASE_URL)
    ok = bool(status.get("reachable")) and status.get("model_available") is not False
    return {
        "ok": ok,
        "inference_backend": "ollama",
        "ollama": status,
        "message": None if ok else (
            "Ollama no listo. Verifica OLLAMA_BASE_URL y /api/tags."
        ),
    }


def build_local_run_config(n_frames: int) -> dict[str, Any]:
    """Metadatos de corrida (persistidos en results.json como Gemini)."""
    backend = (settings.LOCAL_INFERENCE_BACKEND or "vllm").strip().lower()
    base = {
        "provider": "local",
        "inference_backend": backend,
        "n_frames": n_frames,
        "inter_clip_delay_sec": settings.BATCH_LOCAL_INTER_CLIP_DELAY_SEC,
        "cooldown_every_n_clips": settings.BATCH_LOCAL_COOLDOWN_EVERY_N,
        "cooldown_sec": settings.BATCH_LOCAL_COOLDOWN_SEC,
        "max_retries_per_clip": settings.BATCH_LOCAL_MAX_RETRIES,
        "estimated_minutes_batch": round(
            settings.BATCH_EVAL_CLIP_COUNT
            * (settings.BATCH_LOCAL_ESTIMATED_SEC_PER_CLIP + settings.BATCH_LOCAL_INTER_CLIP_DELAY_SEC)
            / 60,
            0,
        ),
    }
    if backend == "vllm":
        from core.prompts import PROMPT_VERSION_VLLM

        base.update(
            {
                "model_name": settings.VLLM_MODEL,
                "vllm_base_url": settings.VLLM_BASE_URL,
                "vllm_temperature": settings.VLLM_TEMPERATURE,
                "vllm_top_p": settings.VLLM_TOP_P,
                "vllm_max_tokens": settings.VLLM_MAX_TOKENS,
                "vllm_seed": settings.VLLM_SEED,
                "vllm_addendum_version": settings.VLLM_ADDENDUM_VERSION,
                "prompt_version": PROMPT_VERSION_VLLM,
                "vllm_prompt_mode": "v5_gemini_system_plus_vllm_addendum_v3",
                "calibration_reference": "iter_06_v3_n9_hayfix",
                "batch_n_frames": n_frames,
            }
        )
        return base
    base.update(
        {
            "model_name": settings.OLLAMA_MODEL,
            "ollama_base_url": settings.OLLAMA_BASE_URL,
            "ollama_unified_stage": settings.OLLAMA_UNIFIED_STAGE,
            "ollama_two_stage": settings.OLLAMA_TWO_STAGE and not settings.OLLAMA_UNIFIED_STAGE,
            "ollama_num_ctx": settings.OLLAMA_NUM_CTX,
            "ollama_num_predict": settings.OLLAMA_NUM_PREDICT,
            "ollama_temperature": settings.OLLAMA_TEMPERATURE,
        }
    )
    return base


def _is_retryable_payload(payload: dict[str, Any]) -> bool:
    if payload.get("success"):
        return False
    err = payload.get("error")
    if isinstance(err, dict):
        code = str(err.get("code") or "")
        detail = str(err.get("detail") or err.get("message") or "").lower()
        if code in _RETRYABLE_CODES:
            return True
        if "timeout" in detail or "ollama" in detail:
            return True
    return False


def process_clip_with_retries(
    *,
    clip_source: str,
    n: int,
    provider: str = "local",
    ollama_unified_stage: bool | None = None,
    selection_strategy: str | None = None,
) -> dict[str, Any]:
    """Un clip con reintentos acotados (solo errores transitorios)."""
    from backend.services import process_clip_service

    max_retries = max(0, int(settings.BATCH_LOCAL_MAX_RETRIES))
    delay = float(settings.BATCH_LOCAL_RETRY_DELAY_SEC)
    last: dict[str, Any] = {"success": False, "error": {"message": "sin intentos"}}

    for attempt in range(1, max_retries + 2):
        last = process_clip_service(
            clip_source=clip_source,
            n=n,
            provider_override=provider,
            ollama_unified_stage=ollama_unified_stage,
            selection_strategy=selection_strategy,
        )
        if last.get("success") or not _is_retryable_payload(last):
            return last
        if attempt <= max_retries:
            _logger.warning(
                "Reintento batch local clip (%s/%s): %s",
                attempt,
                max_retries,
                last.get("error"),
            )
            time.sleep(delay)
    return last


def inter_clip_pause(clip_index: int) -> None:
    """Pausa entre clips para no saturar GPU/API."""
    delay = float(settings.BATCH_LOCAL_INTER_CLIP_DELAY_SEC)
    if delay > 0:
        time.sleep(delay)
    every_n = int(settings.BATCH_LOCAL_COOLDOWN_EVERY_N)
    cool = float(settings.BATCH_LOCAL_COOLDOWN_SEC)
    if every_n > 0 and cool > 0 and clip_index > 0 and clip_index % every_n == 0:
        _logger.info("Cooldown batch local (%ds) tras clip %d", cool, clip_index)
        time.sleep(cool)
