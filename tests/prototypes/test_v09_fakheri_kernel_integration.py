"""Official V09 Fakheri rating path smoke (does not alter R0-V08 replay defaults)."""

from __future__ import annotations

from hexagent.engineering_compute.constants import OFFICIAL_RATING_ENGINE_KEY
from prototypes.v08_thermal_rating.case_identity_v08 import FIXTURE_250
from prototypes.v08_thermal_rating.v08_kernel_engineering_report_v1 import (
    run_kernel_case_engineering_matrix,
)
from prototypes.v09_thermal_rating.v09_independent_engineering_rating_kernel_v1 import (
    KERNEL_AUTHORITY_ID as V09_KERNEL_AUTHORITY_ID,
)


def test_250kw_v09_matrix_runs_with_fakheri_authority() -> None:
    rep = run_kernel_case_engineering_matrix(
        FIXTURE_250,
        max_candidates=6,
        rating_engine=OFFICIAL_RATING_ENGINE_KEY,
    )
    assert len(rep.rows) >= 1
    assert any(r.thermal_authority_id == V09_KERNEL_AUTHORITY_ID for r in rep.rows)
    assert all("TASK173" not in (r.thermal_authority_id or "") for r in rep.rows)
