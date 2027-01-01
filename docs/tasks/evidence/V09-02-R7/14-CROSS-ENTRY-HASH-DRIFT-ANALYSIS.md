# Cross-entry hash drift

The R7 matrix still records 18 cross-entry executions. Candidate counts, qualified ids, feasibility class, compute status, kernel report hash, and normalized input hash match the R6 raw matrix.

15 `canonical_result_hash` values differ from the R6 raw matrix. The matrix does not retain the full canonical hash body, so the changed hashed field cannot be recovered from the stored matrix. This is recorded as an unrecovered historical hash change, not as a confirmed root cause.
