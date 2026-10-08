"""Caracterización: normalización JSON de proveedores (Gemini v5 / legacy)."""

from __future__ import annotations

import pytest

from config import constants
from core.exceptions import InvalidJSONOutputError
from core.validators import validate_anomaly_output_dict, validate_gemini_raw_dict
from ai_clients.json_normalizer import normalize_anomaly_output


class TestGeminiRawNormalization:
    def test_v5_compact_payload_preserves_punt_order(self, v5_compact_gemini_payload):
        raw = validate_gemini_raw_dict(v5_compact_gemini_payload)
        assert constants.JSON_KEY_PUNT in raw
        assert raw[constants.JSON_KEY_PUNT] == [3, 0, 0, 0]
        assert raw[constants.JSON_KEY_SENALES]["llamas"] is True

    def test_legacy_puntuacion_clases_object_maps_to_punt_array(self):
        payload = {
            constants.JSON_KEY_SENALES_OBSERVADAS: {
                "colision": True,
                "llamas": False,
                "arma": False,
                "sustraccion": False,
                "golpes": False,
                "destello": False,
            },
            constants.JSON_KEY_PUNTUACION_CLASES: {
                "incendios": 0,
                "accidentes de transito": 3,
                "incidentes peatonales": 0,
                "sin incidentes catalogizados": 0,
            },
            constants.JSON_KEY_CATEGORIA_NORMALIZADA: "accidentes de transito",
            constants.JSON_KEY_CATEGORIA_PROBABLE: "accidente",
            constants.JSON_KEY_CONFIANZA: 0.8,
            constants.JSON_KEY_JUSTIFICACION_BREVE: "Choque visible.",
            constants.JSON_KEY_EVIDENCIAS_CLAVE: ["f1:colision"],
            constants.JSON_KEY_TRIGGER_FRAME_INDEX: 1,
        }
        raw = validate_gemini_raw_dict(payload)
        assert raw[constants.JSON_KEY_PUNT] == [0, 3, 0, 0]

    def test_truncated_v5_gets_default_evidencias_clave(self):
        payload = {
            constants.JSON_KEY_SENALES: {
                "colision": False,
                "llamas": False,
                "arma": True,
                "sustraccion": False,
                "golpes": False,
                "destello": False,
            },
            constants.JSON_KEY_PUNT: [0, 0, 2, 0],
            constants.JSON_KEY_CATEGORIA_NORMALIZADA: "incidentes peatonales",
            constants.JSON_KEY_CATEGORIA_PROBABLE: "disparo",
            constants.JSON_KEY_CONFIANZA: 0.7,
            constants.JSON_KEY_JUSTIFICACION_BREVE: "Arma visible.",
            constants.JSON_KEY_TRIGGER_FRAME_INDEX: 3,
        }
        raw = validate_gemini_raw_dict(payload)
        assert raw[constants.JSON_KEY_EVIDENCIAS_CLAVE] == ["f3:evento principal"]


class TestAnomalyOutputContract:
    def test_v5_produces_required_output_keys(self, v5_compact_gemini_payload):
        out = validate_anomaly_output_dict(v5_compact_gemini_payload, n_frames=3)
        for key in constants.REQUIRED_OUTPUT_KEYS:
            assert key in out
        assert out[constants.JSON_KEY_CATEGORY_SLUG] == "incendios"
        assert out[constants.JSON_KEY_EVIDENCES] == out[constants.JSON_KEY_EVIDENCIAS_CLAVE]
        assert out[constants.JSON_KEY_TRIGGER_FRAME_INDEX] == 2

    def test_trigger_clamped_to_n_frames(self, v5_compact_gemini_payload):
        out = validate_anomaly_output_dict(v5_compact_gemini_payload, n_frames=2)
        assert out[constants.JSON_KEY_TRIGGER_FRAME_INDEX] == 2

    def test_legacy_narrative_path_classifies_robbery_as_sin_incidentes_today(
        self, legacy_narrative_payload
    ):
        """Comportamiento actual: narrativa legacy sin senales/punt → sin_incidentes."""
        out = validate_anomaly_output_dict(legacy_narrative_payload, n_frames=3)
        assert out[constants.JSON_KEY_CATEGORY_SLUG] == "sin_incidentes"
        assert out[constants.JSON_KEY_NORMALIZATION_CORRECTED] is True
        assert len(out[constants.JSON_KEY_EVIDENCES]) >= 1

    def test_senales_arma_override_probable_category(self):
        payload = {
            constants.JSON_KEY_SENALES: {
                "colision": False,
                "llamas": False,
                "arma": True,
                "sustraccion": False,
                "golpes": False,
                "destello": False,
            },
            constants.JSON_KEY_PUNT: [0, 0, 1, 2],
            constants.JSON_KEY_CATEGORIA_NORMALIZADA: "sin incidentes catalogizados",
            constants.JSON_KEY_CATEGORIA_PROBABLE: "normal",
            constants.JSON_KEY_CONFIANZA: 0.4,
            constants.JSON_KEY_JUSTIFICACION_BREVE: "Destello sin contexto.",
            constants.JSON_KEY_EVIDENCIAS_CLAVE: ["f1:destello"],
            constants.JSON_KEY_TRIGGER_FRAME_INDEX: 1,
        }
        out = validate_anomaly_output_dict(payload, n_frames=3)
        assert out[constants.JSON_KEY_CATEGORY_SLUG] == "incidentes_peatonales"
        assert out[constants.JSON_KEY_NORMALIZATION_CORRECTED] is True

    def test_empty_payload_raises_invalid_json(self):
        with pytest.raises(InvalidJSONOutputError):
            validate_anomaly_output_dict({})

    def test_normalize_anomaly_output_no_persist(self, v5_compact_gemini_payload, monkeypatch):
        from pathlib import Path

        fake_dir = Path(__file__).resolve().parent / "_char_tmp_gemini_json"
        fake_dir.mkdir(exist_ok=True)
        monkeypatch.setattr("ai_clients.json_normalizer.settings.GEMINI_JSON_DIR", fake_dir)
        out = normalize_anomaly_output(
            v5_compact_gemini_payload,
            clip_id="test_clip",
            persist=False,
            n_frames=3,
        )
        assert out[constants.JSON_KEY_CATEGORY_SLUG] == "incendios"
        assert list(fake_dir.glob("test_clip__*.json")) == []
