# Concentrated engineering approval decisions

This round does not grant formal freeze, Ready, Merge, Release, or V09-03 authority.
Technical verification was executed without a human approval record.

Gate result from execution `r2-full-gate-20261219d`:

- NUMERICAL_COMPARISON_PASS=true
- TECHNICAL_EVIDENCE_GATE_PASS=true
- ENGINEERING_APPROVAL_GATE_PASS=false
- FINAL_ACCEPTANCE_GATE_PASS=false
- ENGINEERING_APPROVAL_BLOCKERS: APPROVAL_RECORD_MISSING

Charter R2 section 4 states that external reference data, epsilon thresholds, and calculation basis shall be frozen before the corresponding model code development begins. No owner freeze record exists. This package does not invent one. Formal accuracy acceptance remains false.

## 1. IEC amended three-bench reference geometry admission

- Engineering basis already obtained: frozen original IEC books remain unchanged; amended R3 books and JSON remain the scoring authority; isolated regeneration matched worksheet content, formulas, and numerical payload.
- Current recommendation: admit the amended R3 geometry as the independent reference for same-basis comparison, without replacing original frozen IEC files.
- If approved: scoring may continue to use iec-amended-r3 as the registered amended authority.
- If not approved: amended comparison remains a technical candidate result and cannot become formal admission.
- New authorization required: yes. `iec_final_admission_authorized` is false.

## 2. IEC same-basis independent numerical comparison scope

- Engineering basis already obtained: A3 30/30 and A4 27/27 independent judgments passed against iec-amended-r3 using the candidate bands. Same-basis comparison is not device prediction accuracy.
- Current recommendation: accept the same-basis numerical comparison as a technical evidence result only.
- If approved: the comparison scope can be cited as the reviewed numerical baseline.
- If not approved: NUMERICAL_COMPARISON_PASS remains a technical result and is not formal accuracy acceptance.
- New authorization required: yes. `iec_same_basis_numerical_baseline_approved` is false.

## 3. A3/A4 formal threshold freeze

- Engineering basis already obtained: candidate register `docs/tasks/evidence/candidate/V09-02-accuracy-threshold-register-candidate-r1.json` keeps the previous candidate bands and sets `ACCURACY_THRESHOLD_FREEZE_AUTHORIZED=false`.
- Current recommendation: do not freeze in this round. Keep the candidate bands unchanged.
- If approved: formal accuracy acceptance can be evaluated against a frozen register.
- If not approved: A3/A4 remain technical comparisons; `FORMAL_ACCURACY_ACCEPTANCE_PASS` stays false.
- New authorization required: yes. Threshold freeze is not authorized.

## 4. Pre-development threshold-freeze procedure gap

- Engineering basis already obtained: Charter R2 section 4 requires freeze before model-code development. Historical registers record freeze unauthorized. No pre-development freeze record was found or created.
- Current recommendation: record the gap as an approval blocker for formal acceptance. Do not lower the charter requirement.
- If approved with a documented disposition: the owner can close the procedure gap without rewriting historical evidence.
- If not approved: formal V09-02 accuracy acceptance stays blocked even if the technical gate passes.
- New authorization required: yes. This is a charter disposition, not a technical recompute.

## 5. Limited Churchill applicability domain

- Engineering basis already obtained: CHURCHILL_1977_UNIVERSAL, Darcy convention, single-phase ordinary water, circular tube, 2000 < Re < 4000, BENCH-002 smooth roughness 0. Independent cross-check max relative delta 1.394665630845160667363260777E-7 against limit 0.000001. Official fixed-geometry path passed.
- Current recommendation: keep the limited domain. Do not promote Churchill to a general Task027 replacement.
- If approved: the limited path can be cited as an admitted BENCH-002 closure under the stated envelope.
- If not approved: BENCH-002 official limited-path acceptance cannot be treated as owner-admitted, while Task027 remains BLOCKED.
- New authorization required: yes for formal admission. Technical limited-domain verification already ran. `TRANSITIONAL_MODEL_PRODUCTION_AUTHORIZED` remains false.

## 6. R27B return-loss assumption and scope

- Engineering basis already obtained: disclosed lumped return K values IEC-ASSUMED-TEMA-RETURN-HEAD-K4, IEC-ASSUMED-2P-RETURN-K6, IEC-ASSUMED-4P-RETURN-K8. Production Task028 still reports UNSUPPORTED_COMPONENT for those members. Return term is in the admitted equipment path for the official IEC closure disclosure.
- Current recommendation: keep the disclosed assumption; do not treat K468 constants as universal.
- If approved: the return term can be admitted as a reviewed Task028 component within the disclosed IEC scope.
- If not approved: return-loss admission stays a proposal; A4 does not count the experimental return term as a pass basis beyond the current official closure already executed.
- New authorization required: yes. `production_authorized` is false.

## 7. Task171/Task174 multipass capability boundary

- Engineering basis already obtained: live Task174 call returned BLOCKED with `UNSUPPORTED_TOPOLOGY:configuration`. Native replay requires one shell pass and one tube pass. BENCH-002 is two tube passes. BENCH-003 is four tube passes.
- Current recommendation: classify as KNOWN_CAPABILITY_LIMITATION. Do not extend topology admission in this round. Do not rewrite BLOCKED to SUCCESS.
- If approved: later work may extend multipass support under a separate authorization.
- If not approved as a known limitation: the BLOCKED status still stands; it is not converted into a successful Task174 result.
- New authorization required: yes, only if multipass support is to be added. This round does not request that extension.

## 8. G06 final engineering recognition

- Engineering basis already obtained: CLEAN x 3 and FOULED x 3 were re-solved. G06_STATUS=CLOSED. CLEAN uses original/Task037 zero fouling. FOULED uses the G06 sensitivity supplement 0.0001 inside and 0.0002 outside, which is not the original bench fouling. BENCH-002 original disclosed fouling is 0.0001/0.0001. BENCH-001 and BENCH-003 original fouling is 0/0.
- Current recommendation: accept the thermal G06 verification as technically closed, pending owner recognition.
- If approved: G06 can be recorded as engineering-recognized.
- If not approved: technical CLOSED status remains, and formal G06 recognition stays open.
- New authorization required: yes for final engineering recognition.

## 9. Candidate source and engineering-evidence identity binding

- Engineering basis already obtained: candidate patch, source files, execution id `r2-full-gate-20261219d`, and authority hashes are recorded in this package. Remote PR head remains `4f7cdc1d9823d2234d91306698bf4ac06da554fe`. No commit or push was made.
- Current recommendation: bind any later approval receipt to the candidate patch SHA256, baseline head, threshold-register digest, and reference digest.
- If approved: a later receipt can pass only when those digests match.
- If not approved: ENGINEERING_APPROVAL_GATE_PASS stays false.
- New authorization required: yes. No approval receipt is present.

## Items that already have effective authorization

None of the nine items above has a current owner approval record. Existing frozen original IEC files, A1/A2 frozen evidence, Golden files, and the R0 pinned hash were verified unchanged. Those frozen identities do not need a new freeze request. They do need to remain unmodified.
