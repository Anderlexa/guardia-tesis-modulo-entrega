"""Cliente local de inferencia VLM contra Ollama.

Responsabilidad ÚNICA: enviar ``(collage_png + prompt_texto[, schema_json])``
a un runtime local de Ollama y devolver la respuesta cruda como ``str``.
NO parsea, NO normaliza JSON, NO conoce el contrato semántico.

Diseño
------
- Usa la **API nativa** de Ollama (``POST /api/chat``) vía ``httpx``.
- NO usa la compatibilidad OpenAI: regla del proyecto.
- NO añade nuevas dependencias (``httpx`` ya está en ``requirements.txt``).
- El esquema JSON (cuando se pasa) se entrega a Ollama vía el campo
  ``format`` para activar *structured outputs*. La salida sigue siendo
  texto crudo; el parser central del proyecto la procesa después.

Trazabilidad académica
----------------------
Cada llamada exitosa con ``persist=True`` guarda la respuesta cruda en
``data/processed/ollama_raw/<clip_id>__<timestamp>.txt``, alineado con la
convención de Gemini.

Referencias
-----------
- Ollama Structured Outputs: ``format`` acepta un JSON Schema dict.
- Ollama Vision: las imágenes se envían como base64 en
  ``messages[].images``.
- Motor local sugerido: ``qwen2.5vl:7b``.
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
    "analyze_collage_with_ollama",
    "get_ollama_status",
    "list_ollama_models",
    "ping_ollama",
    "probe_ollama_text",
]
"""Re-export explícito.

``LocalVLMRequestError`` vive ahora en ``core.exceptions`` (canon del
dominio); se re-exporta desde aquí para no romper imports históricos del
estilo ``from ai_clients.ollama_client import LocalVLMRequestError``.
"""


_logger = get_logger(__name__)


# ---------------------------------------------------------------------------
# Timeouts
# ---------------------------------------------------------------------------
#
# La inferencia visual puede tardar varios minutos segun hardware y carga.
def _ollama_http_timeout() -> httpx.Timeout:
    read_sec = max(60.0, float(settings.OLLAMA_READ_TIMEOUT_SEC))
    return httpx.Timeout(connect=5.0, read=read_sec, write=30.0, pool=5.0)

_CHAT_ENDPOINT = "/api/chat"
_TAGS_ENDPOINT = "/api/tags"


# ---------------------------------------------------------------------------
# Helpers internos
# ---------------------------------------------------------------------------

def _ollama_base_url(override: str | None = None) -> str:
    return (override or settings.OLLAMA_BASE_URL).rstrip("/")


def _resolve_model_name(model_name: str | None) -> str:
    """Nombre del modelo tal como lo espera Ollama."""
    return (model_name or settings.OLLAMA_MODEL or settings.DEFAULT_OLLAMA_MODEL).strip()


def _looks_like_pc_ollama(installed: list[str]) -> bool:
    """True si parece un servicio local con un modelo distinto al esperado."""
    if not installed:
        return False
    lowered = [m.lower() for m in installed]
    if any("qwen2.5vl" in m and ("32" in m or "7b" in m) for m in lowered):
        return False
    has_minicpm = any("minicpm" in m for m in lowered)
    if has_minicpm:
        return False
    return all("qwen" in m for m in lowered)


def _wrong_endpoint_hint(base_url: str, installed: list[str]) -> str:
    port = settings.OLLAMA_SERVICE_PORT
    return (
        "El servicio Ollama no expone el modelo esperado. "
        f"Configura OLLAMA_BASE_URL=http://127.0.0.1:{port} "
        f"Modelos vistos en {base_url}: {installed}"
    )


def _model_is_available(requested: str, available: list[str]) -> bool:
    """Comprueba si el modelo pedido coincide con algún tag instalado."""
    req = requested.strip().lower()
    if not req:
        return False
    req_base = req.split(":")[0]
    for tag in available:
        t = tag.strip().lower()
        if t == req or t.startswith(req_base):
            return True
        if req in t or t.startswith(req):
            return True
    return False


def list_ollama_models(base_url: str | None = None) -> list[str]:
    """Lista los nombres de modelos instalados en Ollama (``GET /api/tags``)."""
    url = _ollama_base_url(base_url)
    try:
        with httpx.Client(base_url=url, timeout=5.0) as client:
            res = client.get(_TAGS_ENDPOINT)
        if res.status_code != 200:
            return []
        data = res.json()
        models = data.get("models") if isinstance(data, dict) else None
        if not isinstance(models, list):
            return []
        names: list[str] = []
        for item in models:
            if isinstance(item, dict) and item.get("name"):
                names.append(str(item["name"]))
        return names
    except httpx.RequestError:
        return []


def get_ollama_status(base_url: str | None = None) -> dict[str, Any]:
    """Estado rápido de Ollama para health-check y diagnósticos."""
    url = _ollama_base_url(base_url)
    model = _resolve_model_name(None)
    reachable = ping_ollama(url)
    installed = list_ollama_models(url) if reachable else []
    wrong_pc = reachable and _looks_like_pc_ollama(installed)
    model_ok = _model_is_available(model, installed) if installed else None
    hint = _wrong_endpoint_hint(url, installed) if wrong_pc else None
    return {
        "reachable": reachable,
        "base_url": url,
        "model_configured": model,
        "model_available": model_ok,
        "installed_models": installed,
        "using_pc_ollama_by_mistake": wrong_pc,
        "hint": hint,
    }


def probe_ollama_text(
    prompt: str = "Responde en una sola línea: OK",
    *,
    model_name: str | None = None,
    base_url: str | None = None,
) -> str:
    """Prueba mínima de inferencia textual (sin imagen) contra ``/api/generate``."""
    url = _ollama_base_url(base_url)
    resolved = _resolve_model_name(model_name)
    try:
        with httpx.Client(base_url=url, timeout=_ollama_http_timeout()) as client:
            res = client.post(
                "/api/generate",
                json={
                    "model": resolved,
                    "prompt": prompt,
                    "stream": False,
                },
            )
    except httpx.RequestError as exc:
        raise LocalVLMRequestError(
            f"No se pudo conectar con Ollama en {url}: {exc}"
        ) from exc
    if res.status_code != 200:
        raise LocalVLMRequestError(
            f"Ollama /api/generate HTTP {res.status_code}: {res.text[:300]}"
        )
    data = res.json()
    text = data.get("response") if isinstance(data, dict) else None
    if not isinstance(text, str) or not text.strip():
        raise LocalVLMRequestError("Ollama devolvió respuesta textual vacía.")
    return text.strip()


def _resolve_clip_id(collage_path: Path, override: str | None) -> str:
    """Determina el ``clip_id`` usado para nombrar el archivo persistido."""
    if override:
        return override
    return collage_path.stem


def _encode_image_b64(image_path: Path) -> str:
    """Devuelve la imagen como string base64 sin prefijo ``data:``.

    Ollama recibe imágenes en ``messages[].images`` como una lista de
    strings base64 puros (no data-URLs).
    """
    raw_bytes = image_path.read_bytes()
    return base64.b64encode(raw_bytes).decode("ascii")


_IM_END = "<|" + "im_end|>"
_IM_START = "<|" + "im_start|>"
_OLLAMA_RAW_MARKERS = ("<|endoftext|>", _IM_END, _IM_START)


def _sanitize_ollama_raw_text(raw_text: str) -> str:
    """Recorta basura post-JSON (tokens de control y relleno del modelo)."""
    text = raw_text.strip()
    for marker in _OLLAMA_RAW_MARKERS:
        if marker in text:
            text = text.split(marker, 1)[0].strip()
    return text


def _build_chat_payload(
    *,
    model_name: str,
    prompt_text: str,
    image_b64: str,
    schema_json: dict | None,
    use_ollama_json_mode: bool = False,
) -> dict[str, Any]:
    """Construye el payload del POST a ``/api/chat``.

    - ``stream=False`` para recibir una sola respuesta.
    - ``format`` solo se incluye si el caller pasa schema (Ollama lo
      acepta como JSON Schema dict).
    - ``temperature=0`` cuando hay schema, para reducir ruido y aumentar
      la probabilidad de salida válida.
    """
    predict_cap = int(settings.OLLAMA_NUM_PREDICT)
    temp = float(settings.OLLAMA_TEMPERATURE)
    options: dict[str, Any] = {
        "num_ctx": int(settings.OLLAMA_NUM_CTX),
        "num_predict": predict_cap,
        "temperature": temp,
        "stop": ["<|endoftext|>", _IM_END],
    }
    if schema_json is not None or use_ollama_json_mode:
        options["temperature"] = min(temp, 0.1)
        if use_ollama_json_mode and schema_json is None:
            options["num_predict"] = min(predict_cap, 512)
        elif schema_json is not None:
            # Schema compacto: JSON ~350-700 tokens; >600 suele degenerar en repeticiones.
            options["num_predict"] = min(predict_cap, 600)

    payload: dict[str, Any] = {
        "model": model_name,
        "stream": False,
        "messages": [
            {
                "role": "user",
                "content": prompt_text,
                "images": [image_b64],
            }
        ],
        "options": options,
        "keep_alive": "30m",
    }
    if use_ollama_json_mode:
        # Qwen en Ollama: el schema dict grande provoca arrays sin cerrar; "json" es más estable.
        payload["format"] = "json"
    elif schema_json is not None:
        payload["format"] = schema_json
    return payload


def _extract_message_content(response_json: dict[str, Any]) -> str:
    """Extrae ``message.content`` del payload no-streaming.

    Lanza ``LocalVLMRequestError`` si la respuesta no tiene la forma
    esperada para evitar devolver strings vacíos o ``None`` silenciosos.
    """
    message = response_json.get("message")
    if not isinstance(message, dict):
        raise LocalVLMRequestError(
            "Respuesta de Ollama sin campo 'message'. "
            f"Recibido: {response_json!r}"
        )
    content = message.get("content")
    if not isinstance(content, str):
        raise LocalVLMRequestError(
            "Respuesta de Ollama con 'message.content' no textual. "
            f"Recibido: {content!r}"
        )
    return content.strip()


def _persist_raw_response(text: str, clip_id: str) -> Path:
    """Guarda la respuesta cruda y devuelve la ruta absoluta."""
    ensure_dir(settings.OLLAMA_RAW_DIR)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    target = (settings.OLLAMA_RAW_DIR / f"{clip_id}__{timestamp}.txt").resolve()
    target.write_text(text, encoding="utf-8")
    return target


# ---------------------------------------------------------------------------
# API pública
# ---------------------------------------------------------------------------

def analyze_collage_with_ollama(
    collage_path: str | Path,
    prompt_text: str,
    *,
    clip_id: str | None = None,
    model_name: str | None = None,
    persist: bool = True,
    schema_json: dict | None = None,
    use_ollama_json_mode: bool = False,
) -> str:
    """Envía ``collage_path`` + ``prompt_text`` al VLM local y devuelve la respuesta cruda.

    Args:
        collage_path: ruta absoluta al PNG del collage numerado.
        prompt_text: prompt construido por
            ``core.prompts.build_gemini_prompt`` (reusable para ambos
            proveedores; el contrato JSON oficial es el mismo).
        clip_id: identificador del run para nombrar el archivo crudo
            persistido. Si es ``None``, se deriva del stem del collage.
        model_name: nombre del modelo Ollama. Si es ``None``, se usa
            ``settings.DEFAULT_OLLAMA_MODEL``.
        persist: si es ``True`` (default), guarda la respuesta cruda en
            ``data/processed/ollama_raw/``. Útil ponerlo en ``False``
            para dry-runs y tests.
        schema_json: si se proporciona, se entrega a Ollama vía el campo
            ``format`` para forzar JSON conforme a ese schema
            (structured outputs). La salida sigue siendo texto crudo;
            el parser central se encarga del resto.

    Returns:
        Texto crudo devuelto por el modelo (str).

    Raises:
        LocalVLMRequestError: si el collage no existe, si Ollama no
            responde, si el modelo está ausente, si la respuesta llega
            vacía o si el payload no tiene la forma esperada.
    """
    collage = Path(collage_path)
    if not collage.exists() or not collage.is_file():
        raise LocalVLMRequestError(
            f"Collage no encontrado o no es archivo: {collage}"
        )

    resolved_model = _resolve_model_name(model_name)
    base_url = _ollama_base_url()

    installed = list_ollama_models(base_url)
    if installed and not _model_is_available(resolved_model, installed):
        if _looks_like_pc_ollama(installed):
            raise LocalVLMRequestError(_wrong_endpoint_hint(base_url, installed))
        raise LocalVLMRequestError(
            f"Modelo '{resolved_model}' no está en Ollama ({base_url}). "
            f"Instalados: {installed}. "
            "Verifica OLLAMA_BASE_URL y /api/tags."
        )

    image_b64 = _encode_image_b64(collage)
    payload = _build_chat_payload(
        model_name=resolved_model,
        prompt_text=prompt_text,
        image_b64=image_b64,
        schema_json=schema_json,
        use_ollama_json_mode=use_ollama_json_mode,
    )

    _logger.info(
        "Solicitando inferencia local: model=%s collage=%s schema=%s base_url=%s",
        resolved_model, collage.name, bool(schema_json), base_url,
    )

    try:
        with httpx.Client(base_url=base_url, timeout=_ollama_http_timeout()) as client:
            response = client.post(_CHAT_ENDPOINT, json=payload)
    except httpx.ConnectError as exc:
        raise LocalVLMRequestError(
            f"No se pudo conectar con Ollama en {base_url}. "
            "Verifica que el servicio esté corriendo (`ollama serve`)."
        ) from exc
    except httpx.ReadTimeout as exc:
        raise LocalVLMRequestError(
            f"Timeout esperando respuesta del modelo '{resolved_model}'. "
            "Considera usar un modelo más pequeño o verificar la carga del sistema."
        ) from exc
    except httpx.RequestError as exc:
        raise LocalVLMRequestError(
            f"Error de red al llamar a Ollama ({base_url}): {exc}"
        ) from exc

    if response.status_code != 200:
        body_preview = response.text[:400] if response.text else "<vacío>"
        hint = ""
        if "requires more system memory" in body_preview:
            hint = (
                " CAUSA: RAM insuficiente. Cierra aplicaciones pesadas "
                "o usa un modelo más ligero."
            )
        raise LocalVLMRequestError(
            f"Ollama respondió HTTP {response.status_code} para modelo "
            f"'{resolved_model}'.{hint} Detalle: {body_preview}"
        )

    try:
        response_json = response.json()
    except json.JSONDecodeError as exc:
        raise LocalVLMRequestError(
            f"Ollama devolvió contenido no-JSON en /api/chat: {exc}"
        ) from exc

    raw_text = _sanitize_ollama_raw_text(_extract_message_content(response_json))
    if not raw_text:
        raise LocalVLMRequestError(
            f"El modelo local '{resolved_model}' devolvió respuesta vacía."
        )

    resolved_clip_id = _resolve_clip_id(collage, clip_id)
    raw_path: Path | None = None
    if persist:
        raw_path = _persist_raw_response(raw_text, resolved_clip_id)

    _logger.info(
        "Ollama respondió: model=%s collage=%s chars=%d persisted=%s raw_path=%s",
        resolved_model, collage.name, len(raw_text), persist, raw_path,
    )
    return raw_text


def ping_ollama(base_url: str | None = None, timeout_sec: float = 3.0) -> bool:
    """Pequeño helper para diagnósticos: verifica que Ollama responda.

    Llama a ``GET /api/tags`` (lista de modelos disponibles). Útil para
    el script de smoke test y para una futura health-check del backend.
    No lanza: devuelve ``True`` si el servicio respondió 200, ``False``
    en cualquier otro caso.
    """
    url = _ollama_base_url(base_url)
    try:
        with httpx.Client(base_url=url, timeout=timeout_sec) as client:
            res = client.get(_TAGS_ENDPOINT)
        return res.status_code == 200
    except httpx.RequestError:
        return False
