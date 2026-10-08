"""Selección de modelo VLM local (VRAM + disponibilidad + smoke test)."""

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from typing import Any

import httpx

from config import settings
from core import get_logger
from core.prompts import is_large_ollama_vlm


_logger = get_logger(__name__)

# Estimaciones inferencia 4-bit (GB). Pod RTX PRO 6000 ~95 GB.
_VRAM_ESTIMATES_GB: dict[str, float] = {
    "qwen2.5vl:32b": 22.0,
    "qwen2.5vl:7b": 8.0,
    "openbmb/minicpm-v4.5": 7.0,
    "openbmb/minicpm-v4.5:latest": 7.0,
}

# Orden de preferencia si caben en VRAM y pasan smoke.
_PREFERENCE_ORDER: tuple[str, ...] = (
    "qwen2.5vl:32b",
    "openbmb/minicpm-v4.5:latest",
    "openbmb/minicpm-v4.5",
    "qwen2.5vl:7b",
)

DEFAULT_GPU_VRAM_GB: float = 95.0
_HEADROOM_GB: float = 8.0


@dataclass(frozen=True)
class ModelCandidateReport:
    tag: str
    vram_estimate_gb: float
    fits_vram: bool
    installed: bool
    smoke_ok: bool | None
    smoke_detail: str | None
    notes: str


def analyze_vram_candidates(
    *,
    gpu_vram_gb: float = DEFAULT_GPU_VRAM_GB,
    installed_models: list[str] | None = None,
) -> dict[str, Any]:
    """Informe comparativo qwen2.5vl:32b vs MiniCPM-V (y 7B fallback)."""
    installed = installed_models or []
    installed_lower = [m.lower() for m in installed]
    candidates: list[ModelCandidateReport] = []

    for tag in _PREFERENCE_ORDER:
        est = _VRAM_ESTIMATES_GB.get(tag, 12.0)
        fits = (est + _HEADROOM_GB) <= gpu_vram_gb
        is_inst = _match_installed_tag(tag, installed) is not None
        note = ""
        if tag.startswith("qwen2.5vl:32b"):
            note = (
                "Mejor capacidad semántica/visión fina en pod 95GB; "
                "historial: en otro pod falló eval_count=1 — validar smoke."
            )
        elif "minicpm" in tag.lower():
            note = "Menor VRAM (~7GB); menos precisión esperada que 32B pero estable en Ollama."
        candidates.append(
            ModelCandidateReport(
                tag=tag,
                vram_estimate_gb=est,
                fits_vram=fits,
                installed=is_inst,
                smoke_ok=None,
                smoke_detail=None,
                notes=note,
            )
        )

    recommendation = (
        "qwen2.5vl:32b"
        if gpu_vram_gb >= 40
        else "openbmb/minicpm-v4.5:latest"
    )
    return {
        "gpu_vram_gb": gpu_vram_gb,
        "headroom_gb": _HEADROOM_GB,
        "recommendation_if_available": recommendation,
        "comparison": {
            "qwen2.5vl:32b": {
                "vram_gb_est": _VRAM_ESTIMATES_GB["qwen2.5vl:32b"],
                "fits": _VRAM_ESTIMATES_GB["qwen2.5vl:32b"] + _HEADROOM_GB <= gpu_vram_gb,
                "pros": "Mayor precisión e interpretación semántica; cabe en RTX PRO 6000.",
                "cons": "Latencia mayor; requiere smoke (respuesta JSON no vacía).",
            },
            "minicpm-v4.5": {
                "vram_gb_est": _VRAM_ESTIMATES_GB["openbmb/minicpm-v4.5"],
                "fits": True,
                "pros": "Estable, rápido, ya desplegado en algunos pods.",
                "cons": "Menor que Qwen2.5-VL-32B para collage UCF multiclase.",
            },
        },
        "candidates": [c.__dict__ for c in candidates],
        "installed_models": installed,
    }


def _match_installed_tag(requested: str, installed: list[str]) -> str | None:
    """Empareja tag exacto; evita confundir qwen2.5vl:7b con :32b."""
    req = requested.lower().strip()
    req_base, _, req_variant = req.partition(":")
    for tag in installed:
        t = tag.lower().strip()
        if t == req:
            return tag
        t_base, _, t_variant = t.partition(":")
        if t_base != req_base:
            continue
        if not req_variant:
            return tag
        if req_variant == t_variant or t_variant.startswith(req_variant):
            return tag
        if req_variant in t_variant.split("-"):
            return tag
    return None


def _pull_model(tag: str, *, timeout_sec: float = 7200.0) -> dict[str, Any]:
    url = settings.OLLAMA_BASE_URL.rstrip("/")
    _logger.info("Pull Ollama: %s (puede tardar varios minutos)", tag)
    try:
        with httpx.Client(base_url=url, timeout=httpx.Timeout(timeout_sec)) as client:
            res = client.post("/api/pull", json={"name": tag, "stream": False})
        if res.status_code != 200:
            return {"ok": False, "error": f"HTTP {res.status_code}: {res.text[:200]}"}
        return {"ok": True, "response": res.json()}
    except httpx.RequestError as exc:
        return {"ok": False, "error": str(exc)}


def smoke_test_vlm(
    collage_path: str,
    *,
    model_tag: str,
    n_frames: int = 3,
) -> dict[str, Any]:
    """Una inferencia real con collage; detecta respuestas vacías (fallo histórico 32B)."""
    from pathlib import Path

    from ai_clients.anomaly_analysis_service import analyze_visual_representation, map_domain_error
    from core import PipelineResultSchema

    path = Path(collage_path)
    if not path.is_file():
        return {"ok": False, "detail": f"collage no existe: {path}"}

    prev_model = settings.OLLAMA_MODEL
    prev_unified = settings.OLLAMA_UNIFIED_STAGE
    prev_two = settings.OLLAMA_TWO_STAGE
    prev_provider = settings.ACTIVE_MODEL_PROVIDER
    try:
        settings.OLLAMA_MODEL = model_tag
        settings.ACTIVE_MODEL_PROVIDER = "local"
        if is_large_ollama_vlm(model_tag):
            settings.OLLAMA_UNIFIED_STAGE = True
            settings.OLLAMA_TWO_STAGE = False
        pr = PipelineResultSchema(
            clip_id=f"smoke_{path.stem}",
            n_requested=n_frames,
            selected_indices=list(range(1, n_frames + 1)),
            selected_timestamps_sec=[0.0] * n_frames,
            motion_scores=[0.0] * max(0, n_frames - 1),
            fallback_used=False,
            collage_path=str(path.resolve()),
            metadata_path=str(path.resolve()),
        )
        t0 = time.perf_counter()
        out, _timings = analyze_visual_representation(pr, persist=False, return_timings=True)
        elapsed = time.perf_counter() - t0
        cat = (out or {}).get("categoria_normalizada") or (out or {}).get("category")
        empty = not cat or str(cat).strip().lower() in ("", "indeterminada") and not (out or {}).get(
            "justificacion_breve"
        )
        return {
            "ok": bool(cat) and not empty,
            "model": model_tag,
            "elapsed_sec": round(elapsed, 2),
            "categoria_normalizada": cat,
            "detail": None if cat else "sin categoria en salida",
        }
    except Exception as exc:  # noqa: BLE001
        err = map_domain_error(exc)
        return {"ok": False, "model": model_tag, "detail": err}
    finally:
        settings.OLLAMA_MODEL = prev_model
        settings.OLLAMA_UNIFIED_STAGE = prev_unified
        settings.OLLAMA_TWO_STAGE = prev_two
        settings.ACTIVE_MODEL_PROVIDER = prev_provider


def select_and_configure_local_model(
    *,
    gpu_vram_gb: float = DEFAULT_GPU_VRAM_GB,
    pull_if_missing: bool = True,
    smoke_collage_path: str | None = None,
    force_model: str | None = None,
) -> dict[str, Any]:
    """Elige modelo, opcionalmente hace pull y smoke; ajusta settings para el lote."""
    from ai_clients.ollama_client import list_ollama_models
    from evaluation.batch_local_policy import local_batch_preflight

    pre = local_batch_preflight()
    if not pre.get("ok"):
        return {"success": False, "phase": "preflight", "preflight": pre}

    installed = list_ollama_models()
    report = analyze_vram_candidates(gpu_vram_gb=gpu_vram_gb, installed_models=installed)

    if force_model:
        chosen = _match_installed_tag(force_model, installed) or force_model
    else:
        chosen = None
        for pref in _PREFERENCE_ORDER:
            est = _VRAM_ESTIMATES_GB.get(pref, 12.0)
            if est + _HEADROOM_GB > gpu_vram_gb:
                continue
            tag = _match_installed_tag(pref, installed)
            if tag:
                chosen = tag
                break
            if pull_if_missing and pref == "qwen2.5vl:32b":
                pull_res = _pull_model(pref)
                if pull_res.get("ok"):
                    installed = list_ollama_models()
                    tag = _match_installed_tag(pref, installed)
                    if tag:
                        chosen = tag
                        break
        if not chosen:
            for pref in _PREFERENCE_ORDER:
                tag = _match_installed_tag(pref, installed)
                if tag:
                    chosen = tag
                    break

    if not chosen:
        return {
            "success": False,
            "phase": "select",
            "report": report,
            "error": "No hay modelo VLM instalado en Ollama.",
        }

    settings.OLLAMA_MODEL = chosen
    if is_large_ollama_vlm(chosen):
        settings.OLLAMA_UNIFIED_STAGE = True
        settings.OLLAMA_TWO_STAGE = False
        if settings.OLLAMA_NUM_CTX < 12288:
            settings.OLLAMA_NUM_CTX = 12288
        if settings.OLLAMA_NUM_PREDICT < 3072:
            settings.OLLAMA_NUM_PREDICT = 3072
    else:
        settings.OLLAMA_UNIFIED_STAGE = True
        settings.OLLAMA_TWO_STAGE = False

    smoke: dict[str, Any] | None = None
    if smoke_collage_path:
        smoke = smoke_test_vlm(smoke_collage_path, model_tag=chosen, n_frames=3)
        if not smoke.get("ok") and is_large_ollama_vlm(chosen):
            _logger.warning("Smoke falló para %s; fallback a MiniCPM/7B", chosen)
            fallback = (
                _match_installed_tag("openbmb/minicpm-v4.5:latest", installed)
                or _match_installed_tag("openbmb/minicpm-v4.5", installed)
                or _match_installed_tag("qwen2.5vl:7b", installed)
            )
            if fallback and fallback != chosen:
                chosen = fallback
                settings.OLLAMA_MODEL = chosen
                settings.OLLAMA_UNIFIED_STAGE = True
                settings.OLLAMA_TWO_STAGE = False
                smoke = smoke_test_vlm(smoke_collage_path, model_tag=chosen, n_frames=3)

    settings.ACTIVE_MODEL_PROVIDER = "local"
    return {
        "success": True,
        "selected_model": chosen,
        "report": report,
        "smoke": smoke,
        "ollama_unified_stage": settings.OLLAMA_UNIFIED_STAGE,
        "ollama_num_ctx": settings.OLLAMA_NUM_CTX,
        "ollama_num_predict": settings.OLLAMA_NUM_PREDICT,
    }
