"""Archiva un experimento de evaluación (copia + informe) antes de cambiar prompts."""

from __future__ import annotations

import json
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from config import settings


def _utc_stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")


def _load_results(experiment_id: str) -> dict[str, Any]:
    path = settings.BATCH_EXPERIMENTS_DIR / experiment_id / "results.json"
    if not path.is_file():
        raise FileNotFoundError(f"No existe results.json para {experiment_id}")
    return json.loads(path.read_text(encoding="utf-8"))


def _analyze_results(data: dict[str, Any]) -> dict[str, Any]:
    items = [i for i in data.get("items", []) if i.get("success")]
    total_planned = 250
    n = len(items)
    correct = sum(1 for i in items if i.get("category_match"))
    by_gt: dict[str, dict[str, int]] = {}
    confusion: dict[str, dict[str, int]] = {}

    for i in items:
        gt = i.get("ground_truth_category") or "?"
        pred = i.get("predicted_category_slug") or i.get("predicted_category_normalized") or "?"
        by_gt.setdefault(gt, {"total": 0, "correct": 0})
        by_gt[gt]["total"] += 1
        if i.get("category_match"):
            by_gt[gt]["correct"] += 1
        confusion.setdefault(gt, {})
        confusion[gt][pred] = confusion[gt].get(pred, 0) + 1

    per_class = {
        gt: {
            "total": v["total"],
            "correct": v["correct"],
            "accuracy_pct": round(100.0 * v["correct"] / v["total"], 2) if v["total"] else 0.0,
        }
        for gt, v in by_gt.items()
    }

    extrapolated_accuracy = None
    if n > 0 and n < total_planned:
        rate = correct / n
        extrapolated_accuracy = round(100.0 * rate, 2)

    return {
        "items_processed": n,
        "items_planned": total_planned,
        "completion_pct": round(100.0 * n / total_planned, 2),
        "accuracy_observed_pct": round(100.0 * correct / n, 2) if n else 0.0,
        "accuracy_extrapolated_full_lot_pct": extrapolated_accuracy,
        "per_class": per_class,
        "confusion_matrix_slug": confusion,
        "status": data.get("status"),
        "prompt_version": data.get("prompt_version"),
        "model_name": data.get("model_name"),
        "batch_id": data.get("batch_id"),
    }


def _render_report(experiment_id: str, analysis: dict[str, Any], archive_dir: Path) -> str:
    lines = [
        f"# Archivo — {experiment_id}",
        "",
        f"- **Archivado en:** `{archive_dir}`",
        f"- **Estado corrida:** {analysis.get('status')}",
        f"- **Prompt:** {analysis.get('prompt_version')}",
        f"- **Modelo:** {analysis.get('model_name')}",
        f"- **Batch:** {analysis.get('batch_id')}",
        "",
        "## Cobertura",
        "",
        f"- Clips procesados: **{analysis['items_processed']} / {analysis['items_planned']}** "
        f"({analysis['completion_pct']}%)",
        f"- Precisión observada: **{analysis['accuracy_observed_pct']}%**",
    ]
    if analysis.get("accuracy_extrapolated_full_lot_pct") is not None:
        lines.append(
            f"- Proyección si el resto mantiene la misma tasa: **~{analysis['accuracy_extrapolated_full_lot_pct']}%** "
            "(extrapolación lineal; no sustituye completar el lote)."
        )
    lines.extend(["", "## Por clase (ground truth)", ""])
    for gt, stats in sorted(analysis.get("per_class", {}).items()):
        lines.append(
            f"- `{gt}`: {stats['correct']}/{stats['total']} = **{stats['accuracy_pct']}%**"
        )
    lines.extend(["", "## Matriz de confusión (slug)", "", "```json"])
    lines.append(json.dumps(analysis.get("confusion_matrix_slug", {}), ensure_ascii=False, indent=2))
    lines.extend(["```", ""])
    return "\n".join(lines)


def archive_experiment(
    experiment_id: str,
    *,
    note: str | None = None,
) -> Path:
    """Copia results.json/csv y genera MANIFEST + REPORT en archives/."""
    src_dir = settings.BATCH_EXPERIMENTS_DIR / experiment_id
    if not src_dir.is_dir():
        raise FileNotFoundError(f"Experimento no encontrado: {experiment_id}")

    data = _load_results(experiment_id)
    analysis = _analyze_results(data)
    stamp = _utc_stamp()
    archive_dir = settings.DATA_DIR / "evaluation" / "archives" / f"{experiment_id}_{stamp}"
    archive_dir.mkdir(parents=True, exist_ok=False)

    for name in ("results.json", "results.csv"):
        src = src_dir / name
        if src.is_file():
            shutil.copy2(src, archive_dir / name)

    items_dir = src_dir / "items"
    if items_dir.is_dir():
        shutil.copytree(items_dir, archive_dir / "items")

    manifest = {
        "experiment_id": experiment_id,
        "archived_at": datetime.now(timezone.utc).isoformat(),
        "archive_path": str(archive_dir),
        "note": note or "Archivo previo a mejora híbrida IA local (v4.4).",
        "analysis": analysis,
    }
    (archive_dir / "MANIFEST.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    report = _render_report(experiment_id, analysis, archive_dir)
    (archive_dir / "REPORT.md").write_text(report, encoding="utf-8")
    return archive_dir


if __name__ == "__main__":
    import sys

    eid = sys.argv[1] if len(sys.argv) > 1 else "n6_local_lot_01"
    path = archive_experiment(eid)
    print(path)
