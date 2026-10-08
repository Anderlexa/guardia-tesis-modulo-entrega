"""Paquete de configuración del sistema guardia_tic.

Expone los submódulos `settings` y `constants` para que el resto del
proyecto pueda importarlos como:

    from config import settings, constants

o bien:

    from config.settings import SUPPORTED_N, DEFAULT_N
"""

from . import constants, settings

__all__ = ["constants", "settings"]
