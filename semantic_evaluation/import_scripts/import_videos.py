"""Import the 300 canonical videos into PostgreSQL."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from semantic_evaluation.config import RAW_CLIPS_DIR, FOLDER_TO_GT_V2
from semantic_evaluation.database.connection import get_session
from semantic_evaluation.database.models import Video


def import_videos() -> dict:
    session = get_session()
    stats = {"inserted": 0, "skipped": 0, "errors": []}

    try:
        for folder_name, gt_v2 in FOLDER_TO_GT_V2.items():
            folder_path = RAW_CLIPS_DIR / folder_name
            if not folder_path.exists():
                stats["errors"].append(f"Folder not found: {folder_path}")
                continue

            for video_file in sorted(folder_path.glob("*.mp4")):
                existing = session.query(Video).filter_by(filename=video_file.name).first()
                if existing:
                    stats["skipped"] += 1
                    continue

                gt_legacy = folder_name.replace("clips ", "").replace(" ", "_").lower()

                relative_path = f"clips 5 segundos/{folder_name}/{video_file.name}"
                video_url = f"/artifacts/clips/clips%205%20segundos/{folder_name.replace(' ', '%20')}/{video_file.name}"

                video = Video(
                    filename=video_file.name,
                    filepath_relative=relative_path,
                    folder_name_legacy=folder_name,
                    ground_truth_legacy=gt_legacy,
                    ground_truth_v2=gt_v2,
                    video_url=video_url,
                )
                session.add(video)
                stats["inserted"] += 1

        session.commit()
        print(f"Videos imported: {stats['inserted']} inserted, {stats['skipped']} skipped")
        if stats["errors"]:
            print(f"Errors: {stats['errors']}")
    except Exception as e:
        session.rollback()
        raise
    finally:
        session.close()

    return stats


if __name__ == "__main__":
    import_videos()
