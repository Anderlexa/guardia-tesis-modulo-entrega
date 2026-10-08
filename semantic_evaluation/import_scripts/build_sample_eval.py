"""Pipeline completo: migración v3 + evaluadores + muestra comparativa + asignaciones + reportes."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from semantic_evaluation.database.connection import get_session
from semantic_evaluation.database.migrate_eval_v3_blind import migrate_eval_v3_blind
from semantic_evaluation.import_scripts.generate_assignments_v2 import generate_assignments_v2
from semantic_evaluation.import_scripts.setup_evaluators_v2 import setup_evaluators_v2
from semantic_evaluation.sampling.report_blind_protocol import write_blind_protocol_report
from semantic_evaluation.sampling.report_markdown import write_sample_report
from semantic_evaluation.sampling.select_sample import run_sample_selection


def build_sample_eval(*, force: bool = False, seed: int | None = None) -> None:
    print("== 1/6 Migración esquema v3 (comparación ciega) ==")
    migrate_eval_v3_blind()

    print("== 2/6 Evaluadores y grupos (6×15) ==")
    setup_evaluators_v2(force=force)

    print("== 3/6 Selección muestral + items comparativos ciegos ==")
    session = get_session()
    try:
        result = run_sample_selection(session, force=force, seed=seed)
        print(
            f"    sample_id={result['sample_id']} reused={result.get('reused')} "
            f"items={result.get('items_count')}"
        )

        print("== 4/6 Asignaciones por evaluador ==")
        session.close()
        generate_assignments_v2(force=force)

        print("== 5/6 Reporte muestreo Markdown ==")
        session = get_session()
        sample_path = write_sample_report(session, result["sample_id"])
        print(f"    Muestreo: {sample_path}")

        print("== 6/6 Protocolo evaluación ciega Markdown ==")
        blind_path = write_blind_protocol_report(session, result["sample_id"])
        print(f"    Cegamiento: {blind_path}")
    finally:
        session.close()

    print("\nPipeline v3 (comparación ciega dual) completado.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Construye muestra + items comparativos + asignaciones v3")
    parser.add_argument("--force", action="store_true", help="Regenera muestra y asignaciones")
    parser.add_argument("--seed", type=int, default=None, help="Semilla de muestreo")
    args = parser.parse_args()
    build_sample_eval(force=args.force, seed=args.seed)
