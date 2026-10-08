"""Logging común y reutilizable del sistema guardia_tic.

Expone una sola función pública, `get_logger`, que devuelve un logger
configurado con salida a consola y archivo rotado dentro de
``settings.LOGS_DIR``. La configuración es idempotente: invocar
``get_logger`` varias veces con el mismo nombre NO duplica handlers.

Este módulo NO debe contener lógica de negocio.
"""

from __future__ import annotations

import logging
import sys
from logging.handlers import RotatingFileHandler
from typing import Final

from config import settings


_LOG_FILE_NAME: Final[str] = "guardia_tic.log"
_LOG_FORMAT: Final[str] = "%(asctime)s | %(levelname)-7s | %(name)s | %(message)s"
_DATE_FORMAT: Final[str] = "%Y-%m-%d %H:%M:%S"
_MAX_BYTES: Final[int] = 2_000_000
_BACKUP_COUNT: Final[int] = 3

_CONFIGURED_FLAG: Final[str] = "_guardia_tic_configured"


def get_logger(name: str, level: int = logging.INFO) -> logging.Logger:
    """Devuelve un logger reutilizable con salida a consola y a archivo.

    El archivo de log es único para toda la aplicación
    (``settings.LOGS_DIR / guardia_tic.log``) con rotación simple.

    Args:
        name: nombre del logger (típicamente ``__name__`` del módulo llamante).
        level: nivel mínimo de log. Por defecto ``logging.INFO``.

    Returns:
        Logger configurado. Llamadas repetidas con el mismo `name` devuelven
        el mismo logger sin duplicar handlers.
    """
    logger = logging.getLogger(name)

    if getattr(logger, _CONFIGURED_FLAG, False):
        return logger

    logger.setLevel(level)
    logger.propagate = False

    formatter = logging.Formatter(_LOG_FORMAT, datefmt=_DATE_FORMAT)

    console_handler = logging.StreamHandler()
    console_handler.setFormatter(formatter)
    logger.addHandler(console_handler)

    settings.LOGS_DIR.mkdir(parents=True, exist_ok=True)
    log_path = settings.LOGS_DIR / _LOG_FILE_NAME
    # En Windows + uvicorn --reload el rotado falla (WinError 32); archivo simple.
    if sys.platform == "win32":
        file_handler = logging.FileHandler(log_path, encoding="utf-8")
    else:
        file_handler = RotatingFileHandler(
            filename=log_path,
            maxBytes=_MAX_BYTES,
            backupCount=_BACKUP_COUNT,
            encoding="utf-8",
        )
    file_handler.setFormatter(formatter)
    logger.addHandler(file_handler)

    setattr(logger, _CONFIGURED_FLAG, True)
    return logger
