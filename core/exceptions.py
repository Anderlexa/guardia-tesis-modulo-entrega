"""Jerarquía de excepciones del dominio guardia_tic.

Toda excepción específica del proyecto debe heredar de ``GuardiaTICError``
para que el backend y la HMI puedan distinguir errores de dominio de
errores genéricos de Python.
"""

from __future__ import annotations


class GuardiaTICError(Exception):
    """Excepción base de cualquier error de dominio del sistema."""


class ClipReadError(GuardiaTICError):
    """El clip no pudo abrirse, no existe o no es un video válido."""


class FrameSelectionError(GuardiaTICError):
    """Falló la selección de frames significativos (incluye N inválido)."""


class CollageBuildError(GuardiaTICError):
    """Falló la construcción o validación del collage numerado."""


class GeminiRequestError(GuardiaTICError):
    """Falló la comunicación con el modelo Gemini (o el cliente activo)."""


class LocalVLMRequestError(GuardiaTICError):
    """Falló la inferencia con el VLM local (Ollama u otro futuro proveedor)."""


class InvalidJSONOutputError(GuardiaTICError):
    """La salida del modelo no cumple el contrato JSON oficial."""


class ConfigurationError(GuardiaTICError):
    """Configuración del sistema inválida o ambigua.

    Se usa, por ejemplo, cuando ``ACTIVE_MODEL_PROVIDER`` no es uno de
    los valores soportados por el adaptador de proveedor.
    """
