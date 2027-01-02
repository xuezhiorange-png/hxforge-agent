# Engineering approval decisions

This round does not grant formal freeze, Ready, Merge, Release, or V09-03 authority.
No engineering approval record was created.

Live gate execution `r4-full-gate-20270101b`:

- NUMERICAL_COMPARISON_PASS=true
- TECHNICAL_EVIDENCE_GATE_PASS=true
- ENGINEERING_APPROVAL_GATE_PASS=false
- FINAL_ACCEPTANCE_GATE_PASS=false
- ENGINEERING_APPROVAL_BLOCKERS: APPROVAL_RECORD_MISSING

Approval source checks now require a concrete record identifier and a local authorization record with a record id, task id, and authorization basis. A `github:` or `https://` prefix alone is not sufficient. Timestamps must include a timezone and must not be more than 300 seconds ahead of the verifying clock.

A receipt that fails validation does not publish its declared grants as obtained authorizations. Declared, verified, and missing authorizations are recorded separately.

The approval package must agree with the receipt, the reviewed commit, and the live evidence digest. A package digest mismatch returns `APPROVAL_EVIDENCE_DIGEST_MISMATCH`.

## Official multipass return-loss basis

The official equipment pressure path continues to use the disclosed R27B mid-band assumption:

- formal coefficient: `mid_band`, `K_per_turn=0.55`
- sensitivity range: `0.45` to `0.65`

K4/K6/K8 remain historical experimental assumptions.

## Known capability limits retained

- TASK027_TRANSITIONAL_POLICY=BLOCKED
- TASK029_FORMAL_SUCCESS=false
- TASK174 remains a known multipass topology limitation only when the actual calculation record contains `UNSUPPORTED_TOPOLOGY:configuration`

## Items that already have effective authorization

None of the formal engineering approval items has a current owner approval record.
