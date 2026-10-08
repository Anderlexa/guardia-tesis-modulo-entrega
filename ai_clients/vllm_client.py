"""Cliente vLLM compatible con API OpenAI.

Envia collage PNG y prompt de sistema al servicio configurado.
"""

from __future__ import annotations

import base64
import json
from datetime import datetime
from pathlib import Path
from typing import Any

import httpx

from config import settings
from core import LocalVLMRequestError, get_logger
from core.utils import ensure_dir


__all__ = [
    "LocalVLMRequestError",
    "analyze_collage_with_vllm",
    "ping_vllm",
    "get_vllm_status",
]

_logger = get_logger(__name__)

_VLLM_RAW_DIR = settings.PROCESSED_DIR / "vllm_raw"
_CHAT_PATH = "/chat/completions"
_USER_INTRO = (
    "Analiza el collage CCTV adjunto (PNG con fotogramas numerados 1..N). "
    "Inspecciona cada celda antes de clasificar; el evento puede ser breve. "
    "Responde únicamente con el JSON del prompt del sistema (sin markdown)."
)


def _vllm_base() -> str:
    return (settings.VLLM_BASE_URL or "").rstrip("/")


def _vllm_headers() -> dict[str, str]:
    key = (settings.VLLM_API_KEY or "").strip()
    headers: dict[str, str] = {"Content-Type": "application/json"}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    return headers


def _http_timeout() -> httpx.Timeout:
    return httpx.Timeout(connect=10.0, read=600.0, write=60.0, pool=10.0)


def _png_data_url(image_path: Path) -> str:
    raw = image_path.read_bytes()
    b64 = base64.standard_b64encode(raw).decode("ascii")
    return f"data:image/png;base64,{b64}"


def _build_messages(*, prompt_text: str, image_path: Path) -> list[dict[str, Any]]:
    """``prompt_text`` = ``build_gemini_prompt`` (v5); va solo en system (no duplicar)."""
    system = (prompt_text or "").strip()
    if not system:
        system = _USER_INTRO
    return [
        {"role": "system", "content": system},
        {
            "role": "user",
            "content": [
                {"type": "text", "text": _USER_INTRO},
                {
                    "type": "image_url",
                    "image_url": {"url": _png_data_url(image_path)},
                },
            ],
        },
    ]


def _build_payload(*, prompt_text: str, image_path: Path) -> dict[str, Any]:
    return {
        "model": (settings.VLLM_MODEL or "Qwen/Qwen2.5-VL-72B-Instruct").strip(),
        "temperature": float(settings.VLLM_TEMPERATURE),
        "top_p": float(settings.VLLM_TOP_P),
        "max_tokens": int(settings.VLLM_MAX_TOKENS),
        "seed": int(settings.VLLM_SEED),
        "messages": _build_messages(prompt_text=prompt_text, image_path=image_path),
    }


def get_vllm_status() -> dict[str, Any]:
    """Estado para health/HMI (túnel + modelo expuesto)."""
    base = _vllm_base()
    out: dict[str, Any] = {
        "reachable": False,
        "base_url": base,
        "model_configured": settings.VLLM_MODEL,
        "inference_backend": "vllm",
        "tunnel_hint": "Verifica VLLM_BASE_URL y el servicio de inferencia local.",
    }
    try:
        r = httpx.get(
            f"{base}/models",
            headers=_vllm_headers(),
            timeout=httpx.Timeout(5.0),
        )
        if r.status_code != 200:
            out["error"] = f"HTTP {r.status_code}"
            if r.status_code == 404 and settings.APP_PORT:
                try:
                    from urllib.parse import urlparse

                    parsed = urlparse(base)
                    if parsed.port == int(settings.APP_PORT):
                        out["error"] = (
                            f"HTTP 404: puerto {parsed.port} es el backend FastAPI, "
                            "no vLLM. Revisa VLLM_BASE_URL y el puerto del servicio."
                        )
                except (TypeError, ValueError):
                    pass
            return out
        data = r.json()
        models = data.get("data") if isinstance(data, dict) else None
        if isinstance(models, list) and models:
            m0 = models[0] if isinstance(models[0], dict) else {}
            out["reachable"] = True
            out["model_available"] = True
            out["model_id"] = m0.get("id")
            out["max_model_len"] = m0.get("max_model_len")
        else:
            out["error"] = "sin modelos en /v1/models"
    except httpx.HTTPError as exc:
        out["error"] = str(exc)
    return out


def ping_vllm() -> bool:
    """True si ``GET /v1/models`` responde."""
    return bool(get_vllm_status().get("reachable"))


def _extract_content(data: dict[str, Any]) -> str:
    choices = data.get("choices")
    if not isinstance(choices, list) or not choices:
        raise LocalVLMRequestError(f"vLLM sin choices: {data!r}")
    msg = choices[0].get("message") if isinstance(choices[0], dict) else None
    if not isinstance(msg, dict):
        raise LocalVLMRequestError(f"vLLM choice sin message: {choices[0]!r}")
    content = msg.get("content")
    if not isinstance(content, str) or not content.strip():
        raise LocalVLMRequestError("vLLM devolvió content vacío.")
    return content.strip()


def _persist_raw(text: str, clip_id: str) -> Path:
    ensure_dir(_VLLM_RAW_DIR)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    target = (_VLLM_RAW_DIR / f"{clip_id}__{ts}.txt").resolve()
    target.write_text(text, encoding="utf-8")
    return target


def analyze_collage_with_vllm(
    collage_path: str | Path,
    prompt_text: str,
    *,
    clip_id: str | None = None,
    persist: bool = True,
) -> str:
    """Inferencia multimodal sobre collage PNG vía vLLM OpenAI API."""
    path = Path(collage_path).resolve()
    if not path.is_file():
        raise LocalVLMRequestError(f"Collage no encontrado: {path}")

    resolved_clip = (clip_id or path.stem).strip()
    url = f"{_vllm_base()}{_CHAT_PATH}"
    payload = _build_payload(prompt_text=prompt_text, image_path=path)

    _logger.info(
        "vLLM chat: model=%s clip=%s image=%s",
        payload["model"],
        resolved_clip,
        path.name,
    )

    try:
        resp = httpx.post(
            url,
            json=payload,
            headers=_vllm_headers(),
            timeout=_http_timeout(),
        )
    except httpx.HTTPError as exc:
        raise LocalVLMRequestError(f"Error HTTP vLLM: {exc}") from exc

    if resp.status_code >= 400:
        detail = resp.text[:800]
        raise LocalVLMRequestError(
            f"vLLM HTTP {resp.status_code}: {detail}"
        )

    try:
        data = resp.json()
    except json.JSONDecodeError as exc:
        raise LocalVLMRequestError("vLLM devolvió cuerpo no JSON.") from exc

    text = _extract_content(data)
    if persist:
        saved = _persist_raw(text, resolved_clip)
        _logger.info("vLLM raw guardado: %s", saved)

    return text
