"""V09-02 fixed geometry rating — compatibility re-exports (no Task168 path)."""

from prototypes.v09_thermal_rating.v09_02_fixed_geometry_direct_binding_v1 import (
    FixedGeometryBindingOutcome,
    GeometryIdentityReport,
    bind_v09_02_fixed_geometry_direct,
    build_v09_02_iec_exact_bindings,
    load_iec_fixed_geometry_spec,
)

V09_02_IEC_PLACEMENT_ENVELOPE_AUTHORITY = "DEPRECATED_NO_STRUCTURAL_ENVELOPE_SCAN"
V09_02_IEC_TASK174_PRESSURE_ATM_GUARD_RELAXATION_R1 = (
    "REVOKED_V09_02_FIXED_GEOMETRY_DIRECT_R2"
)

__all__ = [
    "FixedGeometryBindingOutcome",
    "GeometryIdentityReport",
    "V09_02_IEC_PLACEMENT_ENVELOPE_AUTHORITY",
    "V09_02_IEC_TASK174_PRESSURE_ATM_GUARD_RELAXATION_R1",
    "bind_v09_02_fixed_geometry_direct",
    "build_v09_02_iec_exact_bindings",
    "load_iec_fixed_geometry_spec",
]