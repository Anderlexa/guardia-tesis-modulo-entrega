"""Política batch Gemini: pausas, reintentos ante 429/cuota y mensajes claros."""

from __future__ import annotations

import time
from typing import Any

from config import settings
from core import get_logger


_logger = get_logger(__name__)

_RETRYABLE_CODES = frozenset({
    "gemini_request_error",
    "invalid_json_output",
    "unexpected_error",
})


def _error_text(payload: dict[str, Any]) -> str:
    err = payload.get("error")
    if isinstance(err, dict):
        return " ".join(
            str(err.get(k) or "")
            for k in ("code", "message", "detail")
        ).lower()
    return str(err or "").lower()


def is_quota_or_rate_limit(payload: dict[str, Any]) -> bool:
    hay = _error_text(payload)
    return "429" in hay or "quota" in hay or "rate limit" in hay or "rate-limit" in hay


def _is_retryable_payload(payload: dict[str, Any]) -> bool:
    if payload.get("success"):
        return False
    err = payload.get("error")
    if isinstance(err, dict):
        code = str(err.get("code") or "")
        if code in _RETRYABLE_CODES:
            return True
    hay = _error_text(payload)
    return "timeout" in hay or "429" in hay or "quota" in hay


def _retry_delay_sec(payload: dict[str, Any], attempt: int) -> float:
    if is_quota_or_rate_limit(payload):
        base = float(settings.BATCH_GEMINI_QUOTA_RETRY_DELAY_SEC)
        return min(base * attempt, float(settings.BATCH_GEMINI_QUOTA_RETRY_MAX_SEC))
    return min(float(settings.BATCH_GEMINI_RETRY_DELAY_SEC) * (2 ** (attempt - 1)), 60.0)


def process_clip_with_retries(
    *,
    clip_source: str,
    n: int,
    provider: str = "gemini",
    selection_strategy: str | None = None,
) -> dict[str, Any]:
    """Un clip Gemini con reintentos (429/cuota, red, JSON inválido)."""
    from backend.services import process_clip_service

    max_retries = max(0, int(settings.BATCH_GEMINI_MAX_RETRIES))
    last: dict[str, Any] = {"success": False, "error": {"message": "sin intentos"}}

    for attempt in range(1, max_retries + 2):
        last = process_clip_service(
            clip_source=clip_source,
            n=n,
            provider_override=provider,
            selection_strategy=selection_strategy,
        )
        if last.get("success") or not _is_retryable_payload(last):
            if not last.get("success") and is_quota_or_rate_limit(last):
                err = last.get("error")
                if isinstance(err, dict):
                    err = dict(err)
                    err["code"] = "gemini_quota_exceeded"
                    err["message"] = (
                        "Cuota o límite de Gemini agotado (HTTP 429). "
                        "Revisa facturación en Google AI Studio y reanuda el lote más tarde."
                    )
                    last["error"] = err
            return last
        if attempt <= max_retries:
            delay = _retry_delay_sec(last, attempt)
            _logger.warning(
                "Reintento batch Gemini (%s/%s) en %.0fs: %s",
                attempt,
                max_retries,
                delay,
                last.get("error"),
            )
            time.sleep(delay)
    return last


def inter_clip_pause(clip_index: int) -> None:
    """Pausa entre clips para no disparar 429 en ráfaga."""
    delay = float(settings.BATCH_GEMINI_INTER_CLIP_DELAY_SEC)
    if delay > 0:
        time.sleep(delay)
    every_n = int(settings.BATCH_GEMINI_COOLDOWN_EVERY_N)
    cool = float(settings.BATCH_GEMINI_COOLDOWN_SEC)
    if every_n > 0 and cool > 0 and clip_index > 0 and clip_index % every_n == 0:
        _logger.info("Cooldown batch Gemini (%ds) tras clip %d", cool, clip_index)
        time.sleep(cool)
