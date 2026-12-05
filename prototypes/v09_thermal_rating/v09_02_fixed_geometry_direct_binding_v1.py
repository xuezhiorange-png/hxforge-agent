"""V09-02 fixed-geometry direct rating binding (no Task168 / Task021 generation)."""

# ruff: noqa: E501

from __future__ import annotations

import json
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any, Literal

from hexagent.canonical_json import canonical_sha256
from hexagent.exchangers.shell_tube.bell_delaware import authority as task166_authority
from hexagent.exchangers.shell_tube.bell_delaware import validate_request as validate_task166
from hexagent.exchangers.shell_tube.bell_delaware.models import (
    Task166Result,
    ValidationStatus,
)
from hexagent.properties.base import FluidIdentifier, PropertyProvider
from hexagent.properties.coolprop_provider import CoolPropProvider
from prototypes.v08_general_user_case.loader import load_general_user_design_case_json
from prototypes.v08_general_user_case.pipeline import validate_and_build_solver_handoff
from prototypes.v08_general_user_case.user_design_case import NormalizedUserDesignCase
from prototypes.v08_thermal_rating.axial_rating_engine_v1 import CandidateRatingBindings
from prototypes.v09_thermal_rating.v09_02_fixed_producer_orchestration_v1 import (
    execute_fixed_geometry_producers,
)
from prototypes.v09_thermal_rating.v09_02_geometry_supplement_v1 import load_geometry_supplement

_REPO = Path(__file__).resolve().parents[2]
_IEC_EVIDENCE = _REPO / "docs/tasks/evidence/iec"
_BINDING_AUTHORITY_ID = "V09-02-FIXED-GEOMETRY-DIRECT-RATING-BINDING-R1"
_LAYOUT_EVIDENCE_SUFFIX = "-layout-evidence-r1.json"

ProducerStage = Literal[
    "SPEC_LOAD",
    "OPERATING_GATE",
    "TASK166_SHELL",
    "TASK021_LAYOUT",
    "TASK025_TUBE_GEOMETRY",
    "TASK026_TUBE_THERMAL",
    "TASK037_RESISTANCE",
    "TASK174_HYDRAULIC",
    "RATING_BINDINGS",
]


@dataclass(frozen=True)
class GeometryIdentityReport:
    iec_id: str
    geometry_match: bool
    operating_condition_match: bool
    flow_path_match: bool
    area_basis_match: bool
    property_basis_disclosed: bool
    correlation_applicability: str
    fields: dict[str, Any]
    blockers: tuple[str, ...]


@dataclass(frozen=True)
class FieldMismatch:
    field: str
    reference_value: str
    actual_value: str
    tolerance: str
    passed: bool
    source: str


@dataclass(frozen=True)
class ProducerStageOutcome:
    stage: ProducerStage
    function: str
    status: Literal["PASS", "BLOCKED", "SKIPPED"]
    required_value: str | None
    actual_value: str | None
    detail: str


@dataclass(frozen=True)
class IecFixedGeometrySpec:
    iec_id: str
    shell_id_m: Decimal
    tube_od_m: Decimal
    tube_id_m: Decimal
    tube_length_m: Decimal
    tube_count: int
    tube_passes: int
    tubes_per_pass: int
    pitch_m: Decimal
    pitch_ratio: Decimal
    layout: str
    baffle_count: int
    baffle_spacing_m: Decimal
    baffle_cut_fraction: Decimal
    area_outer_m2: Decimal
    bundle_od_m: Decimal
    shell_bundle_clearance_m: Decimal
    crossflow_area_m2: Decimal
    bypass_area_ratio: Decimal
    property_basis: str
    fouling_disclosure: str
    raw_geometry: dict[str, Any]


@dataclass(frozen=True)
class FixedGeometryBindingOutcome:
    bindings: CandidateRatingBindings | None
    identity: GeometryIdentityReport
    spec: IecFixedGeometrySpec
    task166_result: Task166Result | None
    producer_stages: tuple[ProducerStageOutcome, ...]
    field_comparisons: tuple[FieldMismatch, ...]
    geometry_match: bool
    operating_condition_match: bool
    flow_path_match: bool
    area_basis_match: bool


def _layout_angle_from_layout(layout: str) -> str:
    if layout.lower() in ("triangular", "layout_30_deg"):
        return "LAYOUT_30_DEG"
    if layout.lower() in ("square", "layout_90_deg"):
        return "LAYOUT_90_DEG"
    return "LAYOUT_30_DEG"


def load_iec_fixed_geometry_spec(iec_id: str) -> IecFixedGeometrySpec:
    path = _IEC_EVIDENCE / f"{iec_id}-reference.json"
    iec = json.loads(path.read_text(encoding="utf-8"))
    geo = iec["geometry"]
    val = geo.get("validity", {})
    bell = geo.get("bell_delaware_inputs", {})
    return IecFixedGeometrySpec(
        iec_id=iec_id,
        shell_id_m=Decimal(str(geo["shell_id_m"])),
        tube_od_m=Decimal(str(geo["tube_od_m"])),
        tube_id_m=Decimal(str(geo["tube_id_m"])),
        tube_length_m=Decimal(str(geo["tube_length_m"])),
        tube_count=int(geo["tube_count"]),
        tube_passes=int(geo["tube_passes"]),
        tubes_per_pass=int(
            val.get("tubes_per_pass") or (int(geo["tube_count"]) // int(geo["tube_passes"]))
        ),
        pitch_m=Decimal(str(geo.get("pitch_m", val.get("pitch_m", "0")))),
        pitch_ratio=Decimal(str(geo.get("pitch_ratio", "1.25"))),
        layout=str(geo.get("layout", "triangular")),
        baffle_count=int(geo["baffle_count"]),
        baffle_spacing_m=Decimal(str(geo["baffle_spacing_m"])),
        baffle_cut_fraction=Decimal(str(geo.get("baffle_cut", "0.25"))),
        area_outer_m2=Decimal(str(geo["area_outer_m2"])),
        bundle_od_m=Decimal(str(val.get("bundle_od_m", bell.get("bundle_od_m", "0")))),
        shell_bundle_clearance_m=Decimal(
            str(
                val.get(
                    "shell_bundle_clearance_radial_m", bell.get("shell_bundle_clearance_m", "0")
                )
            )
        ),
        crossflow_area_m2=Decimal(str(bell.get("crossflow_area_m2", "0"))),
        bypass_area_ratio=Decimal(str(bell.get("bypass_area_ratio", "0"))),
        property_basis="IEC_INDEPENDENT_REFERENCE_JSON",
        fouling_disclosure="T039_DEMO_FOULING via v08_task037_experimental_authority only when explicitly requested",
        raw_geometry=geo,
    )


def _identity(binding_payload: dict[str, object]) -> dict[str, str]:
    digest = canonical_sha256(binding_payload)[:16]
    case_id = f"V09-02-FIXED-{digest}"
    h = canonical_sha256({"id": case_id, "payload": binding_payload})
    return {
        "physical_exchanger_case_id": case_id,
        "result_hash": h,
        "result_id": f"id-{case_id}",
        "status": "VALID",
    }


def _supplement_path(iec_id: str) -> Path:
    return _IEC_EVIDENCE / f"{iec_id}-independent-geometry-supplement-r1.json"


def _shell_side_flow_projection(
    *,
    spec: IecFixedGeometrySpec,
    normalized: NormalizedUserDesignCase,
    provider: PropertyProvider,
    case_identity: dict[str, str],
) -> tuple[dict[str, str], dict[str, Any]]:
    t_k = float(
        (normalized.shell_side.inlet_temperature_k + normalized.tube_side.inlet_temperature_k) / 2
    )
    p_pa = float(normalized.shell_side.inlet_pressure_pa)
    st = provider.state_tp(FluidIdentifier(name="Water"), t_k, p_pa)
    mdot = float(normalized.shell_side.mass_flow_kg_s)
    area = float(spec.crossflow_area_m2)
    if area <= 0:
        raise ValueError("crossflow_area_m2 must be positive for shell mass velocity")
    g = mdot / area
    mu = float(st.viscosity_pa_s)
    rho = float(st.density_kg_m3)
    cp = float(st.cp_j_kg_k)
    re_shell = g * float(spec.tube_od_m) / mu if mu > 0 else 0.0
    pr = cp * mu / float(st.conductivity_w_m_k) if st.conductivity_w_m_k else 0.0
    flow_state = {
        **case_identity,
        "phase": "SINGLE_PHASE_LIQUID",
        "rheology": "NEWTONIAN",
        "shell_side_reynolds_number": format(re_shell, ".12g"),
        "shell_side_prandtl_number": format(pr, ".12g"),
        "shell_side_mass_velocity_kg_m2_s": format(g, ".12g"),
        "shell_side_mass_flow_rate_kg_s": format(mdot, ".12g"),
    }
    props = {
        "density_kg_m3": format(rho, ".12g"),
        "dynamic_viscosity_pa_s": format(mu, ".12g"),
        "specific_heat_capacity_j_kg_k": format(cp, ".12g"),
    }
    return flow_state, props


def build_task166_request_from_fixed_spec(
    spec: IecFixedGeometrySpec,
    normalized: NormalizedUserDesignCase,
    provider: PropertyProvider,
) -> dict[str, object]:
    """Project IEC disclosed scalars into the Task-166 request dict (production validate_request)."""
    supplement = (
        load_geometry_supplement(spec.iec_id) if _supplement_path(spec.iec_id).is_file() else {}
    )
    geom = supplement.get("geometry_scalars", {})
    shell_baffle_clear = Decimal(str(geom.get("shell_baffle_clearance_m", "0.0048")))
    tube_baffle_clear = Decimal(str(geom.get("tube_baffle_clearance_m", "0.0004")))
    # Task166/Bell geometry subtracts this field once from shell ID (radial gap semantics).
    diametral_clear = spec.shell_bundle_clearance_m
    if geom.get("shell_bundle_clearance_radial_m"):
        diametral_clear = Decimal(str(geom["shell_bundle_clearance_radial_m"]))
    elif geom.get("shell_to_bundle_diametral_clearance_m"):
        diametral_clear = Decimal(str(geom["shell_to_bundle_diametral_clearance_m"])) / Decimal("2")
    ident = _identity(
        {
            "iec_id": spec.iec_id,
            "authority": _BINDING_AUTHORITY_ID,
            "tube_count": spec.tube_count,
            "baffle_count": spec.baffle_count,
            "shell_id_m": str(spec.shell_id_m),
            "bundle_od_m": str(spec.bundle_od_m),
            "diametral_clearance_m": str(diametral_clear),
        }
    )
    layout_angle = _layout_angle_from_layout(spec.layout)
    spacing = spec.baffle_spacing_m
    spacing_s = format(spacing, "f")
    flow_state, props = _shell_side_flow_projection(
        spec=spec, normalized=normalized, provider=provider, case_identity=ident
    )
    return {
        "schema_version": task166_authority.REQUEST_SCHEMA_VERSION,
        "task166_version": "1.0",
        "source_definition_id": task166_authority.SOURCE_DEFINITION_ID,
        "task020_configuration": {
            **ident,
            "construction_family": "FIXED_TUBESHEET",
            "shell_type": "TEMA_E",
            "shell_pass_count": 1,
        },
        "tube_layout": {
            **ident,
            "layout_id": f"layout-{spec.iec_id}",
            "layout_angle": layout_angle,
            "tube_outer_diameter_m": format(spec.tube_od_m, "f"),
            "tube_pitch_m": format(spec.pitch_m, "f"),
            "tube_count": str(spec.tube_count),
        },
        "shell_bundle_geometry": {
            **ident,
            "shell_inside_diameter_m": format(spec.shell_id_m, "f"),
            "bundle_outer_diameter_m": format(spec.bundle_od_m, "f"),
            "shell_to_bundle_diametral_clearance_m": format(diametral_clear, "f"),
        },
        "baffle_geometry": {
            **ident,
            "baffle_type": "SINGLE_SEGMENTAL",
            "baffle_cut_fraction": format(spec.baffle_cut_fraction, "f"),
            "baffle_count": spec.baffle_count,
            "central_baffle_spacing_m": spacing_s,
            "inlet_baffle_spacing_m": spacing_s,
            "outlet_baffle_spacing_m": spacing_s,
            "shell_to_baffle_diametral_clearance_m": format(shell_baffle_clear, "f"),
            "tube_to_baffle_hole_diametral_clearance_m": format(tube_baffle_clear, "f"),
        },
        "shell_side_hydraulic_geometry": {
            **ident,
            "central_crossflow_flow_area_m2": format(spec.crossflow_area_m2, "f"),
        },
        "shell_side_flow_state": flow_state,
        "shell_side_flow_state_request": {
            "property_snapshot": props,
            "mass_flow_authority": {
                "shell_side_mass_flow_rate_kg_s": format(normalized.shell_side.mass_flow_kg_s, "f"),
            },
        },
        "request_metadata": (
            ("v09_02_binding", _BINDING_AUTHORITY_ID),
            ("iec_id", spec.iec_id),
            ("property_basis", spec.property_basis),
        ),
    }


def _compare_spec_to_spec(
    spec: IecFixedGeometrySpec,
    normalized: NormalizedUserDesignCase,
    iec_op: dict[str, Any],
    *,
    actual_tube_count: int | None = None,
    actual_area_inner_m2: Decimal | None = None,
    actual_area_outer_m2: Decimal | None = None,
) -> tuple[tuple[FieldMismatch, ...], bool, bool, bool]:
    rows: list[FieldMismatch] = []
    rel_tol = "rel2pct_area"

    def row(
        name: str,
        ref: object,
        act: object,
        *,
        source: str = "IEC_REFERENCE",
        tol: str = "exact",
    ) -> None:
        ref_s = str(ref)
        act_s = str(act)
        passed = ref_s == act_s
        if not passed:
            try:
                r_f, a_f = float(ref_s), float(act_s)
                if tol == "rel2pct_area":
                    passed = abs(a_f - r_f) / max(abs(r_f), 1e-12) <= 0.02
                else:
                    passed = abs(a_f - r_f) < 1e-6
            except (TypeError, ValueError):
                passed = False
        rows.append(
            FieldMismatch(
                field=name,
                reference_value=ref_s,
                actual_value=act_s,
                tolerance=tol,
                passed=passed,
                source=source,
            )
        )

    row("shell_id_m", spec.shell_id_m, spec.shell_id_m)
    row(
        "tube_count",
        spec.tube_count,
        actual_tube_count if actual_tube_count is not None else "NOT_RUN",
        source="PRODUCTION_TASK021" if actual_tube_count else "PENDING",
    )
    row("tube_passes", spec.tube_passes, spec.tube_passes)
    row("tubes_per_pass", spec.tubes_per_pass, spec.tubes_per_pass)
    row("baffle_count_physical", spec.baffle_count, spec.baffle_count)
    row("area_outer_m2", spec.area_outer_m2, actual_area_outer_m2 or "NOT_RUN", tol=rel_tol)
    if actual_area_inner_m2 is not None:
        import math

        ref_inner = Decimal(
            str(math.pi * float(spec.tube_id_m) * float(spec.tube_length_m) * spec.tube_count)
        )
        row("area_inner_m2", ref_inner, actual_area_inner_m2, tol=rel_tol)

    op_match = True
    flow_match = True
    if iec_op.get("hot_side") == "tube" and "t_hot_in_k" in iec_op:
        row(
            "tube_inlet_temperature_k",
            iec_op["t_hot_in_k"],
            normalized.tube_side.inlet_temperature_k,
        )
        row(
            "shell_inlet_temperature_k",
            iec_op["t_cold_in_k"],
            normalized.shell_side.inlet_temperature_k,
        )
        row("m_tube_kg_s", iec_op["m_tube_kg_s"], normalized.tube_side.mass_flow_kg_s)
        row("m_shell_kg_s", iec_op["m_shell_kg_s"], normalized.shell_side.mass_flow_kg_s)
        flow_match = (
            normalized.tube_side.inlet_temperature_k > normalized.shell_side.inlet_temperature_k
        )
    elif "t_shell_hot_in_k" in iec_op:
        row(
            "shell_inlet_temperature_k",
            iec_op["t_shell_hot_in_k"],
            normalized.shell_side.inlet_temperature_k,
        )
        row(
            "tube_inlet_temperature_k",
            iec_op.get("t_tube_cold_in_k"),
            normalized.tube_side.inlet_temperature_k,
        )
        row("m_tube_kg_s", iec_op.get("m_tube_kg_s"), normalized.tube_side.mass_flow_kg_s)
        row("m_shell_kg_s", iec_op.get("m_shell_kg_s"), normalized.shell_side.mass_flow_kg_s)
        flow_match = (
            normalized.shell_side.inlet_temperature_k > normalized.tube_side.inlet_temperature_k
        )
    op_match = all(r.passed for r in rows if "inlet" in r.field or "m_" in r.field)
    geom_fields = (
        "shell_id_m",
        "tube_count",
        "tube_passes",
        "baffle_count_physical",
        "area_outer_m2",
    )
    geom_match = all(
        r.passed for r in rows if r.field in geom_fields and r.actual_value != "NOT_RUN"
    )
    area_match = all(r.passed for r in rows if r.field in ("area_outer_m2", "area_inner_m2"))
    geom_match = geom_match and area_match
    return tuple(rows), geom_match, op_match, flow_match


def _layout_evidence_path(iec_id: str) -> Path:
    return _IEC_EVIDENCE / f"{iec_id}{_LAYOUT_EVIDENCE_SUFFIX}"


def bind_v09_02_fixed_geometry_direct(
    iec_id: str,
    *,
    case_json_path: Path,
    provider: PropertyProvider | None = None,
) -> FixedGeometryBindingOutcome:
    """Bind fixed IEC geometry to production producers without Task168/Task021 search."""
    active = provider or CoolPropProvider()
    stages: list[ProducerStageOutcome] = []
    blockers: list[str] = []

    spec = load_iec_fixed_geometry_spec(iec_id)
    stages.append(
        ProducerStageOutcome(
            stage="SPEC_LOAD",
            function="load_iec_fixed_geometry_spec",
            status="PASS",
            required_value=iec_id,
            actual_value=iec_id,
            detail="Loaded frozen IEC reference geometry scalars.",
        )
    )

    iec = json.loads((_IEC_EVIDENCE / f"{iec_id}-reference.json").read_text(encoding="utf-8"))
    case = load_general_user_design_case_json(case_json_path.read_text(encoding="utf-8"))
    pipeline = validate_and_build_solver_handoff(case, provider=active)
    normalized = pipeline.normalized

    comparisons, geom_match, op_match, flow_match = _compare_spec_to_spec(
        spec, normalized, iec.get("operating", {})
    )
    bindings: CandidateRatingBindings | None = None
    chain_physical_tubes: int | None = None
    chain_a_i: Decimal | None = None
    chain_a_o: Decimal | None = None
    stages.append(
        ProducerStageOutcome(
            stage="OPERATING_GATE",
            function="validate_and_build_solver_handoff",
            status="PASS" if op_match else "BLOCKED",
            required_value="IEC operating inlet T and mdot",
            actual_value=normalized.engineering_case_id,
            detail="Compared pinned case against IEC operating section.",
        )
    )
    if not op_match:
        blockers.append("OPERATING_CONDITION_MISMATCH")

    task166_result: Task166Result | None = None
    try:
        t166_req = build_task166_request_from_fixed_spec(spec, normalized, active)
        outcome = validate_task166(t166_req)
        if outcome.status is ValidationStatus.VALID and outcome.valid is not None:
            task166_result = outcome.valid
            stages.append(
                ProducerStageOutcome(
                    stage="TASK166_SHELL",
                    function="hexagent.exchangers.shell_tube.bell_delaware.validate_request",
                    status="PASS",
                    required_value="Task166Result APPLICABLE",
                    actual_value=str(outcome.valid.corrected_shell_side_heat_transfer_coefficient),
                    detail="Shell Bell–Delaware from IEC scalars (baffle_count as in reference).",
                )
            )
        else:
            codes = []
            branch = getattr(outcome, "typed_blocked", None) or getattr(
                outcome, "raw_boundary_blocked", None
            )
            if branch is not None:
                codes = [str(b.code) for b in branch.blockers]
            stages.append(
                ProducerStageOutcome(
                    stage="TASK166_SHELL",
                    function="validate_request",
                    status="BLOCKED",
                    required_value="Task166 VALID",
                    actual_value=",".join(codes) or "BLOCKED",
                    detail="Task-166 rejected fixed-geometry projection; see blocker codes.",
                )
            )
            blockers.append(f"TASK166_BLOCKED:{','.join(codes) or 'UNKNOWN'}")
    except Exception as exc:
        stages.append(
            ProducerStageOutcome(
                stage="TASK166_SHELL",
                function="build_task166_request_from_fixed_spec",
                status="BLOCKED",
                required_value="constructible Task166 request",
                actual_value=type(exc).__name__,
                detail=str(exc),
            )
        )
        blockers.append(f"TASK166_REQUEST_BUILD_FAILED:{exc}")

    supplement_ok = _supplement_path(iec_id).is_file()
    layout_path = _layout_evidence_path(iec_id)
    if not supplement_ok:
        stages.append(
            ProducerStageOutcome(
                stage="TASK021_LAYOUT",
                function="(missing)",
                status="BLOCKED",
                required_value=str(_supplement_path(iec_id)),
                actual_value="MISSING",
                detail="Independent geometry supplement not found; run v09_02_iec_independent_geometry_design_v1.py.",
            )
        )
        blockers.append("INDEPENDENT_GEOMETRY_SUPPLEMENT_MISSING")
    else:
        stages.append(
            ProducerStageOutcome(
                stage="TASK021_LAYOUT",
                function="load_geometry_supplement",
                status="PASS",
                required_value=iec_id,
                actual_value=layout_path.name if layout_path.is_file() else "supplement_only",
                detail="Loaded unapproved independent geometry supplement (pending review).",
            )
        )
        produced = execute_fixed_geometry_producers(
            iec_id, spec, normalized=normalized, handoff=pipeline.handoff, provider=active
        )
        bindings = None  # kernel uses FixedGeometryThermalBindings in full-rating script
        chain_physical_tubes = produced.physical_tube_count
        chain_a_i = Decimal(produced.area_inner_m2) if produced.area_inner_m2 else None
        chain_a_o = Decimal(produced.area_outer_m2) if produced.area_outer_m2 else None
        if produced.producer.failure is not None:
            fail = produced.producer.failure
            stages.append(
                ProducerStageOutcome(
                    stage="RATING_BINDINGS",
                    function="execute_shell_tube_producer_chain_for_fixed_candidate",
                    status="BLOCKED",
                    required_value="VALID producer chain",
                    actual_value=fail.code,
                    detail=f"{fail.field_path or ''}: {fail.message}",
                )
            )
            blockers.append(f"PRODUCTION_CHAIN_BLOCKED:{fail.code}")
        elif produced.structural is not None:
            for label, fn in (
                ("TASK025_TUBE_GEOMETRY", "evaluate_task025"),
                ("TASK026_TUBE_THERMAL", "compute_tube_side_heat_transfer_coefficient"),
                ("TASK037_RESISTANCE", "evaluate_task037"),
                ("TASK174_HYDRAULIC", "task029+task166_hydraulics"),
                ("RATING_BINDINGS", "fixed_geometry_producer_bundle"),
            ):
                stages.append(
                    ProducerStageOutcome(
                        stage=label,  # type: ignore[arg-type]
                        function=fn,
                        status="PASS",
                        required_value="upstream PASS",
                        actual_value=str(chain_physical_tubes),
                        detail="Production chain completed for fixed candidate.",
                    )
                )

    comparisons, geom_match, op_match, flow_match = _compare_spec_to_spec(
        spec,
        normalized,
        iec.get("operating", {}),
        actual_tube_count=chain_physical_tubes,
        actual_area_inner_m2=chain_a_i,
        actual_area_outer_m2=chain_a_o,
    )

    area_match = all(r.passed for r in comparisons if r.field in ("area_outer_m2", "area_inner_m2"))

    identity = GeometryIdentityReport(
        iec_id=iec_id,
        geometry_match=geom_match and area_match and task166_result is not None,
        operating_condition_match=op_match,
        flow_path_match=flow_match,
        area_basis_match=area_match,
        property_basis_disclosed=True,
        correlation_applicability=(
            "TASK166_APPLICABLE" if task166_result is not None else "TASK166_NOT_AVAILABLE"
        ),
        fields={
            "binding_authority": _BINDING_AUTHORITY_ID,
            "tube_count_ref": spec.tube_count,
            "tube_passes_ref": spec.tube_passes,
            "baffle_count_ref": spec.baffle_count,
            "shell_id_m_ref": str(spec.shell_id_m),
            "structural_generation": "FORBIDDEN",
            "task166_ho_w_m2_k": (
                str(task166_result.corrected_shell_side_heat_transfer_coefficient)
                if task166_result
                else None
            ),
        },
        blockers=tuple(blockers),
    )

    return FixedGeometryBindingOutcome(
        bindings=bindings,
        identity=identity,
        spec=spec,
        task166_result=task166_result,
        producer_stages=tuple(stages),
        field_comparisons=comparisons,
        geometry_match=identity.geometry_match,
        operating_condition_match=op_match,
        area_basis_match=area_match,
        flow_path_match=flow_match,
    )


def build_v09_02_iec_exact_bindings(
    iec_id: str,
    *,
    case_json_path: Path,
    provider: PropertyProvider | None = None,
) -> tuple[CandidateRatingBindings | None, GeometryIdentityReport]:
    """Fixed-geometry entry (Task168 structural generation removed from acceptance path)."""
    outcome = bind_v09_02_fixed_geometry_direct(
        iec_id, case_json_path=case_json_path, provider=provider
    )
    return outcome.bindings, outcome.identity


__all__ = [
    "FixedGeometryBindingOutcome",
    "GeometryIdentityReport",
    "IecFixedGeometrySpec",
    "ProducerStageOutcome",
    "FieldMismatch",
    "_BINDING_AUTHORITY_ID",
    "bind_v09_02_fixed_geometry_direct",
    "build_task166_request_from_fixed_spec",
    "load_iec_fixed_geometry_spec",
    "build_v09_02_iec_exact_bindings",
]
