"""Cliente para enviar el collage numerado a Gemini.

Responsabilidad ÚNICA: envío de (collage_png + prompt_texto) al modelo y
persistencia de la respuesta cruda. NO parsea, NO normaliza, NO toca
backend ni frontend.

Trazabilidad académica
----------------------
Cada llamada exitosa guarda la respuesta cruda en
``data/processed/gemini_raw/<clip_id>__<timestamp>.txt`` para que el
experimento sea reproducible y auditable.
"""

from __future__ import annotations

import json
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from PIL import Image, ImageFilter

from config import settings
from core import GeminiRequestError, get_logger
from core.utils import ensure_dir


_logger = get_logger(__name__)


def _build_generation_config(*, max_output_tokens: int | None = None) -> dict[str, Any]:
    """Parámetros de generación: JSON + decodificación conservadora para clasificación.

    No se usa ``response_schema`` en la API; el contrato se valida con Pydantic
    en ``core.validators.validate_anomaly_output_dict``.
    """
    cfg: dict[str, Any] = {
        "response_mime_type": "application/json",
        "temperature": settings.GEMINI_TEMPERATURE,
        "top_p": settings.GEMINI_TOP_P,
    }
    token_limit = (
        int(max_output_tokens)
        if max_output_tokens is not None
        else int(settings.GEMINI_MAX_OUTPUT_TOKENS)
    )
    if token_limit > 0:
        cfg["max_output_tokens"] = token_limit
    return cfg


def _is_json_truncated(text: str) -> bool:
    """Detecta JSON de collage cortado (p. ej. ``finish_reason=MAX_TOKENS``)."""
    stripped = text.strip()
    if not stripped.startswith("{"):
        return False
    if stripped.endswith("}"):
        try:
            json.loads(stripped)
            return False
        except json.JSONDecodeError:
            return True
    return True


_COMPACT_JSON_RETRY_SUFFIX = (
    "\n\n[CIERRE OBLIGATORIO] Responde SOLO un JSON válido y cerrado con `}`. "
    "Incluye evidencias_clave (máximo 2 strings cortos) y trigger_frame_index. "
    "Mantén justificacion_breve en una sola frase."
)


def _build_safety_settings(mode: str) -> dict[Any, Any] | None:
    """Construye umbrales de seguridad según el modo de configuración."""
    try:
        from google.generativeai.types import HarmBlockThreshold, HarmCategory  # type: ignore[import-not-found]
    except ImportError:
        return None

    categories = (
        HarmCategory.HARM_CATEGORY_HARASSMENT,
        HarmCategory.HARM_CATEGORY_HATE_SPEECH,
        HarmCategory.HARM_CATEGORY_SEXUALLY_EXPLICIT,
        HarmCategory.HARM_CATEGORY_DANGEROUS_CONTENT,
    )
    if hasattr(HarmCategory, "HARM_CATEGORY_CIVIC_INTEGRITY"):
        categories = (*categories, HarmCategory.HARM_CATEGORY_CIVIC_INTEGRITY)

    normalized = (mode or "surveillance").strip().lower()
    if normalized == "default":
        return None
    threshold = (
        HarmBlockThreshold.BLOCK_NONE
        if normalized == "none"
        else HarmBlockThreshold.BLOCK_ONLY_HIGH
    )
    return {cat: threshold for cat in categories}


def _image_fallback_variants(image: Image.Image) -> list[tuple[str, Image.Image]]:
    """Variantes progresivas cuando Gemini bloquea el collage (violencia CCTV)."""
    rgb = image.convert("RGB")
    w, h = rgb.size
    half = rgb.resize((max(64, w // 2), max(64, h // 2)), Image.Resampling.LANCZOS)
    half_blur = half.filter(ImageFilter.GaussianBlur(radius=6))
    return [
        ("original", rgb),
        ("scaled_50", half),
        ("scaled_50_blur6", half_blur),
    ]


def _safety_modes_to_try() -> list[str]:
    """Secuencia de modos: primero el configurado, luego relajación si bloquea."""
    primary = (settings.GEMINI_SAFETY_MODE or "surveillance").strip().lower()
    if primary == "default":
        return ["default", "none"]
    if primary == "none":
        return ["none"]
    return ["surveillance", "none"]


def _block_reason_label(response: Any) -> str | None:
    feedback = getattr(response, "prompt_feedback", None)
    if feedback is None:
        return None
    block_reason = getattr(feedback, "block_reason", None)
    if block_reason is None:
        return None
    name = getattr(block_reason, "name", None)
    return name if name else str(block_reason)


def _extract_text_from_response(response: Any) -> str:
    """Lee texto del primer candidato sin usar ``response.text`` (falla si está vacío)."""
    candidates = getattr(response, "candidates", None) or []
    if not candidates:
        reason = _block_reason_label(response) or "sin_candidatos"
        raise GeminiRequestError(
            "Respuesta bloqueada por filtros de seguridad de Gemini "
            f"(block_reason={reason})."
        )

    parts: list[Any] = []
    content = getattr(candidates[0], "content", None)
    if content is not None:
        parts = list(getattr(content, "parts", None) or [])

    chunks: list[str] = []
    for part in parts:
        text = getattr(part, "text", None)
        if text:
            chunks.append(text)

    if chunks:
        text = "".join(chunks).strip()
        finish = getattr(candidates[0], "finish_reason", None)
        finish_name = getattr(finish, "name", None) if finish is not None else None
        if text.startswith("{") and not text.rstrip().endswith("}"):
            _logger.warning(
                "Gemini devolvió JSON posiblemente truncado (finish_reason=%s, chars=%d).",
                finish_name or finish,
                len(text),
            )
        return text

    finish = getattr(candidates[0], "finish_reason", None)
    finish_name = getattr(finish, "name", None) if finish is not None else None
    raise GeminiRequestError(
        "Gemini no devolvió texto utilizable "
        f"(finish_reason={finish_name or finish or 'desconocido'})."
    )


def _is_safety_block_error(exc: BaseException) -> bool:
    msg = str(exc).lower()
    return (
        "bloqueada por filtros" in msg
        or "block_reason" in msg
        or "empty_candidates" in msg
        or "candidates` is empty" in msg
        or "blocked prompt" in msg
    )


def _is_transient_error(exc: BaseException) -> bool:
    msg = str(exc).lower()
    return any(
        token in msg
        for token in ("429", "rate limit", "quota", "timeout", "503", "500", "resource exhausted")
    )


def _transient_retry_delay_sec(exc: BaseException, attempt: int) -> float:
    msg = str(exc).lower()
    if "429" in msg or "quota" in msg:
        return min(90.0 * attempt, 300.0)
    return min(2.0 ** attempt, 30.0)


def _resolve_clip_id(collage_path: Path, override: str | None) -> str:
    """Determina el ``clip_id`` a usar en el filename del archivo crudo."""
    if override:
        return override
    return collage_path.stem


def _persist_raw_response(text: str, clip_id: str) -> Path:
    """Guarda la respuesta cruda y devuelve la ruta absoluta."""
    ensure_dir(settings.GEMINI_RAW_DIR)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    target = (settings.GEMINI_RAW_DIR / f"{clip_id}__{timestamp}.txt").resolve()
    target.write_text(text, encoding="utf-8")
    return target


def _call_gemini_once(
    *,
    prompt_text: str,
    image: Image.Image,
    resolved_model: str,
    safety_mode: str,
    max_output_tokens: int | None = None,
) -> str:
    import google.generativeai as genai  # type: ignore[import-not-found]

    gen_cfg = _build_generation_config(max_output_tokens=max_output_tokens)
    safety_settings = _build_safety_settings(safety_mode)
    if safety_settings is not None:
        model = genai.GenerativeModel(
            resolved_model,
            generation_config=gen_cfg,
            safety_settings=safety_settings,
        )
    else:
        model = genai.GenerativeModel(
            resolved_model,
            generation_config=gen_cfg,
        )
    response = model.generate_content([prompt_text, image])
    return _extract_text_from_response(response)


def analyze_collage_with_gemini(
    collage_path: str | Path,
    prompt_text: str,
    *,
    clip_id: str | None = None,
    model_name: str | None = None,
    persist: bool = True,
) -> str:
    """Envía ``collage_path`` + ``prompt_text`` a Gemini y devuelve la respuesta cruda.

    Args:
        collage_path: ruta absoluta al PNG del collage generado por
            ``video_pipeline.pipeline_service``.
        prompt_text: prompt construido por ``core.prompts.build_gemini_prompt``.
        clip_id: identificador del run, usado para nombrar el archivo
            crudo persistido. Si es ``None``, se deriva del stem del
            collage.
        model_name: nombre del modelo Gemini. Si es ``None``, se usa
            ``settings.GEMINI_MODEL_NAME``.
        persist: si es ``True`` (default), guarda la respuesta cruda en
            ``data/processed/gemini_raw/``. Útil ponerlo en ``False``
            para dry-runs y tests.

    Returns:
        Texto crudo devuelto por el modelo (str). La persistencia del
        archivo crudo es un efecto colateral controlado por ``persist``.

    Raises:
        GeminiRequestError: si la clave de API está vacía, si el SDK no
            está instalado, si el collage no existe o si la llamada al
            modelo falla por cualquier motivo.
    """
    if not settings.GEMINI_API_KEY:
        raise GeminiRequestError(
            "GEMINI_API_KEY ausente. Defínala en variables de entorno del sistema "
            "(GEMINI_API_KEY o GOOGLE_API_KEY) o en .env."
        )

    collage = Path(collage_path)
    if not collage.exists() or not collage.is_file():
        raise GeminiRequestError(f"Collage no encontrado o no es archivo: {collage}")

    try:
        import google.generativeai as genai  # type: ignore[import-not-found]
    except ImportError as exc:
        raise GeminiRequestError(
            "El paquete 'google-generativeai' no está instalado. "
            "Ejecute: pip install google-generativeai"
        ) from exc

    resolved_model = model_name or settings.GEMINI_MODEL_NAME
    resolved_clip_id = _resolve_clip_id(collage, clip_id)
    max_retries = max(1, int(settings.GEMINI_MAX_RETRIES))
    modes = _safety_modes_to_try()

    try:
        genai.configure(api_key=settings.GEMINI_API_KEY)
        image = Image.open(collage)
    except GeminiRequestError:
        raise
    except Exception as exc:
        raise GeminiRequestError(
            f"Fallo preparando la llamada a Gemini ({resolved_model}): {exc}"
        ) from exc

    last_exc: Exception | None = None
    raw_text = ""
    image_variants = _image_fallback_variants(image)

    for variant_name, variant_image in image_variants:
        for safety_mode in modes:
            for attempt in range(1, max_retries + 1):
                try:
                    raw_text = _call_gemini_once(
                        prompt_text=prompt_text,
                        image=variant_image,
                        resolved_model=resolved_model,
                        safety_mode=safety_mode,
                    )
                    if variant_name != "original" or safety_mode != modes[0]:
                        _logger.warning(
                            "Gemini respondió con fallback: variant=%s safety=%s clip=%s",
                            variant_name,
                            safety_mode,
                            resolved_clip_id,
                        )
                    break
                except GeminiRequestError as exc:
                    last_exc = exc
                    if _is_safety_block_error(exc):
                        _logger.warning(
                            "Gemini bloqueó (variant=%s mode=%s clip=%s): %s",
                            variant_name,
                            safety_mode,
                            resolved_clip_id,
                            exc,
                        )
                        raw_text = ""
                        break
                    if _is_transient_error(exc) and attempt < max_retries:
                        delay = _transient_retry_delay_sec(exc, attempt)
                        _logger.warning(
                            "Reintento Gemini %d/%d en %.1fs (%s)",
                            attempt,
                            max_retries,
                            delay,
                            exc,
                        )
                        time.sleep(delay)
                        continue
                    raise
                except Exception as exc:
                    wrapped = GeminiRequestError(
                        f"Fallo en la llamada a Gemini ({resolved_model}): {exc}"
                    )
                    last_exc = wrapped
                    if _is_transient_error(exc) and attempt < max_retries:
                        delay = _transient_retry_delay_sec(exc, attempt)
                        _logger.warning(
                            "Reintento Gemini %d/%d en %.1fs (%s)",
                            attempt,
                            max_retries,
                            delay,
                            exc,
                        )
                        time.sleep(delay)
                        continue
                    raise wrapped from exc
            if raw_text:
                break
        if raw_text:
            break

    if not raw_text:
        if last_exc is not None:
            raise last_exc
        raise GeminiRequestError("Gemini devolvió una respuesta vacía.")

    if _is_json_truncated(raw_text):
        retry_tokens = max(int(settings.GEMINI_MAX_OUTPUT_TOKENS), 4096)
        compact_prompt = prompt_text + _COMPACT_JSON_RETRY_SUFFIX
        _logger.warning(
            "JSON truncado de Gemini; reintento compacto clip=%s tokens=%d",
            resolved_clip_id,
            retry_tokens,
        )
        for safety_mode in modes:
            try:
                retry_text = _call_gemini_once(
                    prompt_text=compact_prompt,
                    image=image_variants[0][1],
                    resolved_model=resolved_model,
                    safety_mode=safety_mode,
                    max_output_tokens=retry_tokens,
                )
                if retry_text and not _is_json_truncated(retry_text):
                    raw_text = retry_text
                    break
                if retry_text and len(retry_text) > len(raw_text):
                    raw_text = retry_text
            except GeminiRequestError as exc:
                _logger.warning("Reintento compacto falló (%s): %s", safety_mode, exc)

    raw_path: Path | None = None
    if persist:
        raw_path = _persist_raw_response(raw_text, resolved_clip_id)

    _logger.info(
        "Gemini respondió: model=%s collage=%s chars=%d persisted=%s raw_path=%s",
        resolved_model,
        collage.name,
        len(raw_text),
        persist,
        raw_path,
    )
    return raw_text
