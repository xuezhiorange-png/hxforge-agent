"""V09 kernel — true Q coupling residual (no q←q_model overwrite)."""

from __future__ import annotations

from decimal import Decimal

import pytest

from hexagent.engineering_compute.constants import OFFICIAL_RATING_ENGINE_KEY
from hexagent.engineering_compute.prototype_adapter import rate_candidate_for_official_engine
from hexagent.properties.coolprop_provider import CoolPropProvider
from prototypes.v08_thermal_rating.axial_rating_engine_v1 import (
    build_candidate_rating_bindings,
    enumerate_structural_bundles,
    load_case_bindings,
)
from prototypes.v08_thermal_rating.case_identity_v08 import FIXTURE_250


@pytest.mark.coolprop
def test_converged_kernel_reports_true_thermal_residual() -> None:
    provider = CoolPropProvider()
    normalized, handoff, _ = load_case_bindings(FIXTURE_250, provider=provider)
    space_hash, t168_digest, bundles, geom = enumerate_structural_bundles(
        normalized, handoff, max_valid=4
    )
    bindings = None
    for bundle in bundles:
        candidate_bindings = build_candidate_rating_bindings(
            bundle,
            space_hash=space_hash,
            t168_digest=t168_digest,
            normalized=normalized,
            handoff=handoff,
            provider=provider,
            geometry_projection_hash=geom[bundle.candidate.candidate_id],
        )
        if candidate_bindings is not None:
            bindings = candidate_bindings
            break
    assert bindings is not None
    thermal = rate_candidate_for_official_engine(
        bindings,
        normalized,
        provider=provider,
        rating_engine=OFFICIAL_RATING_ENGINE_KEY,
    )
    assert thermal.converged
    assert thermal.property_iteration_residual_w is not None
    residual = Decimal(thermal.property_iteration_residual_w)
    assert thermal.provenance.get("q_model_w")
    q = Decimal(thermal.q_w or "0")
    q_model = Decimal(thermal.provenance["q_model_w"])
    assert abs(abs(q - q_model) - residual) <= Decimal("1e-6")
    assert residual <= Decimal("0.02")
    assert residual > Decimal("0")
