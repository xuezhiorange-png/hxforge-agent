"""Approved P330 geometries as intact pairs.

The four pairs were jointly calculated and are not a cartesian product of
their shells and lengths. Official enumeration of the verified P330 basis
rates each intact pair whose rebuilt tube count matches the approved layout.
Pairs are not recombined with other shells or lengths.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from decimal import Decimal
from typing import Any

from hexagent.canonical_json import canonical_sha256
from hexagent.exchangers.shell_tube.manufacturable_candidates import service as mc
from hexagent.exchangers.shell_tube.manufacturable_candidates.canonical import (
    request_hash as task168_request_hash_digest,
)
from hexagent.execution_identity import official_v09_active
from prototypes.v08_general_user_case.solver_handoff import V08SolverHandoffV1
from prototypes.v08_general_user_case.user_design_case import NormalizedUserDesignCase
from prototypes.v08_geometry_candidate_generation.discrete_space import (
    DEFAULT_V08_DISCRETE_SPACE_PATH,
    TubeBaffleLadderStep,
    V08DiscreteSpaceAuthority,
    format_engineering_decimal,
    load_v08_discrete_space,
)
from prototypes.v08_geometry_candidate_generation.generator import _geometry_projection_hash
from prototypes.v08_geometry_candidate_generation.p330_task024_cut_from_coordinates_v08 import (
    first_combo,
    layout_for_candidate,
)
from prototypes.v08_geometry_candidate_generation.structural_bundles import (
    V08StructuralGeometryBundle,
)
from prototypes.v08_geometry_candidate_generation.task168_builder import (
    build_v08_task168_request,
)

P330_CASE_ID = "HXFORGE_330KW_STRICT_DP"
P330_TARGET_DUTY_W = Decimal("330000")
P330_TUBE_MASS_FLOW_KG_S = Decimal("12")
P330_SHELL_MASS_FLOW_KG_S = Decimal("20")
P330_TUBE_DP_LIMIT_PA = Decimal("1150")
P330_SHELL_DP_LIMIT_PA = Decimal("1180")
AUTHORITY_ID = "V09-02-P330-APPROVED-PAIRED-CANDIDATES-R1"


@dataclass(frozen=True)
class ApprovedP330Pair:
    pair_id: str
    shell_inside_diameter_m: Decimal
    tube_length_m: Decimal
    baffle_count: int
    resolved_baffle_cut: Decimal
    physical_tube_count: int

    @property
    def baffle_spacing_m(self) -> Decimal:
        return (self.tube_length_m / Decimal(self.baffle_count + 1)).quantize(Decimal("0.000001"))


APPROVED_P330_PAIRS: tuple[ApprovedP330Pair, ...] = (
    ApprovedP330Pair(
        pair_id="SHELL_0.94_L6.0_N955",
        shell_inside_diameter_m=Decimal("0.94"),
        tube_length_m=Decimal("6.0"),
        baffle_count=4,
        resolved_baffle_cut=Decimal("0.2782099789473684210526315789"),
        physical_tube_count=955,
    ),
    ApprovedP330Pair(
        pair_id="SHELL_1.00_L5.5_N1075",
        shell_inside_diameter_m=Decimal("1.00"),
        tube_length_m=Decimal("5.5"),
        baffle_count=4,
        resolved_baffle_cut=Decimal("0.2472626736842105263157894737"),
        physical_tube_count=1075,
    ),
    ApprovedP330Pair(
        pair_id="SHELL_1.00_L6.0_N1075",
        shell_inside_diameter_m=Decimal("1.00"),
        tube_length_m=Decimal("6.0"),
        baffle_count=4,
        resolved_baffle_cut=Decimal("0.2472626736842105263157894737"),
        physical_tube_count=1075,
    ),
    ApprovedP330Pair(
        pair_id="SHELL_1.20_L6.0_N1585",
        shell_inside_diameter_m=Decimal("1.20"),
        tube_length_m=Decimal("6.0"),
        baffle_count=4,
        resolved_baffle_cut=Decimal("0.2524205578947368421052631579"),
        physical_tube_count=1585,
    ),
)


def admitted_pair_ids() -> str:
    return ",".join(pair.pair_id for pair in APPROVED_P330_PAIRS)


def pair_catalog_is_not_a_product() -> bool:
    """Shell 0.94 m was not approved at 5.5 m, and 1.20 m was not approved at 5.5 m."""
    keys = {
        (pair.shell_inside_diameter_m, pair.tube_length_m, pair.physical_tube_count)
        for pair in APPROVED_P330_PAIRS
    }
    forbidden = {
        (Decimal("0.94"), Decimal("5.5"), 955),
        (Decimal("1.20"), Decimal("5.5"), 1585),
        (Decimal("0.94"), Decimal("6.0"), 1075),
    }
    return keys.isdisjoint(forbidden) and len(keys) == 4


def verified_p330_basis(normalized: NormalizedUserDesignCase) -> bool:
    if not official_v09_active():
        return False
    if normalized.engineering_case_id != P330_CASE_ID:
        return False
    return (
        normalized.target_duty_w == P330_TARGET_DUTY_W
        and normalized.tube_side.mass_flow_kg_s == P330_TUBE_MASS_FLOW_KG_S
        and normalized.shell_side.mass_flow_kg_s == P330_SHELL_MASS_FLOW_KG_S
        and normalized.max_tube_side_pressure_drop_pa == P330_TUBE_DP_LIMIT_PA
        and normalized.max_shell_side_pressure_drop_pa == P330_SHELL_DP_LIMIT_PA
    )


def _space_for_pair(pair: ApprovedP330Pair) -> V08DiscreteSpaceAuthority:
    base = load_v08_discrete_space(DEFAULT_V08_DISCRETE_SPACE_PATH)
    step = TubeBaffleLadderStep(
        tube_length_m=pair.tube_length_m,
        baffle_spacing_m=pair.baffle_spacing_m,
        baffle_count=pair.baffle_count,
    )
    payload = {
        "pair_id": pair.pair_id,
        "shell_m": format_engineering_decimal(pair.shell_inside_diameter_m),
        "tube_length_m": format_engineering_decimal(pair.tube_length_m),
        "baffle_count": pair.baffle_count,
        "baffle_spacing_m": format_engineering_decimal(pair.baffle_spacing_m),
        "resolved_baffle_cut": format(pair.resolved_baffle_cut, "f"),
        "physical_tube_count": pair.physical_tube_count,
    }
    return V08DiscreteSpaceAuthority(
        authority_id=AUTHORITY_ID,
        authority_version="r1",
        source_class="AUTHORIZED_PROJECT_DEFINED_DISCRETE_SET",
        approval_status="APPROVED",
        evidence_refs=("V09-02-p330-envelope-domain-r1.json",),
        tube_outer_diameter_m=base.tube_outer_diameter_m,
        tube_wall_thickness_m=base.tube_wall_thickness_m,
        tube_pitch_m=base.tube_pitch_m,
        tube_layout=base.tube_layout,
        tube_pass_counts=(1,),
        shell_inside_diameters_m=(pair.shell_inside_diameter_m,),
        tube_baffle_ladder=(step,),
        baffle_type=base.baffle_type,
        baffle_cut=pair.resolved_baffle_cut,
        construction_family=base.construction_family,
        content_hash=canonical_sha256(payload),
    )


def build_approved_pair_bundle(
    pair: ApprovedP330Pair,
    normalized: NormalizedUserDesignCase,
    handoff: V08SolverHandoffV1,
) -> tuple[V08StructuralGeometryBundle, str] | None:
    """Rebuild one approved pair. Reject a layout whose tube count differs."""
    space = _space_for_pair(pair)
    t168 = build_v08_task168_request(normalized, handoff, space)
    digest = task168_request_hash_digest(t168)
    record, candidate = first_combo(t168)
    layout, _tube_geometry = layout_for_candidate(t168, candidate, record)
    if int(layout.physical_tube_count) != pair.physical_tube_count:
        return None
    patched = replace(candidate, baffle_cut_fraction=pair.resolved_baffle_cut)
    producer, failure, _last = mc._execute_candidate_chain(
        t168,
        patched,
        record,
        include_legacy_task162=False,
        include_legacy_task168_rating_dependencies=False,
        preserve_baffle_orientation_sequence=False,
    )
    if failure is not None or producer is None:
        return None
    produced_layout = getattr(producer, "task021_layout", None)
    produced_count = getattr(produced_layout, "physical_tube_count", None)
    if produced_count is None or int(produced_count) != pair.physical_tube_count:
        return None
    geom_hash = _geometry_projection_hash(
        shell_inside_diameter_m=str(record.shell_inside_diameter_m),
        tube_length_m=format_engineering_decimal(patched.tube_length_m),
        baffle_spacing_m=format_engineering_decimal(patched.baffle_spacing_m),
        tube_pass_count=int(patched.tube_pass_count),
        physical_tube_count=int(produced_count),
    )
    bundle = V08StructuralGeometryBundle(
        candidate=patched,
        shell_record=record,
        bundle=producer,
        task168_request_hash_digest=digest,
    )
    return bundle, geom_hash


def official_paired_enumeration(
    normalized: NormalizedUserDesignCase,
    handoff: V08SolverHandoffV1,
) -> tuple[str, str, tuple[V08StructuralGeometryBundle, ...], dict[str, str]] | None:
    """Return every rebuilt approved pair for the verified P330 basis.

    Each pair stays intact. Shells and lengths are not crossed into a new
    combination, and a pair whose rebuilt tube count does not match is omitted.
    """
    if not verified_p330_basis(normalized):
        return None
    bundles: list[V08StructuralGeometryBundle] = []
    geometry_by_id: dict[str, str] = {}
    rated_ids: list[str] = []
    digests: list[str] = []
    for pair in APPROVED_P330_PAIRS:
        built = build_approved_pair_bundle(pair, normalized, handoff)
        if built is None:
            continue
        bundle, geom_hash = built
        bundles.append(bundle)
        geometry_by_id[bundle.candidate.candidate_id] = geom_hash
        rated_ids.append(pair.pair_id)
        digests.append(bundle.task168_request_hash_digest)
    return (
        canonical_sha256(
            {
                "authority_id": AUTHORITY_ID,
                "rated_pair_ids": rated_ids,
                "admitted_pair_ids": admitted_pair_ids(),
            }
        ),
        canonical_sha256({"task168_request_hash_digests": digests}),
        tuple(bundles),
        geometry_by_id,
    )


def catalog_public_record() -> dict[str, Any]:
    return {
        "authority_id": AUTHORITY_ID,
        "pair_count": len(APPROVED_P330_PAIRS),
        "pairs_are_not_a_cartesian_product": pair_catalog_is_not_a_product(),
        "pairs": [
            {
                "pair_id": pair.pair_id,
                "shell_inside_diameter_m": format_engineering_decimal(pair.shell_inside_diameter_m),
                "tube_length_m": format_engineering_decimal(pair.tube_length_m),
                "baffle_count": pair.baffle_count,
                "baffle_spacing_m": format_engineering_decimal(pair.baffle_spacing_m),
                "resolved_baffle_cut": format(pair.resolved_baffle_cut, "f"),
                "physical_tube_count": pair.physical_tube_count,
                "tube_pass_count": 1,
            }
            for pair in APPROVED_P330_PAIRS
        ],
    }
