"""SQLAlchemy ORM models for semantic evaluation."""
from datetime import datetime, timezone
from sqlalchemy import (
    Column, Integer, SmallInteger, String, Text, Boolean, Numeric,
    DateTime, ForeignKey, UniqueConstraint, CheckConstraint, Index,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, relationship


class Base(DeclarativeBase):
    pass


class Batch(Base):
    __tablename__ = "batches"

    id = Column(Integer, primary_key=True)
    experiment_id = Column(String(100), unique=True, nullable=False)
    lot_number = Column(SmallInteger, nullable=False)
    display_name = Column(String(200), nullable=False)
    n_frames = Column(SmallInteger, nullable=False)
    model_provider = Column(String(50), nullable=False)
    model_name = Column(String(200), nullable=False)
    prompt_version = Column(String(100), nullable=False)
    taxonomy_version = Column(String(50), nullable=False, default="v2_incidentes_4clases")
    selection_strategy = Column(String(100), nullable=False)
    total_items = Column(SmallInteger, nullable=False)
    accuracy_pct = Column(Numeric(5, 2))
    status = Column(String(20), nullable=False, default="imported")
    started_at = Column(DateTime(timezone=True))
    finished_at = Column(DateTime(timezone=True))
    imported_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    metadata_json = Column(JSONB)

    variants = relationship("BatchVariant", back_populates="batch")
    ai_results = relationship("AiResult", back_populates="batch")


class BatchVariant(Base):
    __tablename__ = "batch_variants"
    __table_args__ = (
        UniqueConstraint("batch_id", "variant_id", name="uq_batch_variant"),
    )

    id = Column(Integer, primary_key=True)
    batch_id = Column(Integer, ForeignKey("batches.id"), nullable=False)
    variant_id = Column(String(100), nullable=False)
    selection_strategy = Column(String(200), nullable=False)
    baseline_accuracy = Column(Numeric(5, 2), nullable=False)
    variant_accuracy = Column(Numeric(5, 2), nullable=False)
    recovered = Column(SmallInteger, nullable=False, default=0)
    regressed = Column(SmallInteger, nullable=False, default=0)
    unchanged_fail = Column(SmallInteger, nullable=False, default=0)
    reanalyzed_count = Column(SmallInteger, nullable=False, default=0)
    is_active_for_eval = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime(timezone=True), nullable=False)

    batch = relationship("Batch", back_populates="variants")
    ai_results = relationship("AiResult", back_populates="batch_variant")


class Video(Base):
    __tablename__ = "videos"

    id = Column(Integer, primary_key=True)
    filename = Column(String(200), unique=True, nullable=False)
    filepath_relative = Column(String(500), nullable=False)
    folder_name_legacy = Column(String(100), nullable=False)
    ground_truth_legacy = Column(String(100), nullable=False)
    ground_truth_v2 = Column(String(100), nullable=False)
    video_url = Column(String(500))
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

    ai_results = relationship("AiResult", back_populates="video")
    assignments = relationship("VideoAssignment", back_populates="video")


class AiResult(Base):
    __tablename__ = "ai_results"
    __table_args__ = (
        UniqueConstraint("video_id", "batch_id", "batch_variant_id", name="uq_video_batch_variant"),
        CheckConstraint("confianza >= 0 AND confianza <= 1", name="ck_confianza_range"),
        Index("ix_ai_results_batch_video", "batch_id", "video_id"),
    )

    id = Column(Integer, primary_key=True)
    video_id = Column(Integer, ForeignKey("videos.id"), nullable=False)
    batch_id = Column(Integer, ForeignKey("batches.id"), nullable=False)
    batch_variant_id = Column(Integer, ForeignKey("batch_variants.id"), nullable=True)
    index_in_batch = Column(SmallInteger, nullable=False)
    clip_id = Column(String(200), nullable=False)
    collage_url = Column(String(500))

    # AI prediction
    predicted_category_raw = Column(Text)
    categoria_normalizada = Column(String(100), nullable=False)
    confianza = Column(Numeric(4, 3), nullable=False)
    justificacion_breve = Column(Text)
    trigger_frame_index = Column(SmallInteger)

    # Signals and scoring
    senales_json = Column(JSONB)
    punt_json = Column(JSONB)

    # Matching
    category_match_canonical = Column(Boolean, nullable=False)
    normalization_corrected = Column(Boolean, nullable=False, default=False)
    normalization_reason = Column(String(100))

    # Timing
    processing_time_sec = Column(Numeric(8, 3))
    visual_pipeline_sec = Column(Numeric(8, 3))
    ai_analysis_sec = Column(Numeric(8, 3))

    # Traceability
    selection_strategy = Column(String(100))
    reanalysis_of_clip_id = Column(String(200))
    processed_at = Column(DateTime(timezone=True))
    success = Column(Boolean, nullable=False, default=True)
    error_message = Column(Text)

    batch = relationship("Batch", back_populates="ai_results")
    batch_variant = relationship("BatchVariant", back_populates="ai_results")
    video = relationship("Video", back_populates="ai_results")
    narrative = relationship("Narrative", back_populates="ai_result", uselist=False)
    evidences = relationship("Evidence", back_populates="ai_result", order_by="Evidence.position")


class Narrative(Base):
    __tablename__ = "narratives"

    id = Column(Integer, primary_key=True)
    ai_result_id = Column(Integer, ForeignKey("ai_results.id", ondelete="CASCADE"), unique=True, nullable=False)
    narrative_before = Column(Text)
    narrative_during = Column(Text)
    narrative_after = Column(Text)

    ai_result = relationship("AiResult", back_populates="narrative")


class Evidence(Base):
    __tablename__ = "evidences"
    __table_args__ = (
        UniqueConstraint("ai_result_id", "position", name="uq_evidence_position"),
    )

    id = Column(Integer, primary_key=True)
    ai_result_id = Column(Integer, ForeignKey("ai_results.id", ondelete="CASCADE"), nullable=False)
    position = Column(SmallInteger, nullable=False)
    frame_ref = Column(String(10))
    description = Column(Text, nullable=False)

    ai_result = relationship("AiResult", back_populates="evidences")


class EvaluatorGroup(Base):
    __tablename__ = "evaluator_groups"

    id = Column(Integer, primary_key=True)
    group_number = Column(SmallInteger, unique=True, nullable=False)
    name = Column(String(100), nullable=False)
    group_code = Column(String(10))  # g1..g6
    category_slug = Column(String(100))
    subcategory_slug = Column(String(100))
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

    evaluators = relationship("Evaluator", back_populates="group")
    evaluation_items = relationship("EvaluationItem", back_populates="group")


class Evaluator(Base):
    __tablename__ = "evaluators"
    __table_args__ = (
        UniqueConstraint("group_id", "position_in_group", name="uq_group_position"),
    )

    id = Column(Integer, primary_key=True)
    group_id = Column(Integer, ForeignKey("evaluator_groups.id"), nullable=False)
    evaluator_code = Column(String(50), unique=True, nullable=False)
    display_name = Column(String(200))
    email = Column(String(200))
    position_in_group = Column(SmallInteger, nullable=False)
    is_active = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

    group = relationship("EvaluatorGroup", back_populates="evaluators")
    assignments = relationship("VideoAssignment", back_populates="evaluator")
    ratings = relationship("SemanticRating", back_populates="evaluator")
    progress = relationship("ProgressTracking", back_populates="evaluator", uselist=False)


class VideoAssignment(Base):
    __tablename__ = "video_assignments"
    __table_args__ = (
        UniqueConstraint("evaluator_id", "video_id", "batch_id", name="uq_evaluator_video_batch"),
        UniqueConstraint("evaluator_id", "evaluation_item_id", name="uq_evaluator_eval_item"),
    )

    id = Column(Integer, primary_key=True)
    evaluator_id = Column(Integer, ForeignKey("evaluators.id"), nullable=False)
    video_id = Column(Integer, ForeignKey("videos.id"), nullable=False)
    batch_id = Column(Integer, ForeignKey("batches.id"), nullable=False)
    evaluation_item_id = Column(Integer, ForeignKey("evaluation_items.id"), nullable=True)
    assignment_order = Column(SmallInteger, nullable=False)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

    evaluator = relationship("Evaluator", back_populates="assignments")
    video = relationship("Video", back_populates="assignments")
    evaluation_item = relationship("EvaluationItem", back_populates="assignments")
    rating = relationship("SemanticRating", back_populates="assignment", uselist=False)
    evaluation_response = relationship("EvaluationResponse", back_populates="assignment", uselist=False)


class SemanticRating(Base):
    __tablename__ = "semantic_ratings"
    __table_args__ = (
        UniqueConstraint("evaluator_id", "video_id", "batch_id", name="uq_rating_evaluator_video_batch"),
    )

    id = Column(Integer, primary_key=True)
    assignment_id = Column(Integer, ForeignKey("video_assignments.id"), unique=True, nullable=False)
    evaluator_id = Column(Integer, ForeignKey("evaluators.id"), nullable=False)
    video_id = Column(Integer, ForeignKey("videos.id"), nullable=False)
    batch_id = Column(Integer, ForeignKey("batches.id"), nullable=False)

    # Evaluator semantic rating
    rating_category = Column(String(100))
    agrees_with_ai = Column(Boolean)
    confidence_level = Column(SmallInteger)
    notes = Column(Text)

    # State
    status = Column(String(20), nullable=False, default="pending")
    started_at = Column(DateTime(timezone=True))
    confirmed_at = Column(DateTime(timezone=True))

    # Lock
    is_locked = Column(Boolean, nullable=False, default=False)
    locked_at = Column(DateTime(timezone=True))

    assignment = relationship("VideoAssignment", back_populates="rating")
    evaluator = relationship("Evaluator", back_populates="ratings")


class EvaluationSample(Base):
    """Corrida de muestreo estratificado (manifest persistente)."""
    __tablename__ = "evaluation_samples"

    id = Column(Integer, primary_key=True)
    sample_code = Column(String(100), unique=True, nullable=False)
    experiment_name = Column(String(200), nullable=False)
    random_seed = Column(Integer, nullable=False)
    videos_per_stratum = Column(SmallInteger, nullable=False, default=10)
    local_lot_key = Column(String(50), nullable=False)
    cloud_lot_key = Column(String(50), nullable=False)
    markdown_path = Column(String(500))
    metadata_json = Column(JSONB)
    selected_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

    sampled_videos = relationship("SampledVideo", back_populates="sample")
    evaluation_items = relationship("EvaluationItem", back_populates="sample")


class SampledVideo(Base):
    """Video base incluido en la muestra (fijo, no se recalcula por evaluador)."""
    __tablename__ = "sampled_videos"
    __table_args__ = (
        UniqueConstraint("sample_id", "stratum_slug", "video_id", name="uq_sample_stratum_video"),
    )

    id = Column(Integer, primary_key=True)
    sample_id = Column(Integer, ForeignKey("evaluation_samples.id"), nullable=False)
    stratum_slug = Column(String(100), nullable=False)
    category_slug = Column(String(100), nullable=False)
    subcategory_slug = Column(String(100))
    video_id = Column(Integer, ForeignKey("videos.id"), nullable=False)
    selection_index = Column(SmallInteger, nullable=False)
    stratum_eligible_count = Column(SmallInteger, nullable=False)
    base_video_key = Column(String(200), nullable=False)

    sample = relationship("EvaluationSample", back_populates="sampled_videos")
    video = relationship("Video")


class EvaluationItem(Base):
    """Elemento evaluable v3: comparación ciega de dos interpretaciones sobre un video base."""
    __tablename__ = "evaluation_items"
    __table_args__ = (
        UniqueConstraint("sample_id", "group_id", "base_video_id", name="uq_item_group_video"),
        CheckConstraint(
            "description_1_source IS NULL OR description_1_source IN ('cloud', 'local')",
            name="ck_description_1_source",
        ),
        CheckConstraint(
            "description_2_source IS NULL OR description_2_source IN ('cloud', 'local')",
            name="ck_description_2_source",
        ),
    )

    id = Column(Integer, primary_key=True)
    sample_id = Column(Integer, ForeignKey("evaluation_samples.id"), nullable=False)
    group_id = Column(Integer, ForeignKey("evaluator_groups.id"), nullable=False)
    category_slug = Column(String(100), nullable=False)
    subcategory_slug = Column(String(100))
    base_video_id = Column(Integer, ForeignKey("videos.id"), nullable=False)
    # Legacy v2 (nullable tras migración v3)
    ai_mode = Column(String(20), nullable=True)
    source_batch_id = Column(Integer, ForeignKey("batches.id"), nullable=False)
    ai_result_id = Column(Integer, ForeignKey("ai_results.id"), nullable=True)
    video_label = Column(String(300), nullable=False)
    order_index = Column(SmallInteger, nullable=False)
    # v3 — presentación ciega dual
    cloud_result_id = Column(Integer, ForeignKey("ai_results.id"), nullable=True)
    local_result_id = Column(Integer, ForeignKey("ai_results.id"), nullable=True)
    description_1_narrative = Column(JSONB)
    description_2_narrative = Column(JSONB)
    description_1_source = Column(String(20))
    description_2_source = Column(String(20))
    ui_presentation_mode = Column(String(50), default="blind_dual_alternating_v1")
    rubric_version = Column(String(50))
    is_active = Column(Boolean, nullable=False, default=True)

    sample = relationship("EvaluationSample", back_populates="evaluation_items")
    group = relationship("EvaluatorGroup", back_populates="evaluation_items")
    assignments = relationship("VideoAssignment", back_populates="evaluation_item")
    responses = relationship("EvaluationResponse", back_populates="evaluation_item")


class EvaluationResponse(Base):
    """Respuesta humana v3: dos calificaciones integrales (1-10) por item comparativo."""
    __tablename__ = "evaluation_responses"
    __table_args__ = (
        UniqueConstraint("evaluator_id", "evaluation_item_id", name="uq_response_evaluator_item"),
        CheckConstraint(
            "semantic_quality_score IS NULL OR (semantic_quality_score >= 1 AND semantic_quality_score <= 10)",
            name="ck_semantic_quality_score",
        ),
        CheckConstraint(
            "description_1_score IS NULL OR (description_1_score >= 1 AND description_1_score <= 10)",
            name="ck_description_1_score",
        ),
        CheckConstraint(
            "description_2_score IS NULL OR (description_2_score >= 1 AND description_2_score <= 10)",
            name="ck_description_2_score",
        ),
    )

    id = Column(Integer, primary_key=True)
    evaluation_item_id = Column(Integer, ForeignKey("evaluation_items.id"), nullable=False)
    assignment_id = Column(Integer, ForeignKey("video_assignments.id"), unique=True, nullable=True)
    group_id = Column(Integer, ForeignKey("evaluator_groups.id"), nullable=False)
    evaluator_id = Column(Integer, ForeignKey("evaluators.id"), nullable=False)
    description_1_score = Column(SmallInteger, nullable=True)
    description_2_score = Column(SmallInteger, nullable=True)
    semantic_quality_score = Column(SmallInteger, nullable=True)  # legacy v2
    before_score = Column(SmallInteger, nullable=True)
    during_score = Column(SmallInteger, nullable=True)
    after_score = Column(SmallInteger, nullable=True)
    rubric_version = Column(String(50), nullable=False)
    status = Column(String(20), nullable=False, default="confirmed")
    submitted_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

    evaluation_item = relationship("EvaluationItem", back_populates="responses")
    assignment = relationship("VideoAssignment", back_populates="evaluation_response")
    evaluator = relationship("Evaluator")


class ProgressTracking(Base):
    __tablename__ = "progress_tracking"

    id = Column(Integer, primary_key=True)
    evaluator_id = Column(Integer, ForeignKey("evaluators.id"), unique=True, nullable=False)
    total_assigned = Column(SmallInteger, nullable=False, default=0)
    completed = Column(SmallInteger, nullable=False, default=0)
    last_video_id = Column(Integer, ForeignKey("videos.id"))
    last_activity = Column(DateTime(timezone=True))
    updated_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

    evaluator = relationship("Evaluator", back_populates="progress")


class ImportJob(Base):
    __tablename__ = "import_jobs"

    id = Column(Integer, primary_key=True)
    source_type = Column(String(50), nullable=False)
    source_path = Column(Text, nullable=False)
    batch_id = Column(Integer, ForeignKey("batches.id"))
    variant_id = Column(Integer, ForeignKey("batch_variants.id"))
    total_items = Column(Integer, nullable=False, default=0)
    imported_items = Column(Integer, nullable=False, default=0)
    skipped_items = Column(Integer, nullable=False, default=0)
    error_items = Column(Integer, nullable=False, default=0)
    status = Column(String(20), nullable=False, default="pending")
    started_at = Column(DateTime(timezone=True))
    finished_at = Column(DateTime(timezone=True))
    error_log = Column(Text)


class ImportJobItem(Base):
    __tablename__ = "import_job_items"

    id = Column(Integer, primary_key=True)
    import_job_id = Column(Integer, ForeignKey("import_jobs.id"), nullable=False)
    video_filename = Column(String(200), nullable=False)
    status = Column(String(20), nullable=False)
    error_message = Column(Text)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))


class AuditLog(Base):
    __tablename__ = "audit_log"

    id = Column(Integer, primary_key=True)
    table_name = Column(String(100), nullable=False)
    record_id = Column(Integer)
    action = Column(String(20), nullable=False)
    actor = Column(String(100))
    old_data = Column(JSONB)
    new_data = Column(JSONB)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
