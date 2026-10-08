"""Recalcula métricas canonizadas en un results.json existente (sin re-invocar Gemini).

Uso:
  .venv\\Scripts\\python.exe evaluation/scripts/enrich_results_metrics.py n6_lot_01

Escribe ``results_metrics_enriched.json`` junto al original; no sobrescribe históricos.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from evaluation.batch_metrics import enrich_batch_summary, match_flags_for_item
from evaluation.experiment_registry import experiment_dir, results_json_path


def main() -> None:
    if len(sys.argv) < 2:
        print("Uso: python evaluation/scripts/enrich_results_metrics.py <experiment_id>")
        sys.exit(1)
    exp_id = sys.argv[1].strip()
    src = results_json_path(exp_id)
    if not src.is_file():
        print(f"No existe: {src}")
        sys.exit(2)
    data = json.loads(src.read_text(encoding="utf-8"))
    items = data.get("items")
    if not isinstance(items, list):
        print("JSON sin lista 'items'")
        sys.exit(3)
    for item in items:
        if not item.get("success"):
            continue
        ground = item.get("ground_truth_category") or ""
        model_output = {
            "category_slug": item.get("predicted_category_slug"),
            "categoria_normalizada": item.get("categoria_normalizada"),
            "categoria_probable": item.get("predicted_category_raw"),
            "category": item.get("predicted_category"),
        }
        flags = match_flags_for_item(ground, model_output)
        item.update(flags)
    base = data.get("summary") if isinstance(data.get("summary"), dict) else {}
    data["summary"] = enrich_batch_summary(items, dict(base))
    data["metrics_recomputed_at"] = __import__("datetime").datetime.now(
        __import__("datetime").timezone.utc
    ).isoformat()
    out = experiment_dir(exp_id) / "results_metrics_enriched.json"
    out.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Escrito: {out}")
    s = data["summary"]
    print(
        f"accuracy_pct={s.get('accuracy_pct')} "
        f"accuracy_canonical_pct={s.get('accuracy_canonical_pct')}"
    )


if __name__ == "__main__":
    main()
