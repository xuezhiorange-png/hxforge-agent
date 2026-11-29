# V09-02 — Engineering Model and Independent Accuracy Acceptance Annex R1

| Field | Value |
|-------|-------|
| **TASK_ID** | `V09-02-ENGINEERING_MODEL_AND_INDEPENDENT_ACCURACY_VALIDATION` |
| **Annex revision** | R1 (preparation only; no production algorithm changes in this deliverable) |
| **Parent charter** | `docs/tasks/V09_VERSION_SCOPE_AND_ACCEPTANCE_CHARTER_R2.md` |
| **Charter SHA256** | `7bebfb39c19bf41ed3bc2c72a9d8d42b1099ce1dfb412326b9bfbe932c72a17c` |
| **Kernel authority** | `V08-INDEPENDENT-ENGINEERING-RATING-KERNEL-V1` |
| **V09-01 closure SHA (main)** | `552fc9fed596a45fd8762841ab7b90a0ddeaebc7` (squash of PR #327 HEAD `bc9d74f42e4f0e5d0adfa903e166f227ed378fc4`) |
| **MODEL_IMPLEMENTATION_AUTHORIZED** | `false` (this annex freezes reference data and thresholds before coding) |
| **READY_FOR_MODEL_IMPLEMENTATION_REVIEW** | `true` |
| **A5 field device validation** | `NOT_EVALUATED` (non-blocking per charter §4.6) |

## 0. Purpose and scope boundary

This annex satisfies charter §4 requirement to freeze **independent reference data**, **acceptance matrices (A1–A4)**, **benchmark registrations**, **ε thresholds**, and **P4–P7 pre-registration** **before** V09-02 implementation edits to the rating kernel or correlations.

**In scope for V09-02 preparation (this document):** audit, registration, thresholds, implementation plan.

**Out of scope (explicit):** V09-03 sizing / enumeration expansion (including 330 kW general shortlist limitation); new solver architecture; golden mutation; declaring A-tier PASS without executed harnesses.

**Preserved V09-01 engineering conclusions (unchanged):**

- Cross-entry official compute: **18/18** hash parity (`docs/tasks/evidence/V09-01-cross-entry-acceptance-matrix-r1.json`).
- Joint qualified positive cases: P220 / P250 / P275 PASS; P330 `THERMAL_ONLY_NO_JOINT_QUALIFIED` — **V0.8 legacy**, owner **V09-03**, not a V09-01 regression.
- Prototypes mypy: `engineering_compute` uses `prototype_adapter` + `pyproject.toml` `follow_imports=skip` for `prototypes.*` only; strict `hexagent` unchanged.

---

## 1. Engineering model audit (V08 independent rating kernel)

Audit baseline: `prototypes/v08_thermal_rating/v08_independent_engineering_rating_kernel_v1.py` and authorized hexagent correlations (Task026 tube-side thermal, Task166 Bell–Delaware shell, Task037 U/A resistance).

| # | Topic | Current behavior | Defect / gap | V09-02 action (limited) |
|---|--------|------------------|--------------|-------------------------|
| 1 | Fluid properties & T/P state | CoolProp `Water` via `PropertyProvider`; enthalpy-based outlet T; inlet `state_tp` | Variable coupling: Q loop re-evaluates properties at solved outlets — documented iteration residual only | Keep coupling; A1 energy audit uses same provider; extend provenance fields (G-11) |
| 2 | Thermal balance & outlet states | Scalar-Q bisection with enthalpy audit (`energy_balance_pass`) | Not full ε-NTU closure; named `analytic_parallel_flow_q` is counterflow LMTD (F=1) — **naming audit item A1** | A1 explicit rename/contract; no silent physics relabel |
| 3 | LMTD | `_lmtd_k` log-mean on hot-in vs cold-out pairings | Uses kernel outlet T after Q solve; invalid if ΔT ends ≤ 0 → block | Couple LMTD invalidity to `MODEL_BLOCKED` when F model uses same outlets |
| 4 | **F correction** | `_f_factor_tema_v1`: **fixed** 0.98 / 0.90 / 0.85 by tube pass count only | **No P/R dependence**; not cited to TEMA table; ignores actual temperatures — **G-05 BLOCKER** | Replace with registered correlation (§2); A2 harness |
| 5 | Tube-side HTC | Task026 / bundle hydraulic path | Applicability envelope per Task026 authority | A3 per-bench compare `hi`; model error separate from convergence ε |
| 6 | Shell-side HTC | Task166 Bell–Delaware | Baffle/shell pass assumptions baked in layout | A3 `ho`; document envelope outside → `CORRELATION_NOT_APPLICABLE` |
| 7 | Wall area & conduction | Task037; outer area via `compute_outer_to_inner_area_ratio` | U referenced to **outer** area — DTO must stay consistent (G-06) | Exports label `u_clean_outer_w_m2_k` vs inner-based literature (G-06) |
| 8 | Fouling / clean U, UA | Task037 scenarios `CLEAN` / fouled resistances | Fouling semantics split inner vs outer surface — already in `ThermalResistanceBreakdown` | A3 R-stack audit; freeze comparison basis per quantity |
| 9 | Tube Δp | Engineering path (bundle + locals) | Experimental K factors in some branches (G-07) | A4 component vs full-path split; label experimental K in exports |
| 10 | Shell Δp | Bell–Delaware + path budget modules | Segment boundaries must match A4 registry | A4 register segment list per bench |
| 11 | Nozzles + full path Δp | R26 full-path hydraulic authority | Must not compare bench **component** Δp to **full-path** without boundary row | A4 matrix columns: `Δp_internals` vs `Δp_full_path` |
| 12 | Applicability & blocks | `RATING_BLOCKED` codes; no driving force; property range | Unsupported pass combos not explicitly blocked for F | F model adds `F_INVALID` / `MODEL_BLOCKED` (§2) |

**Non-regression statement:** V09-01 did not alter kernel governing equations or golden vectors. Mypy boundary is type/CI only.

---

## 2. F-correction model — engineering basis and proposed implementation (G-05)

### 2.1 Current defect (`_f_factor_tema_v1`)

```117:123:prototypes/v08_thermal_rating/v08_independent_engineering_rating_kernel_v1.py
def _f_factor_tema_v1(tube_pass_count: int) -> Decimal:
    """TEMA 1-shell-pass correction (v1 table — not ideal counterflow)."""
    if tube_pass_count <= 1:
        return Decimal("0.98")
    if tube_pass_count == 2:
        return Decimal("0.90")
    return Decimal("0.85")
```

**Prohibited for formal V0.9 engineering model:** tube-pass-only constants without P/R and without edition-cited tables (charter §3, P1-01).

### 2.2 Formally supported flow arrangement envelope (V0.9)

| Arrangement ID | Shell passes | Tube passes | Physical picture | Kernel coupling |
|----------------|-------------|-------------|------------------|-----------------|
| `TEMA-1S-E-COUNTER` | 1 | 1 (straight / E-shell countercurrent segment) | Hot tube, cold shell; LMTD uses solved bulk outlet temperatures | Default V08 user catalog |
| `TEMA-1S-2P` | 1 | 2 | Split stream shell-side correction | Requires F(P,R) for 1-2 exchanger |
| `TEMA-1S-4P` | 1 | 4+ | Multi-pass tube correction | Requires F(P,R); upper tube-pass bound TBD in implementation PR |

Shell-side multi-pass (`2-1`, etc.) is **not** in V0.9 domain envelope (charter §0 domain) → must return `MODEL_BLOCKED`, not `F=1` silent.

### 2.3 Proposed correlation package (to implement after this annex freeze)

| Field | Proposal |
|-------|-----------|
| **Correlation ID** | `F_TEMA_STD1S_PR_V09-02` (register in correlation manifest when coded) |
| **Primary source (LIT)** | TEMA Standards — 1 shell pass, multiple tube passes: **F factor chart** (owner must freeze **edition year** and figure/table id in correlation register before coding) |
| **Secondary cross-check (LIT)** | Kern & Kraus, *Extended Surface Heat Transfer*, 1-shell-pass F chart (edition/page to be cited in register; used for A2 spot checks only, not duplicate authority) |
| **Parameters** | \(P = (T_{shell,out} - T_{shell,in})/(T_{tube,in} - T_{shell,in})\); \(R = (T_{tube,in} - T_{tube,out})/(T_{shell,out} - T_{shell,in})\) using **solved** bulk temperatures at current Q iterate (charter §3.1) |
| **Formula** | Analytic F(P,R) for 1-2 (Bowman–Mueller–Nagle form) **or** authoritative TEMA chart interpolation — **single chosen path** locked in implementation PR; A2 compares both LIT sources for disagreement |
| **Special values** | F → 0 as approach → 0 (block); F undefined if denominators ≤ 0 or temperature cross → `F_INVALID` / `NO_THERMODYNAMIC_DRIVING_FORCE` |
| **Integration** | Replace `_f_factor_tema_v1(n_pass)` call site; `Q_model = U·A·F·LMTD` with same iteration loop; F **recomputed** each iteration when outlets change |

**Owner data required before coding:** scanned or purchased TEMA F-chart page for 1-2 and 1-4 (edition + figure number) to digitize reference grid for A2 (see §8).

---

## 3. Limited model change scope (V09-02 implementation — not started)

| Module | Change |
|--------|--------|
| `v08_independent_engineering_rating_kernel_v1.py` | F model swap; block codes; provenance |
| New `prototypes/v08_thermal_rating/f_correction_tema_v09.py` (name TBD) | Pure F(P,R), arrangement guard |
| Correlation registry / manifest | Register `F_TEMA_STD1S_PR_V09-02` + validity envelope |
| DTO / exports (`G-06`, `G-11`) | Label U basis, F source id, dual outlet-pressure domain warnings |
| Tests | A1–A4 harness fixtures (no golden changes without charter amendment) |

**No change in V09-02 prep:** Task172 mesh, V09-03 enumeration, sizing search, web UX beyond provenance labels.

---

## 4. Independent acceptance matrices (A1–A4)

### 4.1 Evidence taxonomy

| Code | Meaning | Used in |
|------|---------|---------|
| `ANL` | Independent closed-form or hand spreadsheet | A1, partial A3 |
| `LIT` | Published example transcribed blind | A2, A3, A4, BENCH |
| `COM` | Third-party software export | Optional BENCH |
| `DEV` | Field / device test | A5 only (`NOT_EVALUATED`) |

### 4.2 A1 — Analytical / ε-NTU reference

| Row | Arrangement | Reference method | Quantities | ε (frozen) | Basis |
|-----|-------------|------------------|------------|------------|-------|
| A1-01 | Counterflow, constant cp | `analytic_parallel_flow_q` **contract rename** to counterflow LMTD with F=1 | Q, T_out both sides | ε_Q: `Q_RELATIVE_TOL` + `Q_ABSOLUTE_TOL_W` from `V08_KERNEL_RATING_ACCEPTANCE_V1` | Solver convergence class |
| A1-02 | Parallel flow toy | Independent ε-NTU closed form (to add in harness) | Q, effectiveness | ε_Q same; ε_T **0.1 K** abs (water ~300 K) | Charter §4.1 default |
| A1-03 | Energy closure | Enthalpy audit identity | `energy_balance_residual_w` | ε_energy: `ENERGY_RELATIVE_TOL` + `ENERGY_ABSOLUTE_TOL_W` | Kernel contract |
| A1-04 | Property round-trip | `property_tp_ph_roundtrip_pass` | Δh | `PROPERTY_PH_DELTA_H_MAX_J_KG` | CoolProp repeatability |

**A1_REFERENCE_READY:** `true` (thresholds frozen; toy fixtures to be added in implementation PR from **ANL** definitions only).

### 4.3 A2 — F model vs LIT

| Row | P | R regime | Tube passes | ε_F | Basis |
|-----|---|--------|-------------|-----|-------|
| A2-01 | Mid-range (≈0.2–0.5) | Mid | 2 | min(**0.02** abs, table band) | Charter §4.2 |
| A2-02 | High P (→1) | Near boundary | 2 | same | Boundary stress |
| A2-03 | Low R / high approach | Near F→0 | 2 | same or block expected | Must not return silent F=1 |
| A2-04 | 1-pass limit | P,R → degenerate | 1 | F≈1 analytical limit | Consistency check |

Minimum **3 distinct P/R points** required at implementation gate (charter §4.2). **LIT digitization pending** owner TEMA sheet (§8).

**A2_REFERENCE_READY:** `PARTIAL` — methodology frozen; numeric LIT grid **not yet transcribed** (no fabricated table values).

### 4.4 A3 — Full thermal audit (per benchmark)

For each `BENCH-00x` PASS row, compare **independently transcribed** targets:

| Quantity | Symbol | Compare basis |
|----------|--------|----------------|
| Tube-side HTC | h_i | LIT/COM outer or inner — **frozen per bench row** |
| Shell-side HTC | h_o | same |
| Wall + fouling R | R_wall, R_fi, R_fo | same |
| Overall U, UA | U, UA | Area basis stated (outer vs inner) |
| Duty | Q | same |
| Outlet T | T_tube,out, T_shell,out | same |

| ε class | Threshold (proposal, freeze) | Basis |
|---------|------------------------------|-------|
| ε_U | **2% relative** | Charter §4.3 default |
| ε_Q | **1% relative** + 1 W abs | Align V08 duty tolerance where stricter |
| ε_T_out | **0.1 K absolute** (water near 300 K) | Charter §4.3 |
| ε_h (correlation) | **5% relative** on h_i, h_o unless LIT cites tighter | TASK-019 annulus basis precedent |

**A3_REFERENCE_READY:** `PARTIAL` — matrix frozen; numeric LIT/COM values pending BENCH completion (§5).

### 4.5 A4 — Hydraulic audit

| Quantity | Scope | ε_Δp (frozen) |
|----------|-------|----------------|
| Tube bundle friction | Internal | max(**50 Pa**, **5% rel**) per segment |
| Tube local losses | Internal (experimental K labeled) | same; K uncertainty documented (G-07) |
| Shell segments | Internal | same |
| Nozzle losses | Internal | same |
| **Full path** tube side | Nozzle + bundle + headers | **Separate column** — never mix with internal-only LIT |
| **Full path** shell side | same | same |

**Prohibited:** hydrostatic proof test Δp as operating benchmark (charter §4.4).

**A4_REFERENCE_READY:** `PARTIAL` — segment registry per BENCH; numbers pending.

---

## 5. Independent benchmark registration (BENCH-001 … 003)

| ID | Status | Intended source class | Purpose |
|----|--------|----------------------|---------|
| BENCH-001 | `REGISTRATION_INCOMPLETE` | `LIT` — TEMA / Kern shell-tube worked example (water-water, 1 shell pass) | A3 + A4 full device |
| BENCH-002 | `REGISTRATION_INCOMPLETE` | `LIT` — textbook STHE example with explicit Δp breakdown | A4 emphasis |
| BENCH-003 | `REGISTRATION_INCOMPLETE` | `LIT` preferred; `COM` optional if owner exports | Cross-check U,Q at off-design point |

### BENCH-001 (shell-tube, not double-pipe)

| Field | Value |
|-------|-------|
| **Note** | `tests/golden/double_pipe_rating/case_01_*` is **double-pipe** topology — **excluded** from V08 ST kernel benchmarks (wrong geometry class). |
| **Target source** | Owner-nominated TEMA or Kern **shell-and-tube** example with full geometry + duty + Δp |
| **Missing for freeze** | Tube OD/ID, pitch, shell ID, length, baffle count/spacing, nozzle IDs, exact literature page + table ids, independent h and Δp numbers |
| **Transcription identity** | SHA256 of source PDF page image + witness row (to be filed under `docs/tasks/evidence/` when available) |

### BENCH-002

| Field | Value |
|-------|-------|
| **Target** | Second `LIT` case with **unequal** mdot (supports P5 validation traceability) |
| **Missing** | Complete published input deck |

### BENCH-003

| Field | Value |
|-------|-------|
| **Target** | Third case — low approach or high P (supports A2 boundary) |
| **COM path** | If used: software name, version, correlation flags, export checksum — optional per CG-3 |

**INDEPENDENT_BENCHMARK_COUNT:** `3` registered slots; **`0` with complete numeric reference rows** (honest gap).

---

## 6. Accuracy threshold register (five ε classes)

| Class | ID | Typical use | Frozen default | Must not confuse with |
|-------|-----|-------------|----------------|------------------------|
| 1 | ε_solver | Iteration / bisection on Q | `Q_RELATIVE_TOL` 1e-6; `Q_ABSOLUTE_TOL_W` 1 W | Device prediction accuracy |
| 2 | ε_energy | Enthalpy closure | 1e-4 rel + 10 W abs | LIT Q match |
| 3 | ε_analytical | A1 toys | Same as ε_solver on Q; 0.1 K on T | Engineering correlation error |
| 4 | ε_model | h, U, F vs LIT | §4.3–4.4 | Solver tolerance |
| 5 | ε_bench | Full BENCH A3/A4 | Per-source cited band or charter default | Internal-only Δp vs full path |

All thresholds in this annex are **proposals** subject to owner sign-off on BENCH transcriptions; stricter LIT cited bands take precedence (charter §4).

---

## 7. P4–P7 positive-case pre-registration (V09-06 execution; inputs frozen here)

**Anti-gaming:** cases derived from **engineering feasibility** and charter bands — not from solver outputs. Final PASS requires ≥1 hard-qualified candidate each (V09-06); V09-03 provides search only.

| ID | Distinction | Proposed duty / thermal band | Flow / mdot | ΔT / approach | Geometry / Δp stress | Feasibility basis |
|----|-------------|------------------------------|-------------|---------------|----------------------|-------------------|
| **P4** | Duty band | **190 kW** target (180–200 kW class) | Mirror P2/P3 water-water SI envelopes | Similar to P2 (220 kW class) hot/cold band | Standard V08 hard Δp limits from charter fixtures | Scaled from admissible P2 fixture family; thermal-only feasibility before geometry freeze |
| **P5** | Flow imbalance | **220 kW** class duty | **Shell mdot 15% lower** than symmetric P2 baseline (tube mdot nominal) | Same inlet T as P2 alt | Same geometry envelope as P2 | Unequal C_min/C_max → exercises F(P,R) and hydraulic shell path |
| **P6** | Approach / ΔT | **200 kW** | Symmetric mdot | **Reduced hot inlet** (wider approach, T_hot,in − T_cold,in ≈ 25–30 K band — exact SI in fixture file at freeze) | Same | Low LMTD / high P stress for F model |
| **P7** | Δp + structure | **220 kW** | Nominal | Nominal P2-like | **Tight** `allowable_shell_pressure_drop_pa` / `allowable_tube_pressure_drop_pa` at **80%** of P2 qualified candidate typical (exact values in fixture at freeze); **max shell length** cap if catalog allows | Exercises hydraulic feasibility without expanding V09-03 search enumeration |

**Deliverable for V09-06:** four JSON fixtures under `tests/fixtures/` (names TBD) with checksum witnesses — **not committed in this annex-only step**.

**P4_P7_PRE_REGISTERED:** `true` (intent and bands frozen; numeric fixture files pending).

---

## 8. Task gap ownership (G-05, G-06, G-07, G-11)

| Gap | Owner | Annex disposition |
|-----|-------|-------------------|
| G-05 F model | V09-02 | §2 proposal; implementation blocked on LIT grid |
| G-06 U/UA semantics | V09-02 | Outer-area U labeled; A3 per-bench basis column |
| G-07 Local K experimental | V09-02 doc + V09-03 | Remains experimental; exports must carry assumption flag |
| G-11 Outlet pressure domain | V09-02 | Document tube vs shell inlet P domains in DTO warnings |
| 330 kW joint search | **V09-03** | No expansion in V09-02 |
| A5 device | — | `NOT_EVALUATED` |

---

## 9. External data gaps and user-supplied materials

| Priority | Material | Why |
|----------|----------|-----|
| P0 | TEMA (or Kern) **1-shell-pass F-chart** PDF with edition + figure id | A2 + F implementation |
| P0 | One complete **shell-and-tube** published example (geometry + Q + h + Δp) | BENCH-001 |
| P1 | Second ST example (flow imbalance) | BENCH-002 |
| P1 | Third example (low approach or vendor export) | BENCH-003 |
| P2 | Optional HTRI/STHE export with version metadata | BENCH-003 COM path |

**USER_DATA_REQUIRED:** `TEMA_F_CHART_EDITION`, `BENCH_LIT_SHELL_TUBE_EXAMPLE_1`, `BENCH_LIT_SHELL_TUBE_EXAMPLE_2`, optional `BENCH_COM_EXPORT_3`.

---

## 10. Model implementation order and stop conditions

| Step | Gate | Stop if |
|------|------|---------|
| 1 | Owner approves this annex R1 | — |
| 2 | Transcribe LIT F-grid + BENCH-001 minimum | Missing P0 materials |
| 3 | Implement `F_TEMA_STD1S_PR_V09-02` + blocks | A2 harness fails on LIT points |
| 4 | A1 harness + naming fix for counterflow toy | ε breach without charter amendment |
| 5 | BENCH-002/003 transcription | Do not invent numbers |
| 6 | A3/A4 per-bench CI shards | Any bench row compares wrong Δp basis |
| 7 | `MODEL_IMPLEMENTATION_AUTHORIZED=true` PR | Separate from this annex |

**Termination (V09-02):** A1–A4 PASS on ≥3 complete BENCH rows per charter; G-05 closed; annex R2 supersede only via charter amendment.

---

## 11. Prototypes type boundary (disclosure)

V09-01 official `hexagent.engineering_compute` does **not** type-check `prototypes.*` in strict mypy CI. Legacy prototype modules retain technical debt; V09-02 kernel work remains in audited prototype/hexagent paths with regression shards unchanged until intentional edits.

---

## 12. Annex provenance

| Item | Value |
|------|-------|
| **Authoring task** | `V09-02-ENGINEERING_MODEL_AND_INDEPENDENT_ACCURACY_VALIDATION` (prep) |
| **Parent charter** | R2 frozen on main `a60efc51…` |
| **Engineering smoke after V09-01 merge** | `uv run pytest tests/prototypes/test_v09_01_official_compute_cross_entry.py -q` (to run on main post-CI) |

**Document SHA256:** `353fa181d21ee82320c5076175eb54c05c495b96881d2ea0f77ac5753fd88e04`