"""Regenera runs_index.json para lotes existentes (historial HMI más rápido)."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from evaluation.experiment_registry import experiment_dir, list_lot_ids_for_n
from evaluation.runs_index import save_runs_index


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--experiment-id", action="append", dest="ids")
    parser.add_argument("--n", type=int, default=9, help="Si no hay --experiment-id, todos los lotes de este N")
    args = parser.parse_args()

    targets: list[str] = list(args.ids or [])
    if not targets:
        for prov in ("gemini", "local"):
            targets.extend(list_lot_ids_for_n(args.n, prov))

    for eid in targets:
        rj = experiment_dir(eid) / "results.json"
        if not rj.is_file():
            print("SKIP", eid, "(sin results.json)")
            continue
        data = json.loads(rj.read_text(encoding="utf-8"))
        items = data.get("items") or []
        path = save_runs_index(
            eid,
            items,
            n_frames=data.get("n_frames"),
            model_provider=data.get("model_provider"),
        )
        print("OK", eid, "->", path, "runs:", len(items))


if __name__ == "__main__":
    main()
