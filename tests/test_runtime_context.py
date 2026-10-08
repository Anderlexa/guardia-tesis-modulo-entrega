"""Tests de aislamiento: InferenceRuntimeContext sin mutar settings global."""

from __future__ import annotations

import threading
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from config import settings
from core.runtime_context import InferenceRuntimeContext
from core.schemas import PipelineResultSchema


class TestInferenceRuntimeContext:
    def test_for_provider_gemini_vs_local_differ(self):
        gemini = InferenceRuntimeContext.for_provider("gemini")
        local = InferenceRuntimeContext.for_provider("local")
        assert gemini.provider == "gemini"
        assert local.provider == "local"
        assert gemini.prompt_version != local.prompt_version or gemini.model_id != local.model_id

    def test_from_settings_does_not_mutate_global_provider(self, monkeypatch):
        monkeypatch.setattr(settings, "ACTIVE_MODEL_PROVIDER", "gemini")
        InferenceRuntimeContext.from_settings(provider_override="local")
        assert settings.ACTIVE_MODEL_PROVIDER == "gemini"

    def test_ollama_unified_override_without_settings_mutation(self, monkeypatch):
        monkeypatch.setattr(settings, "OLLAMA_UNIFIED_STAGE", False)
        monkeypatch.setattr(settings, "OLLAMA_TWO_STAGE", True)
        ctx = InferenceRuntimeContext.from_settings(ollama_unified_stage=True)
        assert ctx.uses_ollama_unified() is True
        assert ctx.uses_ollama_two_stage() is False
        assert settings.OLLAMA_UNIFIED_STAGE is False
        assert settings.OLLAMA_TWO_STAGE is True

    def test_concurrent_contexts_isolated(self, monkeypatch):
        monkeypatch.setattr(settings, "ACTIVE_MODEL_PROVIDER", "gemini")
        results: list[str] = []
        barrier = threading.Barrier(2)

        def worker(provider: str) -> None:
            barrier.wait()
            ctx = InferenceRuntimeContext.for_provider(provider)
            results.append(ctx.provider)
            assert settings.ACTIVE_MODEL_PROVIDER == "gemini"

        t1 = threading.Thread(target=worker, args=("gemini",))
        t2 = threading.Thread(target=worker, args=("local",))
        t1.start()
        t2.start()
        t1.join()
        t2.join()
        assert sorted(results) == ["gemini", "local"]


class TestLocalAdapterUsesRuntime:
    def test_adapter_reads_provider_from_runtime_not_settings(self, monkeypatch):
        monkeypatch.setattr(settings, "ACTIVE_MODEL_PROVIDER", "gemini")
        captured: list[str] = []

        def fake_gemini(**kwargs):
            captured.append("gemini")
            return '{"categoria_normalizada":"incendios"}'

        monkeypatch.setattr(
            "ai_clients.local_adapter.analyze_collage_with_gemini",
            fake_gemini,
        )
        from ai_clients.local_adapter import analyze_collage_with_active_provider

        pr = PipelineResultSchema(
            clip_id="ctx_test",
            n_requested=3,
            selected_indices=[1, 2, 3],
            selected_timestamps_sec=[0.1, 0.2, 0.3],
            motion_scores=[1.0, 2.0, 3.0],
            fallback_used=False,
            collage_path="C:/fake/collage.png",
            metadata_path="C:/fake/meta.json",
        )
        ctx = InferenceRuntimeContext.for_provider("gemini")
        analyze_collage_with_active_provider(pr, persist=False, runtime=ctx)
        assert captured == ["gemini"]
        assert settings.ACTIVE_MODEL_PROVIDER == "gemini"


class TestProcessClipNoGlobalMutation:
    def test_provider_override_leaves_settings_intact(self, monkeypatch):
        import tempfile

        work = Path(tempfile.mkdtemp(prefix="guardia_ctx_", dir=Path.cwd()))
        try:
            monkeypatch.setattr(settings, "ACTIVE_MODEL_PROVIDER", "gemini")
            monkeypatch.setattr(settings, "RAW_CLIPS_DIR", work)

            fake_pipeline = MagicMock()
            fake_pipeline.collage_path = str(work / "c.png")
            fake_pipeline.metadata_path = str(work / "m.json")
            fake_pipeline.clip_id = "clip_ctx_test"

            meta = {
                "clip_id": "clip_ctx_test",
                "metadata_path": str(work / "m.json"),
                "collage_path": str(work / "c.png"),
                "selected_indices": [1, 2, 3],
                "selected_timestamps_sec": [0.1, 0.2, 0.3],
                "motion_scores": [1.0, 2.0, 3.0],
                "fallback_used": False,
                "selection_strategy": "dense_optical_flow_farneback_aufm_theta_delta_rank",
                "selection_strategy_id": "aufm_global",
            }
            (work / "m.json").write_text("{}", encoding="utf-8")

            monkeypatch.setattr(
                "backend.services.run_visual_representation_pipeline",
                lambda **kwargs: fake_pipeline,
            )
            monkeypatch.setattr("backend.services._load_pipeline_metadata", lambda _p: meta)
            monkeypatch.setattr("backend.services._save_upload_to_raw_clips", lambda _u: work / "v.mp4")
            monkeypatch.setattr(
                "backend.services.analyze_visual_representation",
                lambda *a, **k: ({"category_slug": "incendios", "categoria_normalizada": "incendios", "confianza": 0.9, "category": "incendios", "categoria_probable": "incendios", "justificacion_breve": "x", "trigger_frame_index": 1, "before": "a", "during": "b", "after": "c", "evidences": ["f1:a"], "evidencias_clave": ["f1:a"], "normalization_corrected": False}, {}),
            )
            monkeypatch.setattr("backend.services.save_json", lambda *a, **k: None)
            monkeypatch.setattr("backend.services.invalidate_manual_runs_index", lambda: None)
            monkeypatch.setattr("backend.services._ensure_operator_validation_on_metadata", lambda _m: None)

            from backend.services import process_clip_service

            video = work / "v.mp4"
            video.write_bytes(b"\x00")
            process_clip_service(clip_source=video, n=3, provider_override="local")

            assert settings.ACTIVE_MODEL_PROVIDER == "gemini"
        finally:
            import shutil

            shutil.rmtree(work, ignore_errors=True)
