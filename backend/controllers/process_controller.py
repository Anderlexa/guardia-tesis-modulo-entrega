"""Controller HTTP de procesamiento de clip.

Responsabilidad ÚNICA: delegar en ``backend.services.process_clip_service``.
Las dependencias HTTP de FastAPI (`Form`, `UploadFile`) se declaran en
``backend.routes`` para que esta función quede framework-agnóstica y
testeable sin ASGI.
"""

from __future__ import annotations

from typing import Any

from fastapi import UploadFile

from backend.services import process_clip_service


async def handle_process_clip(
    clip: UploadFile,
    n: int,
    *,
    provider: str | None = None,
    selection_strategy: str | None = None,
) -> dict[str, Any]:
    """Endpoint de ``POST /process-clip``.

    Devuelve el dict uniforme construido por ``process_clip_service``.
    El servicio nunca lanza: errores se reportan dentro del payload con
    ``success=False`` y un mapping ``error`` consistente.
    """
    return process_clip_service(
        clip_source=clip,
        n=n,
        provider_override=provider,
        selection_strategy=selection_strategy,
    )
