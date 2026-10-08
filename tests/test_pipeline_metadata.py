"""Caracterización: metadata académica del pipeline visual."""

from __future__ import annotations

import pytest

from config import constants
from core.exceptions import FrameSelectionError
from core.schemas import PipelineResultSchema
from video_pipeline.pipeline_service import _build_metadata_payload


class TestMetadataPayload:
    def test_build_metadata_payload_mandatory_fields(self, sample_pipeline_metadata):
        selection = {
            "selected_indices": sample_pipeline_metadata["selected_indices"],
            "selected_timestamps_sec": sample_pipeline_metadata["selected_timestamps_sec"],
            "motion_scores": sample_pipeline_metadata["motion_scores"],
            "fallback_used": sample_pipeline_metadata["fallback_used"],
            "selection_strategy": sample_pipeline_metadata["selection_strategy"],
            "selection_strategy_id": sample_pipeline_metadata["selection_strategy_id"],
            "aufm_timeline_csv": None,
            "aufm_timeline_png": None,
            "aufm_selected_deltas": [0.1, 0.2, 0.3],
            "aufm_selected_prominences": [0.01, 0.02, 0.03],
        }
        video_metadata = {
            "fps": sample_pipeline_metadata["fps"],
            "frame_count": sample_pipeline_metadata["frame_count"],
            "duration_sec": sample_pipeline_metadata["duration_sec"],
            "width": sample_pipeline_metadata["width"],
            "height": sample_pipeline_metadata["height"],
            "clip_path": "C:/fake/raw/clip.mp4",
        }
        meta = _build_metadata_payload(
            clip_id=sample_pipeline_metadata["clip_id"],
            n=3,
            selection=selection,
            video_metadata=video_metadata,
            extracted_paths=["/tmp/f1.png"],
            numbered_paths=["/tmp/n1.png"],
            collage_path=sample_pipeline_metadata["collage_path"],
            metadata_path=sample_pipeline_metadata["metadata_path"],
            processing_time_sec=1.5,
            processing_timings_sec={"optical_flow_compute_sec": 0.42},
        )

        assert meta["clip_id"] == sample_pipeline_metadata["clip_id"]
        assert meta["n_requested"] == 3
        assert meta["fallback_used"] is False
        assert meta["selection_strategy_id"] == constants.FRAME_SELECTION_STRATEGY_AUFM_GLOBAL
        assert len(meta["selected_frame_timeline"]) == 3
        assert meta["selected_frame_timeline"][0]["position"] == 1
        assert meta["selected_frame_timeline"][1]["frame_index"] == 15
        assert meta["selected_deltas"] == [0.1, 0.2, 0.3]

    def test_selected_frame_timeline_aligns_with_arrays(self):
        selection = {
            "selected_indices": [5, 10, 20],
            "selected_timestamps_sec": [0.2, 0.4, 0.8],
            "motion_scores": [1.0, 2.0, 3.0],
            "fallback_used": True,
            "selection_strategy": "dense_optical_flow_farneback_aufm_theta_delta_rank",
            "selection_strategy_id": "aufm_global",
        }
        video_metadata = {
            "fps": 25.0,
            "frame_count": 50,
            "duration_sec": 2.0,
            "width": 100,
            "height": 100,
            "clip_path": "/x.mp4",
        }
        meta = _build_metadata_payload(
            clip_id="clip_test",
            n=3,
            selection=selection,
            video_metadata=video_metadata,
            extracted_paths=[],
            numbered_paths=[],
            collage_path="/c.png",
            metadata_path="/m.json",
            processing_time_sec=0.5,
            processing_timings_sec={},
        )
        assert meta["fallback_used"] is True
        for i, item in enumerate(meta["selected_frame_timeline"]):
            assert item["position"] == i + 1
            assert item["frame_index"] == selection["selected_indices"][i]
            assert item["timestamp_sec"] == selection["selected_timestamps_sec"][i]
            assert item["motion_score"] == selection["motion_scores"][i]


class TestPipelineResultSchema:
    def test_schema_requires_chronological_indices(self):
        with pytest.raises(ValueError, match="cronológico"):
            PipelineResultSchema(
                clip_id="x",
                n_requested=3,
                selected_indices=[10, 5, 15],
                selected_timestamps_sec=[0.4, 0.2, 0.6],
                motion_scores=[1.0, 2.0, 3.0],
                fallback_used=False,
                collage_path="/c.png",
                metadata_path="/m.json",
            )

    def test_schema_accepts_valid_result(self):
        result = PipelineResultSchema(
            clip_id="x",
            n_requested=3,
            selected_indices=[5, 10, 15],
            selected_timestamps_sec=[0.2, 0.4, 0.6],
            motion_scores=[1.0, 2.0, 3.0],
            fallback_used=False,
            collage_path="/c.png",
            metadata_path="/m.json",
        )
        assert result.n_requested == 3
