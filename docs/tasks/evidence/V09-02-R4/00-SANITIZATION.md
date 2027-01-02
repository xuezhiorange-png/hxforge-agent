# Sanitization

Published JSON and logs replace local temporary directories with placeholders:

- `<HX_EVIDENCE_OUTPUT_DIR>`
- `<LOCAL_GATE_LOG_DIR>`
- `<ARTIFACT_DIR>`
- `<REPO>`
- `<R0_BASELINE_WORKTREE>`

`raw/` keeps the original execution files. `00-SANITIZATION.json` records the raw SHA-256, the published SHA-256, and whether sanitization changed the file.

No credentials, tokens, or approval records were added.
