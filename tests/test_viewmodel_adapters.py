"""Caracterización: adaptación backend → contrato consumido por viewModel.js (HMI)."""

from __future__ import annotations

import re
from typing import Any

import pytest

from backend.services import _SUMMARY_KEYS, _build_pipeline_summary


# Copia congelada de frontend/static/js/operator/adapters/viewModel.js (linkEvidences).
_FRAME_REF_RE = re.compile(r"(?:^f\s*(\d+)\s*:|frame\s*#?\s*(\d+))", re.IGNORECASE)


def _mirror_link_evidences(
    evidences: list[str] | None,
    frames: list[dict[str, Any]],
    trigger_frame_index: int | None,
) -> list[dict[str, Any]]:
    linked = []
    for idx, text in enumerate(evidences or []):
        match = _FRAME_REF_RE.search(str(text))
        frame_pos = int(match.group(1) or match.group(2)) if match else None
        if frame_pos is None and frames:
            frame_pos = min(idx + 1, len(frames))
        frame = next((f for f in frames if f["position"] == frame_pos), None)
        importance = (
            "high"
            if frame_pos == trigger_frame_index
            else "medium"
            if idx == 0
            else "normal"
        )
        linked.append(
            {
                "id": f"E{idx + 1}",
                "index": idx + 1,
                "text": str(text),
                "framePos": frame_pos,
                "timestampSec": frame["timestampSec"] if frame else None,
                "importance": importance,
            }
        )
    return linked


def _mirror_build_frames(pipeline_summary: dict[str, Any]) -> list[dict[str, Any]]:
    timeline = pipeline_summary.get("selected_frame_timeline") or []
    if timeline:
        return [
            {
                "position": int(item.get("position") or i + 1),
                "frameIndex": item.get("frame_index"),
                "timestampSec": float(item["timestamp_sec"]),
                "motionScore": item.get("motion_score"),
            }
            for i, item in enumerate(timeline)
        ]
    timestamps = pipeline_summary.get("selected_timestamps_sec") or []
    indices = pipeline_summary.get("selected_indices") or []
    scores = pipeline_summary.get("motion_scores") or []
    return [
        {
            "position": i + 1,
            "frameIndex": indices[i] if i < len(indices) else None,
            "timestampSec": float(ts),
            "motionScore": scores[i] if i < len(scores) else None,
        }
        for i, ts in enumerate(timestamps)
    ]


class TestPipelineSummaryAdapter:
    def test_summary_keys_frozen_contract(self):
        expected = (
            "clip_id",
            "n_requested",
            "selected_indices",
            "selected_timestamps_sec",
            "motion_scores",
            "fallback_used",
            "fallback_reason",
            "selection_strategy",
            "fps",
            "frame_count",
            "duration_sec",
            "width",
            "height",
            "selected_frame_timeline",
            "processing_timings_sec",
            "motion_timeline_url",
        )
        assert _SUMMARY_KEYS == expected

    def test_build_pipeline_summary_excludes_absolute_paths(self, sample_pipeline_metadata):
        summary = _build_pipeline_summary(sample_pipeline_metadata)
        assert summary is not None
        assert "collage_path" not in summary
        assert "metadata_path" not in summary
        assert "extracted_frame_paths" not in summary
        assert summary["clip_id"] == sample_pipeline_metadata["clip_id"]
        assert summary["fallback_used"] is False
        assert summary["motion_timeline_url"] is None

    def test_build_pipeline_summary_null_metadata(self):
        assert _build_pipeline_summary(None) is None

    def test_selection_strategy_id_not_in_summary_but_in_full_metadata(
        self, sample_pipeline_metadata
    ):
        """Gap congelado: HMI summary no expone selection_strategy_id."""
        summary = _build_pipeline_summary(sample_pipeline_metadata)
        assert "selection_strategy_id" not in summary
        assert sample_pipeline_metadata["selection_strategy_id"] == "aufm_global"


class TestEvidenceLinkingMirror:
    def test_frame_keyword_links_to_position(self, sample_pipeline_metadata):
        frames = _mirror_build_frames(sample_pipeline_metadata)
        linked = _mirror_link_evidences(
            ["Frame 2: forcejeo", "Frame 3: huida"],
            frames,
            trigger_frame_index=2,
        )
        assert linked[0]["framePos"] == 2
        assert linked[0]["importance"] == "high"
        assert linked[0]["timestampSec"] == pytest.approx(0.6)
        assert linked[1]["framePos"] == 3

    def test_fn_colon_format_links_to_collage_position(self, sample_pipeline_metadata):
        frames = _mirror_build_frames(sample_pipeline_metadata)
        linked = _mirror_link_evidences(
            ["f2:llamas", "f3:humo"],
            frames,
            trigger_frame_index=2,
        )
        assert linked[0]["framePos"] == 2
        assert linked[0]["importance"] == "high"
        assert linked[1]["framePos"] == 3

    def test_empty_evidences_yields_empty_list(self, sample_pipeline_metadata):
        frames = _mirror_build_frames(sample_pipeline_metadata)
        assert _mirror_link_evidences([], frames, None) == []
