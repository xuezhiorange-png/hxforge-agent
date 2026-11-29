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
from pydantic import BaseModel, Field

from hexagent.engineering_compute.constants import (
    EXPERIMENTAL_PRESCREEN_ENGINE_KEY,
    OFFICIAL_RATING_ENGINE_KEY,
)
from hexagent.engineering_compute.experimental import run_experimental_prescreen_compute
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
from prototypes.v08_thermal_rating.web.case_builder import form_to_case_json, preset_fields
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
    tube_inlet_temperature_k: str
    shell_inlet_temperature_k: str
    tube_inlet_pressure_pa: str = "101325"
    shell_inlet_pressure_pa: str = "101325"
    tube_mass_flow_kg_s: str
    shell_mass_flow_kg_s: str
    target_duty_kw: str
    max_tube_side_pressure_drop_pa: str
    max_shell_side_pressure_drop_pa: str
    max_shell_inside_diameter_m: str | None = None
    max_tube_length_m: str | None = None
    notes: str = ""
    max_candidates: int = Field(default=32, ge=4, le=64)
    run_mdot_verification: bool = True
    rating_engine: str = Field(
        default=OFFICIAL_RATING_ENGINE,
        description=(
            f"{OFFICIAL_RATING_ENGINE_KEY} (official independent rating kernel) "
            "or prescreen (legacy experimental ε-NTU)"
        ),
    )


def _official_payload(case_json: str, *, max_candidates: int) -> dict[str, Any]:
    response = run_official_engineering_compute(
        OfficialComputeRequest(
            case_json_text=case_json,
            config=OfficialComputeConfig(
                max_candidates=max_candidates,
                source_label="WEB_OFFICIAL_COMPUTE",
            ),
        ),
        provider=_PROVIDER,
    )
    payload = official_result_to_legacy_kernel_web_view(response.result)
    payload["rating_engine"] = OFFICIAL_RATING_ENGINE_KEY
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
    if rating_engine == OFFICIAL_RATING_ENGINE:
        yield _sse(
            "progress",
            {
                "stage": "KERNEL_RATING_JOINT",
                "message": "独立 Rating 内核 + 四接管/全路径水力…",
            },
        )
        payload = _official_payload(case_text, max_candidates=max_candidates)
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


def _case_json_from_form(form: DesignForm) -> str:
    if form.case_json:
        return form.case_json
    return form_to_case_json(form.model_dump())


@app.post("/api/design/run-stream")
def run_design_stream(form: DesignForm) -> StreamingResponse:
    case_json = _case_json_from_form(form)
    gen = _compute_with_progress(
        case_json,
        max_candidates=form.max_candidates,
        run_mdot=form.run_mdot_verification,
        rating_engine=form.rating_engine,
    )
    return StreamingResponse(gen, media_type="text/event-stream")


@app.post("/api/design/run")
def run_design_sync(form: DesignForm) -> dict[str, Any]:
    case_json = _case_json_from_form(form)
    if form.rating_engine == OFFICIAL_RATING_ENGINE:
        payload = _official_payload(case_json, max_candidates=form.max_candidates)
        payload["case_json_submitted"] = json.loads(case_json)
        return payload
    payload = run_experimental_prescreen_compute(
        case_json,
        provider=_PROVIDER,
        max_candidates=form.max_candidates,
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
