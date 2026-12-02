"""V09-02 straight-tube even multi-pass tube-side geometry contract (opt-in)."""

from __future__ import annotations

from decimal import Decimal

# Keep marker local to tube_side to avoid manufacturable_candidates import cycle.
V09_02_STRAIGHT_TUBE_EVEN_MULTIPASS_TUBE_SIDE_R1 = (
    "V09_02_STRAIGHT_TUBE_EVEN_MULTIPASS_TUBE_SIDE_R1"
)

# Distinct parallel vs physical tube counts; see V09 discrete-space binding reviews.
V09_MULTIPASS_CONTRACT_SCHEMA = "v09.02.straight-tube-even-multipass.tube-side-geometry.v1"


def multipass_opted_in_task025(task025_result: object) -> bool:
    provenance = getattr(task025_result, "provenance", None)
    if provenance is None:
        return False
    refs = getattr(provenance, "input_evidence_refs", ())
    if type(refs) is not tuple:
        return False
    return V09_02_STRAIGHT_TUBE_EVEN_MULTIPASS_TUBE_SIDE_R1 in refs


def multipass_opted_in(evidence_refs: tuple[str, ...] | None) -> bool:
    if evidence_refs is None:
        return False
    return V09_02_STRAIGHT_TUBE_EVEN_MULTIPASS_TUBE_SIDE_R1 in evidence_refs


def parallel_tube_count(*, physical_tube_count: int, tube_pass_count: int) -> int:
    if tube_pass_count < 1:
        raise ValueError("tube_pass_count must be positive")
    if physical_tube_count < 1:
        raise ValueError("physical_tube_count must be positive")
    if physical_tube_count % tube_pass_count != 0:
        raise ValueError("physical_tube_count must be divisible by tube_pass_count")
    return physical_tube_count // tube_pass_count


def expected_length_binding(
    *,
    single_tube_length_m: Decimal,
    tube_pass_count: int,
) -> tuple[Decimal, Decimal]:
    """Return (internal_flow_length_m, heat_transfer_length_m) for equal pass splits."""
    if tube_pass_count < 1:
        raise ValueError("tube_pass_count must be positive")
    heat_length = single_tube_length_m
    flow_length = single_tube_length_m * Decimal(tube_pass_count)
    return flow_length, heat_length


__all__ = (
    "V09_02_STRAIGHT_TUBE_EVEN_MULTIPASS_TUBE_SIDE_R1",
    "V09_MULTIPASS_CONTRACT_SCHEMA",
    "expected_length_binding",
    "multipass_opted_in",
    "multipass_opted_in_task025",
    "parallel_tube_count",
)
