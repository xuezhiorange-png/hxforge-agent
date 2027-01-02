# V09-02 R4 changed files

- `ci-shard-manifest.yml`
- `docs/tasks/evidence/scripts/v09_02_acceptance_integrity.py`
- `docs/tasks/evidence/scripts/v09_02_actual_evidence_closure.py`
- `docs/tasks/evidence/scripts/v09_02_bench_002_churchill_task025_026.py`
- `docs/tasks/evidence/scripts/v09_02_consolidated_engineering_approval_package.py`
- `docs/tasks/evidence/scripts/v09_02_g06_fouling_solve_verification.py`
- `tests/evidence/test_v09_02_end_to_end_gate.py`
- `tests/evidence/test_v09_02_r4_fail_closed_gate.py`
- `tests/evidence/v09_02_gate_fixture.py`
- `docs/tasks/evidence/V09-02-R4/`

Production thermal formulas, production hydraulic formulas, CoolProp property logic, A1/A2 frozen references, IEC registered references and calculation books, Golden benchmarks, and numerical acceptance thresholds were not modified.

The Churchill and G06 evidence collectors now record the actual Task174 exception text and per-scenario solve identity. Those changes are evidence collection, not a change to Task174 capability or the thermal kernel.
