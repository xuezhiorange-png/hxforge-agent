"""V08 experimental user-trial web server (local only)."""

# ruff: noqa: E501

from __future__ import annotations

import json
import time
from collections.abc import Generator
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, model_validator

from hexagent.engineering_compute.constants import (
    EXPERIMENTAL_PRESCREEN_ENGINE_KEY,
    OFFICIAL_RATING_ENGINE_KEY,
    V08_LEGACY_RATING_ENGINE_KEY,
)
from hexagent.engineering_compute.experimental import run_experimental_prescreen_compute
from hexagent.engineering_compute.input_protocol import (
    DEFAULT_MAX_CANDIDATES,
    MAX_MAX_CANDIDATES,
    MIN_MAX_CANDIDATES,
    parse_case_json_for_errors,
    resolve_case_json,
    validate_rating_engine,
)
from hexagent.engineering_compute.models import OfficialComputeConfig, OfficialComputeRequest
from hexagent.engineering_compute.service import (
    official_result_to_legacy_kernel_web_view,
    run_official_engineering_compute,
)
from hexagent.properties.coolprop_provider import CoolPropProvider
from prototypes.v08_thermal_rating.v08_05_qualified_top_n_engineering_report import (
    render_v08_05_markdown,
    run_v08_05_qualified_selection,
)
from prototypes.v08_thermal_rating.v08_autonomous_design_tool import (
    render_design_report_markdown,
)
from prototypes.v08_thermal_rating.v08_kernel_design_chain_bridge import OFFICIAL_RATING_ENGINE
from prototypes.v08_thermal_rating.web.case_builder import preset_fields
from prototypes.v08_thermal_rating.web.svg_diagrams import diagrams_for_report

STATIC = Path(__file__).resolve().parent / "static"
app = FastAPI(title="HXForge V08 Experimental Design", version="0.1.0")
_PROVIDER = CoolPropProvider()


class DesignForm(BaseModel):
    case_json: str | None = Field(
        default=None,
        description=(
            "Optional authoritative case JSON (hxforge.general-user-design-case.v1). "
            "When set, bypasses web form serialization for official compute parity."
        ),
    )
    engineering_case_id: str = "WEB_USER_CASE"
    tube_fluid: str = "PURE_ORDINARY_WATER"
    shell_fluid: str = "PURE_ORDINARY_WATER"
    tube_inlet_temperature_k: str | None = None
    shell_inlet_temperature_k: str | None = None
    tube_inlet_pressure_pa: str = "101325"
    shell_inlet_pressure_pa: str = "101325"
    tube_mass_flow_kg_s: str | None = None
    shell_mass_flow_kg_s: str | None = None
    target_duty_kw: str | None = None
    max_tube_side_pressure_drop_pa: str | None = None
    max_shell_side_pressure_drop_pa: str | None = None
    max_shell_inside_diameter_m: str | None = None
    max_tube_length_m: str | None = None
    design_envelope_provenance_note: str | None = Field(
        default=None,
        description="Optional design_envelope.provenance_note when building case JSON from form.",
    )
    notes: str = ""
    max_candidates: int = Field(
        default=DEFAULT_MAX_CANDIDATES, ge=MIN_MAX_CANDIDATES, le=MAX_MAX_CANDIDATES
    )
    run_mdot_verification: bool = True
    rating_engine: str = Field(
        default=OFFICIAL_RATING_ENGINE,
        description=(
            f"{OFFICIAL_RATING_ENGINE_KEY} (official independent rating kernel) "
            "or prescreen (legacy experimental ε-NTU)"
        ),
    )

    @model_validator(mode="after")
    def _require_form_or_case_json(self) -> DesignForm:
        if self.case_json and str(self.case_json).strip():
            return self
        missing = [
            name
            for name in (
                "tube_inlet_temperature_k",
                "shell_inlet_temperature_k",
                "tube_mass_flow_kg_s",
                "shell_mass_flow_kg_s",
                "target_duty_kw",
                "max_tube_side_pressure_drop_pa",
                "max_shell_side_pressure_drop_pa",
            )
            if getattr(self, name) in (None, "")
        ]
        if missing:
            raise ValueError(f"form fields required when case_json absent: {', '.join(missing)}")
        return self


def _prepare_design_request(form: DesignForm) -> tuple[str, str, int]:
    try:
        engine = validate_rating_engine(form.rating_engine)
    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "UNSUPPORTED_RATING_ENGINE",
                "message": str(exc),
            },
        ) from exc
    if form.case_json and str(form.case_json).strip():
        issues = parse_case_json_for_errors(str(form.case_json))
        if issues:
            raise HTTPException(status_code=422, detail={"issues": issues})
    payload = form.model_dump()
    try:
        case_json = resolve_case_json(
            case_json=form.case_json,
            form_fields=payload,
        )
    except (ValueError, TypeError, KeyError) as exc:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "CASE_JSON_BUILD_FAILED",
                "message": str(exc),
            },
        ) from exc
    return case_json, engine, form.max_candidates


def _is_official_rating_engine(engine: str) -> bool:
    return engine in (OFFICIAL_RATING_ENGINE_KEY, V08_LEGACY_RATING_ENGINE_KEY)


def _official_payload(
    case_json: str, *, max_candidates: int, rating_engine: str
) -> dict[str, Any]:
    response = run_official_engineering_compute(
        OfficialComputeRequest(
            case_json_text=case_json,
            config=OfficialComputeConfig(
                max_candidates=max_candidates,
                source_label="WEB_OFFICIAL_COMPUTE",
                rating_engine=rating_engine,
            ),
        ),
        provider=_PROVIDER,
    )
    payload = official_result_to_legacy_kernel_web_view(response.result)
    payload["rating_engine"] = response.result.rating_engine
    payload["thermal_authority_id"] = (
        response.result.provenance.get("thermal_authority_id") if response.result.provenance else None
    )
    return payload


def _sse(event: str, data: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def _compute_with_progress(
    case_json: str,
    *,
    max_candidates: int,
    run_mdot: bool,
    rating_engine: str = OFFICIAL_RATING_ENGINE,
) -> Generator[str, None, None]:
    t0 = time.time()
    yield _sse("progress", {"stage": "VALIDATE_INPUT", "message": "校验输入与单位…"})
    case_text = case_json
    if _is_official_rating_engine(rating_engine):
        yield _sse(
            "progress",
            {
                "stage": "KERNEL_RATING_JOINT",
                "message": "独立 Rating 内核 + 四接管/全路径水力…",
            },
        )
        payload = _official_payload(
            case_text, max_candidates=max_candidates, rating_engine=rating_engine
        )
        payload["elapsed_s"] = round(time.time() - t0, 2)
        yield _sse("result", {"report": payload})
        return
    yield _sse(
        "progress", {"stage": "RUN_DESIGN_TOOL", "message": "调用自动设计内核（结构→热工→水力）…"}
    )
    report = run_v08_05_qualified_selection(
        case_text,
        provider=_PROVIDER,
        max_candidates=max_candidates,
        run_mdot_on_recommendation=run_mdot,
    )
    elapsed = round(time.time() - t0, 2)
    mirror = report.design_tool_mirror
    gen_n = mirror.structural_candidates_generated if mirror else len(report.candidates)
    eval_n = mirror.structural_candidates_evaluated if mirror else len(report.candidates)
    yield _sse(
        "progress",
        {
            "stage": "STRUCTURAL_ENUMERATION",
            "message": f"结构候选 {gen_n} 个，已评估 {eval_n} 个",
            "generated": gen_n,
            "evaluated": eval_n,
        },
    )
    payload = run_experimental_prescreen_compute(
        case_text,
        provider=_PROVIDER,
        max_candidates=max_candidates,
        run_mdot_on_recommendation=run_mdot,
    )
    payload["markdown_report"] = render_v08_05_markdown(report)
    if mirror:
        payload["legacy_markdown"] = render_design_report_markdown(mirror)
    payload["diagrams"] = diagrams_for_report(payload)
    payload["elapsed_s"] = elapsed
    payload["rating_engine"] = EXPERIMENTAL_PRESCREEN_ENGINE_KEY
    yield _sse("result", {"report": payload})


@app.get("/")
def index() -> FileResponse:
    return FileResponse(STATIC / "index.html")


@app.get("/api/presets/{key}")
def get_preset(key: str) -> dict[str, Any]:
    if key not in ("330kw", "250kw", "constraint_change", "infeasible"):
        raise HTTPException(404, "unknown preset")
    return preset_fields(key)


@app.post("/api/design/run-stream")
def run_design_stream(form: DesignForm) -> StreamingResponse:
    case_json, engine, max_candidates = _prepare_design_request(form)
    gen = _compute_with_progress(
        case_json,
        max_candidates=max_candidates,
        run_mdot=form.run_mdot_verification,
        rating_engine=engine,
    )
    return StreamingResponse(gen, media_type="text/event-stream")


@app.post("/api/design/run")
def run_design_sync(form: DesignForm) -> dict[str, Any]:
    case_json, engine, max_candidates = _prepare_design_request(form)
    if _is_official_rating_engine(engine):
        payload = _official_payload(
            case_json, max_candidates=max_candidates, rating_engine=engine
        )
        payload["case_json_submitted"] = json.loads(case_json)
        return payload
    payload = run_experimental_prescreen_compute(
        case_json,
        provider=_PROVIDER,
        max_candidates=max_candidates,
        run_mdot_on_recommendation=form.run_mdot_verification,
    )
    payload["case_json_submitted"] = json.loads(case_json)
    payload["diagrams"] = diagrams_for_report(payload)
    return payload


app.mount("/static", StaticFiles(directory=str(STATIC)), name="static")


def main() -> None:
    import uvicorn

    uvicorn.run(
        "prototypes.v08_thermal_rating.web.server:app",
        host="127.0.0.1",
        port=8765,
        reload=False,
    )


if __name__ == "__main__":
    main()
