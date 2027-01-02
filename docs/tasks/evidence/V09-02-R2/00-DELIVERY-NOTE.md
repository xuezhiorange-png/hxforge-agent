# V09-02 R2 GitHub evidence delivery

This directory is the public review package for Draft PR #330.

- Baseline HEAD before this delivery: `4f7cdc1d9823d2234d91306698bf4ac06da554fe`
- Candidate patch: `03-CANDIDATE.patch`
- Candidate patch SHA256: `a1aaa599f8deca192655f8560e16b73b92625798676899aa75ab5b6fc587ed03`
- Technical evidence gate from local execution `r2-full-gate-20261219d`: PASS
- Engineering approval gate: false (`APPROVAL_RECORD_MISSING`)
- Final acceptance gate: false
- Ready, merge, release, tag, and V09-03 remain unauthorized

Source remediation is in the formal source directories. This folder holds the
review matrices, reports, candidate patch, and sanitized logs.

The locked CI environment does not install `openpyxl`. Isolated reference
regeneration writes IEC workbooks, and the nested reference gate now fails
closed if that calculator cannot run. The evidence-gate job therefore runs
`uv run --locked --with openpyxl==3.1.5`. The lockfile is unchanged.

Formal engineering approval is not recorded here. No approval record was invented.
