"""Lotes locales N=3, N=6, N=9 reutilizando collages del mejor lote Gemini.

Uso:
    python -m evaluation.overnight_local_batches
    python -m evaluation.overnight_local_batches --limit 3
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from config import settings
from core import get_logger
from core.utils import ensure_dir, save_json
from evaluation.batch_infer_from_manifest import run_inference_lot_from_manifest
from evaluation.batch_local_policy import local_batch_preflight
from evaluation.local_vlm_model_choice import select_and_configure_local_model
from evaluation.manifest_from_experiment import build_manifest_for_best_gemini_n


_logger = get_logger(__name__)

_N_VALUES: tuple[int, ...] = (3, 6, 9)
_LOG_DIR = settings.BASE_DIR / "data" / "evaluation" / "logs"


def _utc_stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")


def _first_collage_from_manifest(manifest_path: str) -> str | None:
    data = json.loads(Path(manifest_path).read_text(encoding="utf-8"))
    for item in data.get("items") or []:
        cp = item.get("collage_path")
        if cp and Path(cp).is_file():
            return str(cp)
    return None


def run_overnight_local_batches(
    *,
    n_values: tuple[int, ...] = _N_VALUES,
    limit: int | None = None,
    pull_if_missing: bool = True,
    force_model: str | None = None,
    gpu_vram_gb: float = 95.0,
) -> dict[str, Any]:
    """Ejecuta secuencialmente inferencia local para cada N."""
    ensure_dir(_LOG_DIR)
    run_log_path = _LOG_DIR / f"overnight_local_{_utc_stamp()}.json"
    outcomes: list[dict[str, Any]] = []

    pre = local_batch_preflight()
    if not pre.get("ok"):
        payload = {"success": False, "phase": "preflight", "preflight": pre}
        save_json(run_log_path, payload)
        return payload

    # Manifest N=3 primero para obtener collage de smoke (si hace falta).
    smoke_collage: str | None = None
    try:
        m3 = build_manifest_for_best_gemini_n(3)
        smoke_collage = _first_collage_from_manifest(m3["manifest_path"])
    except Exception as exc:  # noqa: BLE001
        _logger.warning("No se pudo preparar manifest N=3 para smoke: %s", exc)

    sel = select_and_configure_local_model(
        gpu_vram_gb=gpu_vram_gb,
        pull_if_missing=pull_if_missing,
        smoke_collage_path=smoke_collage,
        force_model=force_model,
    )
    if not sel.get("success"):
        save_json(run_log_path, sel)
        return sel

    _logger.info(
        "Modelo local seleccionado: %s (unified=%s)",
        sel["selected_model"],
        sel.get("ollama_unified_stage"),
    )

    for n in n_values:
        _logger.info("=== Lote local N=%d ===", n)
        try:
            manifest_info = build_manifest_for_best_gemini_n(n)
        except Exception as exc:  # noqa: BLE001
            outcomes.append({"n_frames": n, "success": False, "error": str(exc)})
            continue

        manifest_path = manifest_info["manifest_path"]
        total = int(manifest_info.get("total") or 0)
        if total < 10:
            outcomes.append({
                "n_frames": n,
                "success": False,
                "error": f"manifest con pocos items ({total})",
                "manifest_path": manifest_path,
            })
            continue

        inter = float(settings.BATCH_LOCAL_INTER_CLIP_DELAY_SEC)
        try:
            lot_result = run_inference_lot_from_manifest(
                manifest_path=manifest_path,
                provider="local",
                limit=limit,
                inter_clip_delay_sec=inter if inter > 0 else None,
            )
        except Exception as exc:  # noqa: BLE001
            _logger.exception("Fallo lote N=%d", n)
            outcomes.append({
                "n_frames": n,
                "success": False,
                "manifest_path": manifest_path,
                "source_experiment_id": manifest_info.get("source_experiment_id"),
                "error": str(exc),
            })
            continue

        outcomes.append({
            "n_frames": n,
            "manifest_path": manifest_path,
            "source_experiment_id": manifest_info.get("source_experiment_id"),
            **lot_result,
        })

    finished = all(o.get("success") for o in outcomes) if outcomes else False
    payload = {
        "success": finished,
        "selected_model": sel.get("selected_model"),
        "model_selection": sel,
        "outcomes": outcomes,
        "finished_at": datetime.now(timezone.utc).isoformat(),
    }
    save_json(run_log_path, payload)
    payload["run_log_path"] = str(run_log_path)
    return payload


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Lotes locales nocturnos N=3,6,9")
    parser.add_argument("--limit", type=int, default=0, help="Smoke: primeros N clips por lote")
    parser.add_argument("--no-pull", action="store_true", help="No intentar ollama pull de 32b")
    parser.add_argument("--force-model", type=str, default="", help="Tag Ollama forzado")
    parser.add_argument("--gpu-vram-gb", type=float, default=95.0)
    parser.add_argument("--analyze-only", action="store_true", help="Solo informe VRAM/modelos")
    args = parser.parse_args(argv)

    if args.analyze_only:
        from ai_clients.ollama_client import list_ollama_models
        from evaluation.local_vlm_model_choice import analyze_vram_candidates

        report = analyze_vram_candidates(
            gpu_vram_gb=args.gpu_vram_gb,
            installed_models=list_ollama_models(),
        )
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0

    limit = int(args.limit) if args.limit > 0 else None
    result = run_overnight_local_batches(
        limit=limit,
        pull_if_missing=not args.no_pull,
        force_model=args.force_model.strip() or None,
        gpu_vram_gb=args.gpu_vram_gb,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result.get("success") else 1


if __name__ == "__main__":
    sys.exit(main())
