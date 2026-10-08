"""Create all tables in the database from ORM models."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from semantic_evaluation.database.connection import engine
from semantic_evaluation.database.models import Base


def create_all():
    Base.metadata.create_all(engine)
    print("All tables created successfully.")


def drop_all():
    Base.metadata.drop_all(engine)
    print("All tables dropped.")


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--drop-first", action="store_true", help="Drop all tables before creating")
    args = parser.parse_args()

    if args.drop_first:
        drop_all()
    create_all()
