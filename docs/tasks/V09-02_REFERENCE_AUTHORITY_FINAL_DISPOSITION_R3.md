# V09-02 Reference Authority — Final Disposition (R3)

| Field | Value |
|-------|-------|
| **TASK_ID** | `V09-02-REFERENCE_AUTHORITY_FINAL_DISPOSITION` |
| **Baseline main SHA** | `552fc9fed596a45fd8762841ab7b90a0ddeaebc7` |
| **Annex pointers** | R2 `docs/tasks/V09-02_ENGINEERING_MODEL_AND_ACCURACY_ACCEPTANCE_ANNEX_R2.md`; this disposition supersedes witness counts only |

## 1. Disposition table

| Item | Disposition | Witness |
|------|-------------|---------|
| **F architecture** | **APPROVED** — Fakheri 2003 + Bowman/Lienhard/ht.hx cross-check; odd passes blocked | `V09-02-a2-f-factor-reference-r3.json` |
| **F_MIN 0.75** | **Removed** as hard block; textbook band = guidance only | `accuracy-threshold-register-r3.json` §EPS_F_ENGINEERING_GUIDANCE |
| **A2 JSON** | **Valid JSON** (no NaN); R=1 limit + bilateral R≈1; P feasible/infeasible rows | `V09-02-a2-f-factor-reference-r3.json` |
| **BENCH-001** | **Downgraded** — IntechOpen E1 not authoritative; primary Costa DOI transcription required | `V09-02-bench-001-source-audit-r3.json` |
| **BENCH numeric complete** | **0** | `V09-02-bench-registry-r3.json` |
| **Energies / ANL-83-9** | **Retained** for A3/A4 shell modules | `independence-source-register-r2.json` |
| **Janna / TTC TP1** | **Registered** as `BENCH-CANDIDATE-JANNA-TP1`; domain review pending | TTC PDF + Janna p.251 |
| **P4–P7 fixtures** | **Frozen** (4 files, schema-valid) | `V09-02-p4-p7-fixture-witness-r2.json` |
| **Threshold freeze** | **Not authorized** — conflicts closed, owner sign-off pending | `accuracy-threshold-register-r3.json` |
| **Calc-book alternative** | **Proposal ready** — requires owner approval ± charter amendment | `independent-calculation-alternative-proposal-r3.json` |
| **Production code** | **No change** | — |

## 2. BENCH-001 audit summary

**Primary:** [10.1016/j.applthermaleng.2007.11.009](https://doi.org/10.1016/j.applthermaleng.2007.11.009) — transcribe **Tables 2–5** for **one** case row only.

**IntechOpen errors (do not reuse numerics):**

1. Pitch **ratio 1.25**, not literal 0.025 m pitch.  
2. Wall **1.65 mm** (BWG 16) explicit in Costa/Goncalves discrete sets.  
3. **12 kPa** = allowable **Δp** budget, not inlet pressure.  
4. Tube count, baffle spacing, length, area must come from **one** geometry/operating row.  
5. No mixing Tables 6/7/8 from EES re-solves.

Until physical legality + single-row witness: **not** `BENCH_NUMERIC_COMPLETE`.

## 3. Janna Test Problem 1 (TTC)

[TTC SHELLtest.pdf](https://ttctech.com/wp-content/uploads/2024/11/SHELLtest.pdf) — hot **shell** distilled water, cold **tube** raw water; 1S–2P; diagnostics include U ≈ 1277 W/m²K (outer basis per Janna), Δp, h, T_out. Suitable as **calc-book** anchor after SI transcription; charter water-water eligibility needs owner ruling (both sides water).

## 4. Independent calculation book (owner decision)

See JSON proposal — three frozen water-water decks, Excel/standalone, full A3/A4, module cross-check from Energies/ANL — **does not** reduce the three complete case requirement; may require **charter amendment** if accepted in lieu of three published LIT benchmarks.

## 5. Model implementation readiness

**Not ready:** `BENCH_NUMERIC_COMPLETE_COUNT=0`; threshold freeze unauthorized; BENCH-001 open.

---

**Document SHA256:** *(at commit)*