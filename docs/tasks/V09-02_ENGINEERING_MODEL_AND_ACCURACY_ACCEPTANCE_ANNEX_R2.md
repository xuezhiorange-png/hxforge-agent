# V09-02 — Engineering Model and Independent Accuracy Acceptance Annex R2

| Field | Value |
|-------|-------|
| **TASK_ID** | `V09-02-INDEPENDENT_REFERENCE_AND_ACCURACY_FREEZE_CLOSURE` |
| **Annex revision** | **R2** (supersedes R1 for reference freeze) |
| **Parent charter** | `docs/tasks/V09_VERSION_SCOPE_AND_ACCEPTANCE_CHARTER_R2.md` |
| **Baseline main SHA** | `552fc9fed596a45fd8762841ab7b90a0ddeaebc7` |
| **MODEL_IMPLEMENTATION_AUTHORIZED** | `false` |
| **READY_FOR_MODEL_IMPLEMENTATION_REVIEW** | `true` (pending owner review of R2 + ≥2 additional complete BENCH rows) |

## 0. Scope

Docs and witness JSON only. No production kernel edits. V09-03 unauthorized.

**Companion witnesses (R2)**

| Artifact | Path |
|----------|------|
| Independence source register | `docs/tasks/evidence/V09-02-independence-source-register-r2.json` |
| A1 ε-NTU numeric | `docs/tasks/evidence/V09-02-a1-analytic-epsilon-ntu-reference-r2.json` |
| A2 F numeric | `docs/tasks/evidence/V09-02-a2-f-factor-reference-r2.json` |
| BENCH registry | `docs/tasks/evidence/V09-02-bench-registry-r2.json` |
| Accuracy thresholds | `docs/tasks/evidence/V09-02-accuracy-threshold-register-r2.json` |
| P4–P7 fixture SHA witness | `docs/tasks/evidence/V09-02-p4-p7-fixture-witness-r2.json` |
| Witness generator (non-runtime) | `docs/tasks/evidence/scripts/v09_02_independent_reference_witness.py` |

---

## 1. F-correction — public engineering basis (G-05)

### 1.1 Rejected model

Tube-pass constants `_f_factor_tema_v1` remain prohibited for V0.9 formal rating.

### 1.2 Adopted primary correlation (freeze proposal)

| Item | Value |
|------|-------|
| **Correlation ID** | `F_FAKHERI_2003_N_SHELL_EVEN_TUBE_V09-02` |
| **Authority** | Fakheri, *J. Heat Transfer* **125**(3):527-530 (2003), [DOI 10.1115/1.1571078](https://doi.org/10.1115/1.1571078) |
| **Independent reimplementation witness** | [ht.hx `F_LMTD_Fakheri`](https://ht.readthedocs.io/en/release/ht.hx.html) — same algebra; not shipped as runtime authority |
| **Chart / textbook cross-check** | Lienhard & Lienhard, *A Heat Transfer Textbook* v6.00 (2024), Ch.3 §3.2 Fig.3.14(a), §3.3 — [ahtt.mit.edu](https://ahtt.mit.edu/) |

**P and R (shell = hot side T, tube = cold side t; symmetric under hot/cold swap)**

- \(P = (t_{out}-t_{in})/(T_{in}-t_{in})\)
- \(R = (T_{in}-T_{out})/(t_{out}-t_{in})\)

Fakheri closed form (N shell passes, even tube passes per publication):

\[
F = \frac{S\ln W}{\ln\frac{1+W-S+SW}{1+W+S-SW}},\quad
W=\left(\frac{1-PR}{1-P}\right)^{1/N},\quad
S=\frac{\sqrt{R^2+1}}{R-1}
\]

**R → 1 branch:** use published limiting form (witness matches BioSTEAM/ht.hx fallback).

### 1.3 Flow arrangement envelope (V0.9)

| ID | Shell passes | Tube passes | Policy |
|----|--------------|-------------|--------|
| `TEMA-1S-1P` | 1 | 1 | Idealized counterflow segment: **F = 1** only when arrangement audit proves true counterflow; else `ARRANGEMENT_AUDIT_REQUIRED` |
| `TEMA-1S-2P`, `TEMA-1S-4P`, … | 1 | even ≥ 2 | Fakheri with **2M** tube passes semantics; map physical pass count to **even** M per cited theory |
| Odd tube passes, multi-shell | — | — | **`MODEL_BLOCKED`** — do not extrapolate Fakheri |

### 1.4 Numerical policy

| Condition | Action |
|-----------|--------|
| \(P \notin (0,1)\) open interval | `F_INVALID` / block |
| Temperature cross (hot outlet ≥ hot inlet; cold outlet ≤ cold inlet) | `TEMPERATURE_CROSS` |
| Local LMTD driving force ≤ 0 at solved outlets | `NO_THERMODYNAMIC_DRIVING_FORCE` (≠ mere low F) |
| Low F (textbook design band ~0.75) | **Guidance WARNING only** — not a hard block unless owner authorizes (`V09-02-accuracy-threshold-register-r3.json`) |
| Odd tube pass count | `MODEL_BLOCKED` |

**Coupling to Q loop:** recompute F(P,R) each iteration from enthalpy-solved bulk outlets; block if status ≠ OK.

### 1.5 Cross-validation

Witness `V09-02-a2-f-factor-reference-r2.json`: Fakheri vs Bowman 1S–even analytic agree to machine ε for published points (e.g. ht doc example **F ≈ 0.943836**).

---

## 2. U / fouling semantics freeze (G-06)

Code audit (`rate_candidate_engineering_kernel_v1` + `evaluate_binding_task037(..., CLEAN)`):

| Export | Physical meaning (CLEAN scenario) |
|--------|-------------------------------------|
| `u_clean_outer_w_m2_k` | Overall **outer-surface** U from series \(r_i + r_{fi} + r_{wall,o} + r_{fo} + r_o\) |
| `r_fouling_inside_m2_k_w` | Inner fouling mapped to **outer basis** via area ratio |
| `r_fouling_outside_m2_k_w` | Outer fouling |
| CLEAN authorities | **Zero fouling resistance** (`V08-EXP-FOUL-*-CLEAN-R1`) — label “clean” is correct for fouling; **not** “no wall resistance” |

**Defect to fix in implementation PR (not this round):** public name `u_clean_outer_w_m2_k` used under fouled scenarios must split into `u_fouled_outer_w_m2_k` or scenario-tagged U. Fouled scenario must use `T039_DEMO_FOULING` only in sensitivity class, never qualification.

---

## 3. A1 — independent ε-NTU reference (not rename-only)

Witness file lists closed-form **counterflow** and **parallel** effectiveness cases with frozen SI inputs and **expected Q**.

| Distinction | Class |
|-------------|-------|
| Solver bisection tolerance | `EPS_SOLVER` |
| A1 closed-form Q | `EPS_ANL` |
| Enthalpy audit | `EPS_ENERGY` |
| BENCH vs LIT | `EPS_BENCH_*` |

Legacy `analytic_parallel_flow_q` remains counterflow-LMTD bisection — **shall not** be sole A1 authority; harness must use witness ε-NTU rows.

---

## 4. A2 — frozen F numeric table

See `V09-02-a2-f-factor-reference-r2.json`. Highlights:

| case_id | P | R | F (Fakheri N=1) | Status |
|---------|---|---|-----------------|--------|
| A2-HT-DOC | 0.6087 | 0.286 | 0.943836 | OK |
| A2-BOWMAN-WEB | 0.3333 | 1.5 | 0.910481 | OK |
| A2-R-UNITY | 0.25 | 1.333 | 0.971589 | OK |
| A2-HIGH-P | 0.5294 | 0.556 | 0.916729 | OK |
| A2-INTECH-E1-NOM | 0.46 | 0.640 | 0.937743 | OK (convention note: E1 hot in **tubes**; symmetric F) |
| A2-INVALID-CROSS | — | — | null | INVALID_HOT_MONOTONIC |

**A2 reference for odd passes:** explicitly absent — blocked.

---

## 5. Independence sources and benchmarks

### 5.1 Source usability summary

Full register: `V09-02-independence-source-register-r2.json`.

| Source | Usability | Role |
|--------|-----------|------|
| Lienhard AHHT 6 | OK | F charts, pedagogy |
| Fakheri 2003 | OK | F authority |
| ht.hx | OK | Witness |
| SOURCE-001 IntechOpen | OK open access | BENCH-001 (+ partial E5) |
| SOURCE-002 Energies 19(7) | OK | Shell-side A3/A4 module only |
| SOURCE-003 ANL-83-9 | OK report | Shell Δp segments supplement |

### 5.2 BENCH summary

| bench_id | Complete numeric? | V0.9 eligible? |
|----------|-------------------|----------------|
| BENCH-001 (E1) | **Yes** (with Table 6/8 Q/A discrepancy documented) | **Yes** (water/water) |
| BENCH-002 (E5 M1 P1) | **No** — missing Q, dp, shell ID | Partial only |
| BENCH-003 (Energies) | **No** — shell-side study only | Not full device |

**Counts:** `BENCH_REGISTERED_COUNT=3` · `BENCH_NUMERIC_COMPLETE_COUNT=1` · `BENCH_ELIGIBLE_COUNT=1`

Charter requires **≥3 complete** benchmarks before A-tier PASS — **BLOCKER** for implementation sign-off.

---

## 6. A3 / A4 per-BENCH expectations

### BENCH-001 (transcribed LIT)

| Quantity | Reference | Compare basis |
|----------|-----------|---------------|
| h_i | 6303 W/m²K | Table 7, triangular |
| h_o | 2098 W/m²K | Table 7 |
| Q | 813e3 W (Table 6) primary; 855e3 W (Table 8) alternate row | Declare row in harness |
| Δp_tube | 20922 Pa | Table 8 internals |
| Δp_shell | 339.4 Pa | Table 8 internals |
| T_out | 52.27°C tube; shell target 40°C | Literature text + energy check |

Full path vs internals: IntechOpen EES model — map segments in implementation harness; do not compare mixed boundaries.

### BENCH-002 / -003

See registry for partial fields — **not** used for full-device PASS until completion.

---

## 7. Accuracy threshold register

File: `V09-02-accuracy-threshold-register-r2.json`.

| R1 draft | R2 disposition |
|----------|----------------|
| 2% U | Default **model** tolerance when LIT silent; overridden by SOURCE-002 ±10.7% HTC |
| 5% h | Replaced by per-source uncertainty where cited |
| 1% Q / 0.1 K T | BENCH class with explicit absolute+relative combine |
| 50 Pa / 5% Δp | Combined `max(absolute, relative×ref)` |

**`ACCURACY_THRESHOLDS_SOURCE_VERIFIED`:** `true` for documented classes; full freeze **`false`** until owner approves register status field.

---

## 8. P4–P7 fixture freeze

Four SI JSON fixtures under `tests/fixtures/v09_02_p*_prereg_v1.json` with witness SHA256 in `V09-02-p4-p7-fixture-witness-r2.json`.

| Slot | Duty | Distinction | SHA256 (fixture file) |
|------|------|-------------|------------------------|
| P4 | 190 kW | Duty band | `aa01978669f57c7ec1612804d7b143990b9c5d4bed9bffa174a7edf667fd5530` |
| P5 | 220 kW | Shell mdot 17 kg/s | `62b6c25f50b918409c22077ab95636c515ac3d82571e7b9cb95f5ed827ca53f3` |
| P6 | 200 kW | T_in 42/24 °C | `dec5fd74c8feca866498d1afac35977bad1807cc8c8a2f8b355f2176813499b4` |
| P7 | 220 kW | dp 32/28 kPa, L≤5 m | `4a58e6b141f385dc9be768783f46d69c0c2b4b272c0a040876d71c1c3a272a38` |

**Anti-gaming:** constraints not derived from HXForge candidates (documented in each JSON).

---

## 9. Limited model change scope (post-authorization)

1. Replace `_f_factor_tema_v1` with `F_FAKHERI_2003_*` module.  
2. Arrangement guards + block codes.  
3. DTO U labeling for fouled vs clean.  
4. A1/A2 harness tests against witness JSON (no golden drift without amendment).

---

## 10. A5

**A5_STATUS:** `NOT_EVALUATED` (non-blocking).

---

## 11. User / external data still needed

| ID | Need |
|----|------|
| **BENCH-LIT-002** | Second **complete** water/water shell-tube published case: geometry, both-side inlets/flows, Q, h_i/h_o or U, segment Δp, outlets — not shell-only |
| **BENCH-LIT-003** | Third complete case (prefer low-approach or 1-2 pass focus) |
| **ANL-83-9 detail** | Optional digitized segment Δp for SOURCE-003 cross-check |
| **Owner threshold sign-off** | Flip register `status` to `FROZEN` |

---

## 12. Implementation order (unchanged logic)

Transcribe remaining BENCH → implement F → A1/A2 CI → A3/A4 per complete BENCH → request `MODEL_IMPLEMENTATION_AUTHORIZED=true`.

---

## 13. Document provenance

Regenerate witness: `python3 docs/tasks/evidence/scripts/v09_02_independent_reference_witness.py`

**Annex SHA256:** *(set at commit via repository witness)*