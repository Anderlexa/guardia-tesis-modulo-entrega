"""Definición de estratos, grupos y reglas de muestreo (fuente de verdad)."""

from dataclasses import dataclass


@dataclass(frozen=True)
class EvalStratum:
    slug: str
    group_number: int
    group_code: str
    group_name: str
    category_slug: str
    subcategory_slug: str | None
    ground_truth_v2: str
    folder_names: tuple[str, ...]


EVAL_STRATA: tuple[EvalStratum, ...] = (
    EvalStratum(
        slug="incendios",
        group_number=1,
        group_code="g1",
        group_name="G1 — Incendios",
        category_slug="incendios",
        subcategory_slug=None,
        ground_truth_v2="incendios",
        folder_names=("clips Incendios provocados",),
    ),
    EvalStratum(
        slug="accidentes_transito",
        group_number=2,
        group_code="g2",
        group_name="G2 — Accidentes de tránsito",
        category_slug="accidentes_transito",
        subcategory_slug=None,
        ground_truth_v2="accidentes_transito",
        folder_names=("clips Accidentes de transito",),
    ),
    EvalStratum(
        slug="robos",
        group_number=3,
        group_code="g3",
        group_name="G3 — Robos",
        category_slug="incidentes_peatonales",
        subcategory_slug="robos",
        ground_truth_v2="incidentes_peatonales",
        folder_names=("clips robos",),
    ),
    EvalStratum(
        slug="peleas",
        group_number=4,
        group_code="g4",
        group_name="G4 — Peleas",
        category_slug="incidentes_peatonales",
        subcategory_slug="peleas",
        ground_truth_v2="incidentes_peatonales",
        folder_names=("clips Peleas",),
    ),
    EvalStratum(
        slug="disparos",
        group_number=5,
        group_code="g5",
        group_name="G5 — Disparos",
        category_slug="incidentes_peatonales",
        subcategory_slug="disparos",
        ground_truth_v2="incidentes_peatonales",
        folder_names=("clips Disparos",),
    ),
    EvalStratum(
        slug="sin_incidentes_catalogizados",
        group_number=6,
        group_code="g6",
        group_name="G6 — Sin incidentes catalogizados",
        category_slug="sin_incidentes_catalogizados",
        subcategory_slug=None,
        ground_truth_v2="sin_incidentes",
        folder_names=("clips videos normales",),
    ),
)

STRATUM_BY_SLUG = {s.slug: s for s in EVAL_STRATA}
STRATUM_BY_GROUP = {s.group_number: s for s in EVAL_STRATA}
STRATUM_BY_CODE = {s.group_code: s for s in EVAL_STRATA}
