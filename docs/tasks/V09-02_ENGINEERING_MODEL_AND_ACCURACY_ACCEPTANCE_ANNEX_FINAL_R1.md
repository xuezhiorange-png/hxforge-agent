# V09-02 — Engineering Model and Accuracy Acceptance (Final Annex R1)

| Field | Value |
|-------|-------|
| **TASK_ID** | `V09-02-INDEPENDENT_ENGINEERING_BENCHMARK_AUTHORITY_CLOSURE` |
| **Target** | `v0.9.0-rc.1` |
| **Supersedes** | Annex R1/R2 for **benchmark authority** (not production model) |
| **MODEL_IMPLEMENTATION_AUTHORIZED** | `false` |
| **ACCURACY_THRESHOLD_FREEZE_AUTHORIZED** | `false` |

## 1. Charter

Limited IEC amendment (prepared, not self-merge): `docs/tasks/V09_VERSION_SCOPE_CHARTER_IEC_AMENDMENT_R1.md`.

## 2. Three IEC BENCH references

| ID | Arrangement | Workbook | JSON |
|----|-------------|----------|------|
| **BENCH-001** | 1S / 1P / F=1 / clean | `iec/IEC-BENCH-001-calculation-book.xlsx` | `iec/IEC-BENCH-001-reference.json` |
| **BENCH-002** | 1S / 2P / fouling / imbalance | `iec/IEC-BENCH-002-calculation-book.xlsx` | `iec/IEC-BENCH-002-reference.json` |
| **BENCH-003** | 1S / 4P / low approach / Δp stress | `iec/IEC-BENCH-003-calculation-book.xlsx` | `iec/IEC-BENCH-003-reference.json` |

Generator (no HXForge imports): `docs/tasks/evidence/scripts/iec_v09_02_bench_calculator.py`.

Registry: `V09-02-bench-registry-iec-final-r1.json`.

## 3. A1–A4 readiness

| Tier | Status | Witness |
|------|--------|---------|
| **A1** | READY | `V09-02-a1-analytic-epsilon-ntu-reference-r2.json` |
| **A2** | READY | `V09-02-a2-f-factor-reference-r3.json` |
| **A3** | READY (IEC primary) | IEC-BENCH-001..003 JSON |
| **A4** | READY (IEC primary; segment K flagged) | Same + formula register |

## 4. External component validation

`V09-02-external-cross-validation-matrix-r1.json` — Fakheri, Lienhard, Energies, ANL-83-9, Costa audit.

## 5. Thresholds

`V09-02-accuracy-threshold-register-final-r1.json` — submitted for review; **not** owner-FROZEN.

## 6. P4–P7

Unchanged: `V09-02-p4-p7-fixture-witness-r2.json` (4 fixtures).

## 7. A5

`NOT_EVALUATED`.

## 8. SHA256 & review

`V09-02-iec-review-and-sha256-manifest-r1.json`.

---
**Prepared:** Cloud agent reference closure — owner merge charter + sign IEC workbooks before `MODEL_IMPLEMENTATION_AUTHORIZED`.