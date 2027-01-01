# V09-02 R6 evidence and approval consistency

Baseline HEAD: `b34650fd6e4b8871f28fb3edc22f5fc8504eb5b2`
Reviewed source commit: `75cf8d4fbe2c54dee56d7d09ddfa6948e94f0596`
Local execution `r6-full-gate-20270101` completed without `--skip-slow`.

- TECHNICAL_EVIDENCE_GATE_PASS=true
- ENGINEERING_APPROVAL_GATE_PASS=false
- FINAL_ACCEPTANCE_GATE_PASS=false
- ENGINEERING_APPROVAL_BLOCKERS: APPROVAL_RECORD_MISSING

The approval package is finalized only after the technical gate. A technical failure cannot leave FINAL_ACCEPTANCE_RECORDED=true on disk.
IEC regenerated JSON and XLSX files are bound and independently compared with the registered amended references.
G06 geometry is taken from the producer object of the same rating call.
R5 raw copies lack R6 geometry and R0 node-list fields. Raw-copy tests complete those schema fields from the same recorded identities and a fresh collection of the R0 target, without changing numerical values.

No engineering approval record was created. Ready, merge, release, tag, threshold freeze, and V09-03 remain unauthorized.
