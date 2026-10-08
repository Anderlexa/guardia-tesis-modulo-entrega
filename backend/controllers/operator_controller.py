"""Controller HTTP de la HMI del operador.

Responsabilidad ÚNICA: servir la pantalla principal del operador.
Renderiza ``operator.html`` si existe; de lo contrario sirve un
placeholder HTML mínimo que confirma que el backend está activo.

Esta vista es intencionalmente mínima: la HMI completa (formularios
ricos, panel de resultados estilizado, etc.) se implementa en Fase 5A.
"""

from __future__ import annotations

from pathlib import Path

from fastapi import Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from config import constants, settings


_templates = Jinja2Templates(directory=str(settings.TEMPLATES_DIR))

_OPERATOR_TEMPLATE = Path(settings.TEMPLATES_DIR) / "operator.html"


_PLACEHOLDER_HTML: str = f"""<!DOCTYPE html>
<html lang="es">
<head>
  <meta charset="utf-8" />
  <title>{constants.APP_DISPLAY_NAME} — backend listo</title>
  <style>
    body {{ font-family: system-ui, sans-serif; max-width: 720px; margin: 4rem auto; padding: 0 1rem; color: #1f2937; }}
    code {{ background: #f3f4f6; padding: .15rem .4rem; border-radius: .25rem; }}
    .ok {{ color: #047857; }}
  </style>
</head>
<body>
  <h1>{constants.APP_DISPLAY_NAME}</h1>
  <p class="ok">El backend está activo en localhost.</p>
  <p>La plantilla <code>operator.html</code> aún no está disponible.</p>
  <p>Endpoints útiles:</p>
  <ul>
    <li><code>GET /health</code></li>
    <li><code>POST /process-clip</code> (multipart con <code>clip</code> y <code>n</code>)</li>
    <li><code>GET /runs/&lt;clip_id&gt;</code></li>
    <li><code>GET /runs/&lt;clip_id&gt;/metadata</code></li>
  </ul>
</body>
</html>
"""


def _build_template_context() -> dict:
    """Contexto inyectado en ``operator.html``.

    Solo expone constantes seguras y valores derivados de ``settings``;
    NO inyecta rutas absolutas ni datos por-run (eso lo carga el JS al
    invocar ``POST /process-clip``).
    """
    return {
        "app_name": constants.APP_DISPLAY_NAME,
        "app_subtitle": constants.APP_SUBTITLE,
        "supported_n": settings.SUPPORTED_N,
        "default_n": settings.DEFAULT_N,
        "active_model": settings.ACTIVE_MODEL,
        "active_model_provider": settings.ACTIVE_MODEL_PROVIDER,
        "static_url": settings.STATIC_URL_PATH,
        "hmi_asset_rev": constants.HMI_ASSET_REV,
    }


async def handle_operator_view(request: Request) -> HTMLResponse:
    """Endpoint de ``GET /``.

    Sirve ``operator.html`` si existe; de lo contrario devuelve el
    placeholder HTML estático.

    Nota: Starlette (>=0.40) exige el orden
    ``TemplateResponse(request, name, context)``. El orden antiguo
    ``(name, context)`` provoca que el dict se interprete como nombre de
    plantilla y falla con ``TypeError: unhashable type: 'dict'``.
    """
    if _OPERATOR_TEMPLATE.is_file():
        response = _templates.TemplateResponse(
            request,
            "operator.html",
            _build_template_context(),
        )
        response.headers["Cache-Control"] = "no-cache, must-revalidate"
        return response
    return HTMLResponse(content=_PLACEHOLDER_HTML, status_code=200)
