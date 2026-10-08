"""Pydantic schemas for the semantic evaluation API (v3 — comparación ciega dual)."""
from pydantic import BaseModel, Field

from semantic_evaluation.config import RUBRIC_INSTRUCTION, RUBRIC_VERSION


class LoginRequest(BaseModel):
    group_number: int = Field(ge=1, le=6)
    evaluator_position: int = Field(ge=1, le=15)


class LoginResponse(BaseModel):
    evaluator_id: int
    evaluator_code: str
    group_number: int
    group_name: str
    group_code: str
    assigned_category: str
    assigned_subcategory: str | None = None
    position_in_group: int
    total_assigned: int
    completed: int
    pending: int
    rubric_version: str = RUBRIC_VERSION
    rubric_question: str = RUBRIC_INSTRUCTION


class DescriptionPhases(BaseModel):
    before: str
    during: str
    after: str


class BlindComparisonEvaluation(BaseModel):
    """Payload ciego para el evaluador: sin metadatos de origen IA."""
    assignment_id: int
    assignment_order: int
    video_filename: str
    video_label: str
    description_1: DescriptionPhases
    description_2: DescriptionPhases
    video_url: str | None
    description_1_score: int | None = None
    description_2_score: int | None = None
    is_rated: bool
    is_locked: bool
    rubric_version: str = RUBRIC_VERSION
    rubric_instruction: str = RUBRIC_INSTRUCTION


class SubmitRatingRequest(BaseModel):
    assignment_id: int
    description_1_score: int = Field(ge=1, le=10, description="Calificación integral Descripción 1")
    description_2_score: int = Field(ge=1, le=10, description="Calificación integral Descripción 2")


class SubmitRatingResponse(BaseModel):
    success: bool
    message: str
    next_assignment_order: int | None = None
    completed: int | None = None
    total_assigned: int | None = None


class ProgressResponse(BaseModel):
    evaluator_code: str
    group_code: str
    total_assigned: int
    completed: int
    pending: int
    current_order: int | None
    is_complete: bool
    has_assignments: bool = True
