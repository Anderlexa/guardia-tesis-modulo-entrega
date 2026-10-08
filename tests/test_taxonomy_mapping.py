"""Caracterización: scoring, taxonomía v2/legacy y orden de ``punt``."""

from __future__ import annotations

import pytest

from config import constants
from core.category_catalog import (
    CATEGORY_SLUG_INCIDENTES_PEATONALES,
    CATEGORY_SLUG_INCENDIOS,
    CATEGORY_SLUG_ACCIDENTES,
    LEGACY_SLUG_DISPAROS,
    LEGACY_SLUG_PELEAS,
    LEGACY_SLUG_ROBOS,
    TAXONOMY_VERSION,
    canonicalize_for_metrics,
    categories_match_canonical,
    category_from_folder_name,
    ground_truth_eval_from_folder,
    normalize_to_slug,
    slug_to_eval_slug,
)
from core.category_scoring import (
    get_structured_from_payload,
    parse_puntuacion_clases,
    resolve_slug_from_structured_analysis,
)


class TestTaxonomyVersion:
    def test_taxonomy_version_frozen(self):
        assert TAXONOMY_VERSION == "v2_incidentes_4clases"

    def test_punt_v2_label_order_matches_constants(self):
        order = constants.PUNT_V2_CLASS_LABELS
        assert order == (
            "incendios",
            "accidentes de transito",
            "incidentes peatonales",
            "sin incidentes catalogizados",
        )


class TestLegacyToEvalMapping:
    @pytest.mark.parametrize(
        "legacy_slug,expected_eval",
        [
            (LEGACY_SLUG_DISPAROS, CATEGORY_SLUG_INCIDENTES_PEATONALES),
            (LEGACY_SLUG_PELEAS, CATEGORY_SLUG_INCIDENTES_PEATONALES),
            (LEGACY_SLUG_ROBOS, CATEGORY_SLUG_INCIDENTES_PEATONALES),
            ("incendios_provocados", CATEGORY_SLUG_INCENDIOS),
            ("accidentes_transito", CATEGORY_SLUG_ACCIDENTES),
        ],
    )
    def test_slug_to_eval_slug_collapses_legacy(self, legacy_slug, expected_eval):
        assert slug_to_eval_slug(legacy_slug) == expected_eval

    @pytest.mark.parametrize(
        "folder_hint,legacy_folder_slug",
        [
            ("Disparos", LEGACY_SLUG_DISPAROS),
            ("Incendios provocados", "incendios_provocados"),
            ("Accidentes de transito", "accidentes_transito"),
            ("Peleas", LEGACY_SLUG_PELEAS),
            ("Robos", LEGACY_SLUG_ROBOS),
        ],
    )
    def test_category_from_folder_name_legacy(self, folder_hint, legacy_folder_slug):
        assert category_from_folder_name(folder_hint) == legacy_folder_slug

    def test_ground_truth_eval_maps_disparos_to_peatonales(self):
        assert ground_truth_eval_from_folder("Disparos") == CATEGORY_SLUG_INCIDENTES_PEATONALES


class TestNormalizeToSlug:
    def test_legacy_disparos_maps_via_synonym_group(self):
        slug, corrected, reason = normalize_to_slug("disparos")
        assert slug == CATEGORY_SLUG_INCIDENTES_PEATONALES
        assert corrected is True
        assert reason == "sinonimo_mapeado"

    def test_eval_slug_incendios_unchanged(self):
        slug, corrected, reason = normalize_to_slug("incendios")
        assert slug == CATEGORY_SLUG_INCENDIOS
        assert corrected is False
        assert reason is None

    def test_ambiguous_none_maps_to_indeterminada(self):
        slug, corrected, _ = normalize_to_slug("none")
        assert slug == "indeterminada"
        assert corrected is True


class TestPuntScoring:
    def test_parse_puntuacion_clases_array_order(self):
        scores = parse_puntuacion_clases([2, 0, 1, 0])
        assert scores is not None
        assert scores["incendios"] == 2.0
        assert scores["accidentes de transito"] == 0.0
        assert scores["incidentes peatonales"] == 1.0
        assert scores["sin incidentes catalogizados"] == 0.0

    def test_parse_puntuacion_clases_caps_scores_at_three(self):
        scores = parse_puntuacion_clases([1, 2, 3, 4, 99])
        assert scores is not None
        assert scores["sin incidentes catalogizados"] == 3.0

    def test_get_structured_from_payload_aliases(self):
        payload = {
            constants.JSON_KEY_SENALES_OBSERVADAS: {
                "colision_vehicular": True,
                "llamas_o_combustion_sostenida": False,
                "arma_de_fuego_o_gesto_tiro": False,
                "sustraccion_de_bien": False,
                "golpes_o_forcejeo_sin_arma": False,
                "destello_aislado_sin_arma": False,
            },
            constants.JSON_KEY_PUNTUACION_CLASES: [0, 3, 0, 0],
        }
        senales, punt = get_structured_from_payload(payload)
        assert senales is not None
        assert senales["colision_vehicular"] is True
        assert punt is not None
        assert punt["accidentes de transito"] == 3.0

    def test_resolve_slug_signals_arma_beats_punt(self):
        payload = {
            constants.JSON_KEY_SENALES: {
                "colision": False,
                "llamas": False,
                "arma": True,
                "sustraccion": False,
                "golpes": False,
                "destello": False,
            },
            constants.JSON_KEY_PUNT: [3, 0, 0, 0],
        }
        slug, scored, reason = resolve_slug_from_structured_analysis(
            payload, fallback_slug=CATEGORY_SLUG_INCENDIOS
        )
        assert slug == CATEGORY_SLUG_INCIDENTES_PEATONALES
        assert scored is True
        assert reason == "senales_forzadas"


class TestBatchMetricsMatch:
    def test_categories_match_canonical_uses_eval_slugs(self):
        assert categories_match_canonical("disparos", "incidentes_peatonales") is True
        assert categories_match_canonical("disparos", "robos") is True
        assert categories_match_canonical("incendios_provocados", "incendios") is True
        assert categories_match_canonical("disparos", "incendios") is False

    def test_canonicalize_for_metrics_idempotent_on_v2(self):
        assert canonicalize_for_metrics("incidentes_peatonales") == CATEGORY_SLUG_INCIDENTES_PEATONALES
