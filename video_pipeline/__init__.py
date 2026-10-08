"""Paquete de procesamiento visual del sistema guardia_tic.

Reexporta los símbolos públicos del pipeline oficial completo:

    video -> frames -> optical flow -> frame selection
          -> extracted frames -> numbered frames -> collage
          -> metadata.json (orquestado por `pipeline_service`)
"""

from .clip_loader import get_video_metadata, read_all_frames
from .collage_builder import build_collage, compute_grid_layout
from .frame_extractor import extract_selected_frames
from .frame_selector import SELECTION_STRATEGY, select_significant_frames
from .optical_flow import (
    compute_dense_optical_flow,
    compute_motion_score,
    compute_motion_scores,
)
from .overlay_numbering import overlay_frame_numbers
from .pipeline_service import run_visual_representation_pipeline

__all__ = [
    "SELECTION_STRATEGY",
    "build_collage",
    "compute_dense_optical_flow",
    "compute_grid_layout",
    "compute_motion_score",
    "compute_motion_scores",
    "extract_selected_frames",
    "get_video_metadata",
    "overlay_frame_numbers",
    "read_all_frames",
    "run_visual_representation_pipeline",
    "select_significant_frames",
]
