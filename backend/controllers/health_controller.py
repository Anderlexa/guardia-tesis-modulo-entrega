"""Controller HTTP de health-check.

Responsabilidad ÚNICA: delegar en ``backend.services.health_service``.
"""

from __future__ import annotations

from typing import Any

from backend.services import health_service


async def handle_health() -> dict[str, Any]:
    """Endpoint de ``GET /health``."""
    return health_service()
