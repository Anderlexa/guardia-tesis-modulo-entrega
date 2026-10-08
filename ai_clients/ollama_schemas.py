"""JSON Schema compactos para structured outputs de Ollama."""

from __future__ import annotations

from typing import Any


def build_ollama_classify_schema() -> dict[str, Any]:
    """Schema mínimo etapa 1 (clasificación)."""
    return {
        "type": "object",
        "additionalProperties": True,
        "properties": {
            "senales": {
                "type": "object",
                "properties": {
                    "colision": {"type": "boolean"},
                    "llamas": {"type": "boolean"},
                    "arma": {"type": "boolean"},
                    "sustraccion": {"type": "boolean"},
                    "golpes": {"type": "boolean"},
                    "destello": {"type": "boolean"},
                },
            },
            "punt": {"type": "array", "items": {"type": "integer"}},
            "categoria_normalizada": {"type": "string"},
            "confianza": {"type": "number"},
            "trigger_frame_index": {"type": "integer"},
        },
        "required": ["categoria_normalizada", "confianza", "trigger_frame_index"],
    }


def build_ollama_interpret_schema() -> dict[str, Any]:
    """Schema etapa 2 (narrativa; sin re-clasificar)."""
    return {
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "justificacion_breve": {"type": "string"},
            "before": {"type": "string"},
            "during": {"type": "string"},
            "after": {"type": "string"},
            "evidencias_clave": {"type": "array", "items": {"type": "string"}},
            "evidences": {"type": "array", "items": {"type": "string"}},
        },
        "required": ["justificacion_breve", "evidencias_clave"],
    }


def build_ollama_anomaly_schema() -> dict[str, Any]:
    """Schema monolítico unificado (senales + punt + salida compacta v4.6)."""
    classify = build_ollama_classify_schema()
    return {
        "type": "object",
        "additionalProperties": True,
        "properties": {
            **classify.get("properties", {}),
            "categoria_probable": {"type": "string"},
            "justificacion_breve": {"type": "string"},
            "evidencias_clave": {"type": "array", "items": {"type": "string"}},
        },
        "required": [
            "senales",
            "punt",
            "categoria_normalizada",
            "confianza",
            "justificacion_breve",
            "trigger_frame_index",
            "evidencias_clave",
        ],
    }
