"""Caracterización: selección AUFM (global vs ventanas iguales)."""

from __future__ import annotations

import numpy as np
import pytest

from config import constants
from core.exceptions import FrameSelectionError
from core.validators import validate_selection_strategy
from video_pipeline.frame_selector import (
    SELECTION_STRATEGY_AUFM_GLOBAL,
    SELECTION_STRATEGY_EQUAL_WINDOWS,
    select_n_with_equal_windows_max_delta,
    select_significant_frames,
)


class TestSelectionStrategyValidation:
    def test_default_strategy_is_aufm_global(self):
        assert validate_selection_strategy(None) == constants.FRAME_SELECTION_STRATEGY_AUFM_GLOBAL

    def test_storage_id_resolves_to_canonical(self):
        storage = constants.FRAME_SELECTION_STRATEGY_STORAGE[
            constants.FRAME_SELECTION_STRATEGY_AUFM_EQUAL_WINDOWS
        ]
        assert validate_selection_strategy(storage) == constants.FRAME_SELECTION_STRATEGY_AUFM_EQUAL_WINDOWS

    def test_unknown_strategy_raises(self):
        with pytest.raises(FrameSelectionError):
            validate_selection_strategy("equidistant_sampling")


class TestEqualWindowsCore:
    def test_equal_windows_returns_n_indices_chronological(self):
        n_trans = 40
        S = np.linspace(0.1, 0.5, n_trans)
        S[10] = 2.0
        S[25] = 1.8
        S[35] = 1.5
        t_s = (np.arange(n_trans) + 1.0) / 25.0

        core = select_n_with_equal_windows_max_delta(S, t_s, n=3, W=5, alpha=0.3, kappa=0.01)
        chosen = core["selected_transition_indices"]
        assert len(chosen) == 3
        assert chosen == sorted(chosen)
        assert core["window_bounds_sec"] is not None
        assert len(core["window_bounds_sec"]) == 3

    def test_equal_windows_exposes_fallback_used_flag(self):
        S = np.ones(8) * 0.2
        t_s = (np.arange(8) + 1.0) / 10.0
        core = select_n_with_equal_windows_max_delta(S, t_s, n=6, W=5, alpha=0.3, kappa=0.01)
        assert "fallback_used" in core
        assert isinstance(core["fallback_used"], bool)


class TestSelectSignificantFramesIntegration:
    def test_global_strategy_metadata_frozen(self, synthetic_motion_frames):
        result = select_significant_frames(
            synthetic_motion_frames,
            n=3,
            fps=25.0,
            persist_timeline=False,
            strategy=constants.FRAME_SELECTION_STRATEGY_AUFM_GLOBAL,
        )
        assert len(result["selected_indices"]) == 3
        assert result["selected_indices"] == sorted(result["selected_indices"])
        assert result["selection_strategy_id"] == constants.FRAME_SELECTION_STRATEGY_AUFM_GLOBAL
        assert result["selection_strategy"] == SELECTION_STRATEGY_AUFM_GLOBAL
        assert "fallback_used" in result
        assert result["aufm_timeline_csv"] is None
        assert result["aufm_timeline_png"] is None

    def test_equal_windows_strategy_id_differs(self, synthetic_motion_frames):
        result = select_significant_frames(
            synthetic_motion_frames,
            n=3,
            fps=25.0,
            persist_timeline=False,
            strategy=constants.FRAME_SELECTION_STRATEGY_AUFM_EQUAL_WINDOWS,
        )
        assert result["selection_strategy_id"] == constants.FRAME_SELECTION_STRATEGY_AUFM_EQUAL_WINDOWS
        assert result["selection_strategy"] == SELECTION_STRATEGY_EQUAL_WINDOWS

    def test_selected_indices_are_one_based_frame_numbers(self, synthetic_motion_frames):
        result = select_significant_frames(
            synthetic_motion_frames,
            n=3,
            fps=25.0,
            persist_timeline=False,
        )
        for idx in result["selected_indices"]:
            assert idx >= 1
        assert len(result["selected_timestamps_sec"]) == 3
        assert len(result["motion_scores"]) == 3

    def test_insufficient_frames_raises(self):
        frames = [np.zeros((32, 32, 3), dtype=np.uint8) for _ in range(2)]
        with pytest.raises(FrameSelectionError):
            select_significant_frames(frames, n=3, fps=25.0, persist_timeline=False)
