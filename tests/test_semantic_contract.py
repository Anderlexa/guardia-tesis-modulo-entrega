"""Caracterización: contrato semántico formal (severidad, confianza, evidencias)."""

from __future__ import annotations

from core.category_catalog import LEGACY_V2_COMPATIBILITY_TABLE, LEGACY_TO_EVAL_SLUG
from core.semantic_contract import (
    CONFIDENCE_ORIGIN_HEURISTIC,
    CONFIDENCE_ORIGIN_MODEL,
    SEVERITY_BY_EVAL_SLUG,
    build_hmi_semantics,
    link_evidences_to_frames,
    parse_evidence_frame_position,
    resolve_confidence,
    resolve_severity,
)
from core.run_record import build_inference_record, infer_severity_from_category


class TestLegacyV2MappingTable:
    def test_table_covers_all_legacy_slugs(self):
        table_slugs = {row["legacy_slug"] for row in LEGACY_V2_COMPATIBILITY_TABLE}
        for legacy in LEGACY_TO_EVAL_SLUG:
            if legacy == "sin_incidentes":
                continue
            assert legacy in table_slugs or legacy in ("sin_incidentes",)

    def test_table_matches_legacy_to_eval_slug(self):
        for row in LEGACY_V2_COMPATIBILITY_TABLE:
            assert LEGACY_TO_EVAL_SLUG[row["legacy_slug"]] == row["v2_slug"]


class TestSeverityBySlug:
    def test_incendios_is_critical_not_subprioritized(self):
        sev = resolve_severity(category_slug="incendios")
        assert sev["level"] == "critical"
        assert sev["source"] == "taxonomy_v2_slug"

    def test_accidentes_is_high(self):
        sev = resolve_severity(category_slug="accidentes_transito")
        assert sev["level"] == "high"

    def test_incendios_label_also_critical(self):
        level, label = infer_severity_from_category("incendios")
        assert level == "critical"
        assert label == "Crítica"


class TestConfidenceOrigin:
    def test_model_confianza_when_present(self, v5_compact_gemini_payload, sample_pipeline_metadata):
        conf = resolve_confidence(v5_compact_gemini_payload, sample_pipeline_metadata)
        assert conf["origin"] == CONFIDENCE_ORIGIN_MODEL
        assert conf["label"].endswith("(modelo)")

    def test_heuristic_when_missing_confianza(self, sample_pipeline_metadata):
        conf = resolve_confidence({"evidences": ["a", "b", "c"]}, sample_pipeline_metadata)
        assert conf["origin"] == CONFIDENCE_ORIGIN_HEURISTIC
        assert conf["label"].endswith("(estimada)")


class TestEvidenceLinking:
    def test_fn_colon_parses_position(self):
        assert parse_evidence_frame_position("f2:llamas") == 2
        assert parse_evidence_frame_position("Frame 3: humo") == 3

    def test_link_evidences_fn_format(self, sample_pipeline_metadata):
        from core.semantic_contract import build_frames_from_pipeline_summary

        frames = build_frames_from_pipeline_summary(sample_pipeline_metadata)
        linked = link_evidences_to_frames(
            ["f2:llamas", "f3:humo"],
            frames,
            trigger_frame_index=2,
        )
        assert linked[0]["framePos"] == 2
        assert linked[0]["importance"] == "high"
        assert linked[1]["framePos"] == 3


class TestHmiSemantics:
    def test_build_includes_provider_and_severity(
        self, sample_pipeline_metadata, v5_compact_gemini_payload
    ):
        sem = build_hmi_semantics(sample_pipeline_metadata, v5_compact_gemini_payload, provider="gemini")
        assert sem["severity"]["level"] == SEVERITY_BY_EVAL_SLUG["incendios"]
        assert sem["confidence"]["origin"] == CONFIDENCE_ORIGIN_MODEL
        assert sem["provider"]["provider"] == "gemini"

    def test_inference_record_carries_severity_source(
        self, sample_pipeline_metadata, v5_compact_gemini_payload
    ):
        record = build_inference_record(
            sample_pipeline_metadata,
            v5_compact_gemini_payload,
            provider="gemini",
        )
        assert record.severity_level_final == "critical"
        assert record.severity_source == "taxonomy_v2_slug"
