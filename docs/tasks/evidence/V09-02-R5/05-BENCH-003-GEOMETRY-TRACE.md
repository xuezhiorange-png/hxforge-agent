# IEC-BENCH-003 geometry trace

## Layers

| Layer | Shell ID | Source |
| --- | --- | --- |
| FROZEN_REFERENCE_GEOMETRY | 0.520 m | `docs/tasks/evidence/iec/IEC-BENCH-003-reference.json` |
| Independent geometry supplement frozen scalar | 0.520 m | `docs/tasks/evidence/iec/IEC-BENCH-003-independent-geometry-supplement-r1.json` `geometry_scalars.shell_id_m` |
| AMENDED_CANDIDATE_GEOMETRY | 0.554 m | supplement `reference_geometry_amendment_candidate.shell_id_m` |
| Task168 / producer shell record | 0.554 m | `v09_02_fixed_producer_orchestration_v1.py` replaces `shell_inside_diameter_m` from the amendment candidate |
| Task022 live geometry | 0.554 m | `task022_geometry.shell_inside_diameter_m` |
| Task024 live geometry | 0.554 m | `task024_geometry.shell_inside_diameter_m` |
| EFFECTIVE_PRODUCTION_GEOMETRY | 0.554 m | producer candidate and Task022 |
| EFFECTIVE_SOLVE_GEOMETRY | 0.554 m | G06 collector reads Task022 after the rating path |
| REFERENCE_COMPARISON_GEOMETRY | 0.554 m | `docs/tasks/evidence/iec-amended-r3/IEC-BENCH-003-reference.json` |
| R4 G06 CLEAN/FOULED identity | 0.520 m | collector used `load_iec_fixed_geometry_spec`, which reads the frozen reference |

## Root cause

The production rating path already used the amended 0.554 m shell. The R4 G06 identity collector copied `spec.shell_id_m` from the frozen IEC reference. This was an evidence-collection error. Production formulas, reference geometry, and numerical benchmarks were not changed.

The production `geometry_identity_hash` covers `iec_id`, `physical_tube_count`, and `envelope_m` only. It does not cover shell diameter. The R5 evidence digest `EFFECTIVE_SOLVE_GEOMETRY` covers shell diameter, tube diameters, length, counts, baffle cut, and area.

The amended candidate remains unapproved engineering geometry. It is not a formal approval basis.
