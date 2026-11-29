# V09-01 official compute call chain (R1)

## Official path (kernel_v1)

| Entry | Call chain |
|-------|------------|
| **CLI** `python -m hexagent.engineering_compute.cli` | `cli.main` → `run_official_engineering_compute_from_json` |
| **CLI** `run_v08_autonomous_design_tool.py` (--rating-engine kernel_v1) | `run_official_engineering_compute_from_json` → `official_result_to_legacy_kernel_web_view` |
| **Sync API** `POST /api/design/run` (default `kernel_v1`) | `web.server._official_payload` → `run_official_engineering_compute` |
| **Stream API** `POST /api/design/run-stream` | `web.server._compute_with_progress` → `_official_payload` |
| **Legacy bridge** `run_official_v08_rating_compute` | `run_official_engineering_compute_from_json` → `KernelCaseEngineeringReport` |

Shared core: `validate_and_build_solver_handoff` → `_run_kernel_case_engineering_matrix_core` (unchanged V0.8 kernel).

## Experimental path (prescreen)

| Entry | Call chain |
|-------|------------|
| Web/CLI `prescreen` | `run_experimental_prescreen_compute` / `run_v08_05_qualified_selection` — tagged `EXPERIMENTAL_PRESCREEN`, not official DTO hash. |

## DTO / hash

- Public DTO: `hxforge.official-engineering-result.v1` (`OfficialEngineeringResultV1.to_public_dict()`).
- `canonical_result_hash`: engineering body only (excludes `elapsed_s`, `case_json_submitted`, SSE/HTTP metadata).