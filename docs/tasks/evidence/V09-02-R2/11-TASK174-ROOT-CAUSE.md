# Task174 root cause

## Live status

- TASK174_STATUS: BLOCKED
- Exception: `ValueError: candidate TASK171 blocked: UNSUPPORTED_TOPOLOGY:configuration`
- Classification: KNOWN_CAPABILITY_LIMITATION
- The live classifier re-called `materialize_candidate_task171` during execution `r2-full-gate-20261219d`.

## Source of the exception

`materialize_candidate_task171` raises `ValueError` when Task171 returns a blocker. The blocker is produced by native topology replay in `src/hexagent/exchangers/shell_tube/segmented_thermal_state_topology/native.py`.

That replay admits only:

- shell type `E`
- construction family `FIXED_TUBESHEET`
- `shell_pass_count == 1`
- `tube_pass_count == 1`

Any other configuration raises `UNSUPPORTED_TOPOLOGY` with field `configuration`.

## Applicability

- IEC-BENCH-002 is a two-tube-pass geometry.
- IEC-BENCH-003 is a four-tube-pass geometry.
- Task171 and Task174 multipass admission was not extended in this round.
- Formal topology admission rules were not changed.

## Downstream impact

- Task174 remains BLOCKED. The status is not rewritten to SUCCESS.
- BENCH-002 official fixed-geometry hydraulic closure used the limited Churchill path and recorded `official_hydraulic_closure.full_path_pass=true` and `rating_hydraulic_full_path_pass=true`.
- Producer `hydraulic_full_path_pass` remains false because the Task027/Task029 producer path stays blocked (`TUBE_SIDE_REPLAY_FAILED`).
- TASK027_TRANSITIONAL_POLICY remains BLOCKED.
- TASK029_FORMAL_SUCCESS remains false.
- An unexpected Task174 exception that is not this topology blocker is classified as `UNEXPECTED_OR_UNCLASSIFIED_FAILURE` and fails the technical gate.

## Classification rule used

Known limitation requires all of:

- status BLOCKED
- blocker `TASK174_MATERIALIZATION:ValueError`
- message containing `UNSUPPORTED_TOPOLOGY:configuration`

Otherwise the result is an unclassified failure.
