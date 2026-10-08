"""Caracterización: contrato InferenceRecord y lector tolerante."""

from __future__ import annotations

from core.run_record import (
    INFERENCE_RECORD_METADATA_KEY,
    INFERENCE_RECORD_SCHEMA_VERSION,
    InferenceRecordSchema,
    attach_inference_record_to_metadata,
    build_inference_record,
    infer_severity_from_category,
    load_inference_record,
)


class TestBuildInferenceRecord:
    def test_new_run_has_explicit_provenance(self, sample_pipeline_metadata, v5_compact_gemini_payload):
        record = build_inference_record(
            sample_pipeline_metadata,
            v5_compact_gemini_payload,
            provider="gemini",
            recorded_at="2026-06-09T12:00:00+00:00",
        )
        assert record.run_id == sample_pipeline_metadata["clip_id"]
        assert record.provider == "gemini"
        assert record.prompt_version is not None
        assert record.taxonomy_version == "v2_incidentes_4clases"
        assert record.frame_selection_strategy_id == "aufm_global"
        assert record.category_slug_final == "incendios"
        assert record.confidence_origin == "model_confianza"
        assert record.confidence_value == 0.88
        assert len(record.selected_frames) == 3
        assert record.fallback_used is False

    def test_attach_adds_nested_key_without_removing_legacy(
        self, sample_pipeline_metadata, v5_compact_gemini_payload
    ):
        meta = dict(sample_pipeline_metadata)
        legacy_keys = set(meta.keys())
        attach_inference_record_to_metadata(
            meta,
            v5_compact_gemini_payload,
            provider="gemini",
        )
        assert INFERENCE_RECORD_METADATA_KEY in meta
        assert legacy_keys.issubset(set(meta.keys()))
        assert meta["clip_id"] == sample_pipeline_metadata["clip_id"]
        assert meta["inference_record_schema_version"] == INFERENCE_RECORD_SCHEMA_VERSION

    def test_batch_source_detected_from_batch_eval(self, sample_pipeline_metadata, v5_compact_gemini_payload):
        meta = dict(sample_pipeline_metadata)
        meta["batch_eval"] = {"experiment_id": "n3_lot_02", "video_filename": "Robbery040_x264.mp4"}
        record = build_inference_record(meta, v5_compact_gemini_payload, provider="gemini")
        assert record.dataset_source == "batch_ucf"

    def test_fallback_reason_when_fallback_used(self, sample_pipeline_metadata, v5_compact_gemini_payload):
        meta = dict(sample_pipeline_metadata)
        meta["fallback_used"] = True
        meta["fallback_reason"] = "aufm_window_deficit:aufm_global"
        record = build_inference_record(meta, v5_compact_gemini_payload, provider="gemini")
        assert record.fallback_used is True
        assert record.fallback_reason == "aufm_window_deficit:aufm_global"

    def test_normalization_repairs_captured(self, sample_pipeline_metadata):
        mo = {
            "categoria_normalizada": "incidentes peatonales",
            "category_slug": "incidentes_peatonales",
            "confianza": 0.7,
            "normalization_corrected": True,
            "normalization_reason": "senales_forzadas",
        }
        record = build_inference_record(sample_pipeline_metadata, mo, provider="gemini")
        assert record.repair_flags.get("normalization_corrected") is True
        assert "senales_forzadas" in record.normalization_repairs


class TestLoadInferenceRecord:
    def test_load_embedded_record(self, sample_pipeline_metadata, v5_compact_gemini_payload):
        meta = attach_inference_record_to_metadata(
            dict(sample_pipeline_metadata),
            v5_compact_gemini_payload,
            provider="gemini",
        )
        loaded = load_inference_record(meta, rehydrate_if_missing=False)
        assert isinstance(loaded, InferenceRecordSchema)
        assert loaded.clip_id == meta["clip_id"]
        assert loaded.provider == "gemini"

    def test_rehydrate_legacy_metadata(self, sample_pipeline_metadata, v5_compact_gemini_payload):
        loaded = load_inference_record(
            sample_pipeline_metadata,
            model_output=v5_compact_gemini_payload,
        )
        assert loaded is not None
        assert "rehydrated_from_legacy_metadata" in loaded.provenance_notes
        assert loaded.category_slug_final == "incendios"


class TestSeverityMirror:
    def test_incendios_severity_critical_by_taxonomy(self):
        level, label = infer_severity_from_category("incendios")
        assert level == "critical"
        assert label == "Crítica"
