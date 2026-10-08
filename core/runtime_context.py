"""Contexto de inferencia por ejecución (sin mutar ``settings`` global)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

from config import settings
from core.prompt_registry import resolve_prompt_version_for_provider

_VALID_PROVIDERS: Final[frozenset[str]] = frozenset({"gemini", "local"})


@dataclass(frozen=True, slots=True)
class InferenceRuntimeContext:
    """Proveedor, backend y modos Ollama efectivos para un único run."""

    provider: str
    local_inference_backend: str | None = None
    ollama_unified_stage: bool = False
    ollama_two_stage: bool = True
    model_id: str | None = None
    prompt_version: str | None = None

    def __post_init__(self) -> None:
        prov = (self.provider or "").strip().lower()
        if prov not in _VALID_PROVIDERS:
            raise ValueError(
                f"Proveedor inválido en InferenceRuntimeContext: {self.provider!r}. "
                f"Use 'gemini' o 'local'."
            )
        object.__setattr__(self, "provider", prov)

    @classmethod
    def from_settings(
        cls,
        *,
        provider_override: str | None = None,
        ollama_unified_stage: bool | None = None,
    ) -> InferenceRuntimeContext:
        """Contexto por defecto leyendo ``settings`` sin modificarlo."""
        return cls.for_provider(
            provider_override or settings.ACTIVE_MODEL_PROVIDER,
            ollama_unified_stage=ollama_unified_stage,
        )

    @classmethod
    def for_provider(
        cls,
        provider: str,
        *,
        ollama_unified_stage: bool | None = None,
        local_inference_backend: str | None = None,
        model_id: str | None = None,
        prompt_version: str | None = None,
    ) -> InferenceRuntimeContext:
        prov = (provider or settings.ACTIVE_MODEL_PROVIDER).strip().lower()
        local_backend: str | None = None
        unified = bool(settings.OLLAMA_UNIFIED_STAGE)
        two_stage = bool(settings.OLLAMA_TWO_STAGE)

        if ollama_unified_stage is not None:
            unified = bool(ollama_unified_stage)
            two_stage = not unified

        if prov == "local":
            local_backend = (
                (local_inference_backend or settings.LOCAL_INFERENCE_BACKEND or "vllm")
                .strip()
                .lower()
            )

        resolved_model = model_id or cls._default_model_id(prov, local_backend)
        resolved_prompt = prompt_version or resolve_prompt_version_for_provider(prov)

        return cls(
            provider=prov,
            local_inference_backend=local_backend,
            ollama_unified_stage=unified,
            ollama_two_stage=two_stage,
            model_id=resolved_model,
            prompt_version=resolved_prompt,
        )

    @staticmethod
    def _default_model_id(provider: str, local_backend: str | None) -> str | None:
        if provider == "gemini":
            return settings.GEMINI_MODEL_NAME
        if provider != "local":
            return None
        if local_backend == "vllm":
            return settings.VLLM_MODEL
        return settings.OLLAMA_MODEL or settings.DEFAULT_OLLAMA_MODEL

    def resolve_model_label(self) -> str:
        """Etiqueta humana alineada a ``backend.services._resolve_model_label_for_provider``."""
        if self.provider == "gemini":
            mid = self.model_id or settings.GEMINI_MODEL_NAME
            return f"gemini ({mid})"
        if self.provider == "local":
            backend = self.local_inference_backend or "vllm"
            if backend == "vllm":
                mid = self.model_id or settings.VLLM_MODEL
                return f"local vLLM ({mid})"
            mid = self.model_id or settings.OLLAMA_MODEL or settings.DEFAULT_OLLAMA_MODEL
            return f"local Ollama ({mid})"
        return self.provider

    def uses_ollama_two_stage(self) -> bool:
        return self.ollama_two_stage and not self.ollama_unified_stage

    def uses_ollama_unified(self) -> bool:
        return self.ollama_unified_stage

    def is_vllm(self) -> bool:
        return (
            self.provider == "local"
            and (self.local_inference_backend or "vllm").strip().lower() == "vllm"
        )
