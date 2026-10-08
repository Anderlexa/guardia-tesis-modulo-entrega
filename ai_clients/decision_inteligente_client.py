"""Cliente HTTP al clasificador del ingeniero (ngrok / DecisionInteligente).

La API remota devuelve solo::

    {"respuesta_prompt": "<texto del modelo, a menudo JSON en markdown>"}

No expone el contrato ``AnomalyOutputSchema`` directamente. Para obtener la
misma salida que Gemini en guardia_tic, el texto de ``respuesta_prompt`` se
pasa por ``extract_json_from_model_response`` y ``normalize_anomaly_output``.
"""

from __future__ import annotations

import base64
import io
from pathlib import Path
from typing import Any

import httpx
from PIL import Image

from config import settings
from core import GeminiRequestError, get_logger


_logger = get_logger(__name__)

DEFAULT_URL = (
    "https://treponemal-heavenwardly-lamonica.ngrok-free.dev/DecisionInteligente"
)


def _headers() -> dict[str, str]:
    return {
        "ngrok-skip-browser-warning": "true",
        "Content-Type": "application/json",
        "Accept": "application/json",
        "User-Agent": "guardia_tic-decision-inteligente/1.0",
    }


def _collage_to_jpeg_b64(collage_path: str | Path, *, max_side: int = 768) -> str:
    path = Path(collage_path)
    if not path.is_file():
        raise FileNotFoundError(f"Collage no encontrado: {path}")
    img = Image.open(path)
    img.thumbnail((max_side, max_side))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=85)
    return base64.standard_b64encode(buf.getvalue()).decode("ascii")


def post_decision_inteligente(
    *,
    prompt_text: str,
    collage_path: str | Path,
    video_src: str = "clip.mp4",
    subclip_path: str = "clips/clip.mp4",
    url: str | None = None,
    timeout_sec: float | None = None,
) -> dict[str, Any]:
    """POST al endpoint remoto. Devuelve el JSON crudo de la API (dict)."""
    endpoint = (url or getattr(settings, "DECISION_INTELIGENTE_URL", None) or DEFAULT_URL).strip()
    timeout = float(timeout_sec or getattr(settings, "DECISION_INTELIGENTE_TIMEOUT_SEC", 300.0))
    frame_b64 = _collage_to_jpeg_b64(collage_path)

    payload = {
        "FramesIngresos": [
            {
                "prompt": prompt_text,
                "video_src": video_src,
                "subclip_path": subclip_path,
                "frame": frame_b64,
            }
        ]
    }

    _logger.info("DecisionInteligente POST %s (prompt %d chars)", endpoint, len(prompt_text))
    try:
        with httpx.Client(timeout=timeout) as client:
            response = client.post(endpoint, json=payload, headers=_headers())
    except httpx.RequestError as exc:
        raise GeminiRequestError(
            f"No se pudo conectar con DecisionInteligente ({endpoint}): {exc}"
        ) from exc

    if response.status_code != 200:
        body = (response.text or "")[:500]
        raise GeminiRequestError(
            f"DecisionInteligente HTTP {response.status_code}: {body or '(sin cuerpo)'}"
        )

    try:
        data = response.json()
    except ValueError as exc:
        raise GeminiRequestError(
            f"DecisionInteligente no devolvió JSON: {response.text[:300]}"
        ) from exc

    if not isinstance(data, dict):
        raise GeminiRequestError("DecisionInteligente: cuerpo JSON no es un objeto.")
    return data


def extract_respuesta_prompt(api_response: dict[str, Any]) -> str:
    """Texto del modelo (equivalente a la respuesta cruda de Gemini)."""
    text = api_response.get("respuesta_prompt")
    if not isinstance(text, str) or not text.strip():
        raise GeminiRequestError(
            "DecisionInteligente: falta o está vacío el campo 'respuesta_prompt'."
        )
    return text.strip()


def analyze_collage_with_decision_inteligente(
    *,
    collage_path: str | Path,
    prompt_text: str,
    video_src: str = "clip.mp4",
    subclip_path: str = "clips/clip.mp4",
    url: str | None = None,
) -> str:
    """Devuelve solo el texto del modelo (misma capa que ``gemini_client`` crudo)."""
    data = post_decision_inteligente(
        prompt_text=prompt_text,
        collage_path=collage_path,
        video_src=video_src,
        subclip_path=subclip_path,
        url=url,
    )
    return extract_respuesta_prompt(data)


def analyze_collage_to_guardia_contract(
    *,
    collage_path: str | Path,
    prompt_text: str,
    clip_id: str,
    n_frames: int,
    video_src: str = "clip.mp4",
    subclip_path: str = "clips/clip.mp4",
    persist: bool = False,
    url: str | None = None,
) -> dict[str, Any]:
    """Mismo contrato final que ``analyze_visual_representation`` (Gemini)."""
    from ai_clients.json_normalizer import normalize_anomaly_output
    from ai_clients.response_parser import extract_json_from_model_response

    raw_text = analyze_collage_with_decision_inteligente(
        collage_path=collage_path,
        prompt_text=prompt_text,
        video_src=video_src,
        subclip_path=subclip_path,
        url=url,
    )
    parsed = extract_json_from_model_response(raw_text)
    return normalize_anomaly_output(
        parsed,
        clip_id=clip_id,
        persist=persist,
        n_frames=n_frames,
    )
