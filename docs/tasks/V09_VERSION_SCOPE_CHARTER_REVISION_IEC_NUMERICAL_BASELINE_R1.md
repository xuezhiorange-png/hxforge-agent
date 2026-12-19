# V09 charter revision — IEC numerical baseline

Status: recorded from the consolidated engineering decision for
`V09-02-THERMAL_HYDRAULIC_ACCURACY_AND_G06_CLOSURE`.
This record does not open V09-03, does not authorize merge or release, and
does not replace the frozen charter text in
`docs/tasks/V09_VERSION_SCOPE_AND_ACCEPTANCE_CHARTER_R2.md`.

## Decision

The three revised IEC geometries are the accuracy baseline. The independent
IEC calculation is the same-basis numerical check for the official algorithm.
The original sealed files under `docs/tasks/evidence/iec/` stay unchanged.

Agreement between the independent calculation and the official algorithm is a
numerical check on shared inputs. It is not a claim of measured-equipment
prediction accuracy, and it is not a code-compliance claim.

## Acceptance count

A bench passes only when every required quantity for that `BENCH_ID` passes.

A3 required quantities: tube-side coefficient, shell-side coefficient, wall
resistance, both fouling resistances, overall coefficient, UA, duty, and both
outlet temperatures.

A4 required quantities: tube internals, shell internals, four nozzle segments,
the tube-side return term, and both full-equipment pressure drops.

The existing thermal relative limit of 0.01 and the hydraulic rule
`max(50 Pa, 5% relative)` are unchanged. Outlet temperature uses the charter
absolute limit of 0.1 K. A PASS-row count is not the acceptance result. All
three benches must pass together.

## Return loss

One tube pass has no tube-side turn. Two passes have one turn. Four passes
have three turns. The turn count is `tube_pass_count - 1`.

K = 4, 6, and 8 are not admitted as universal constants. No return-bend table
is in this repository. Each turn uses the disclosed R27B mid-band assumption,
with that scenario's low and high values as the uncertainty band. The term is
not a measured coefficient. Entrance, exit, channel-head, and nozzle losses
remain separate and are not added again inside the return term.

## Churchill 1977

The existing Darcy implementation is admitted only for single-phase ordinary
water, a circular tube, and the open interval 2000 < Re < 4000, after the
independent numerical cross-check. IEC-BENCH-002 uses the Task027 smooth
roughness authority, relative roughness 0. The admission does not extend any
other correlation and does not make Churchill the Task027 laminar or turbulent
authority.
