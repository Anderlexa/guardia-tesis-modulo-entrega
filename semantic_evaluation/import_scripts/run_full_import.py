"""Run all import steps in sequence."""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))


def main():
    start = time.time()
    print("=" * 70)
    print("GUARDIA_TIC — Full Import to PostgreSQL")
    print("=" * 70)

    # Step 1: Videos
    print("\n[1/5] Importing 300 canonical videos...")
    from semantic_evaluation.import_scripts.import_videos import import_videos
    import_videos()

    # Step 2: Batches + Variants
    print("\n[2/5] Importing batches and variants...")
    from semantic_evaluation.import_scripts.import_batches import import_batches
    import_batches()

    # Step 3: AI Results + Narratives + Evidences
    print("\n[3/5] Importing AI results, narratives, evidences...")
    from semantic_evaluation.import_scripts.import_ai_results import import_ai_results
    import_ai_results()

    # Step 4: Evaluator Groups + Evaluators
    print("\n[4/5] Setting up evaluator groups and evaluators...")
    from semantic_evaluation.import_scripts.setup_evaluators import setup_evaluators
    setup_evaluators()

    # Step 5: Generate Assignments
    print("\n[5/5] Generating video assignments...")
    from semantic_evaluation.import_scripts.generate_assignments import generate_assignments
    generate_assignments()

    elapsed = time.time() - start
    print("\n" + "=" * 70)
    print(f"IMPORT COMPLETE in {elapsed:.1f}s")
    print("=" * 70)


if __name__ == "__main__":
    main()
