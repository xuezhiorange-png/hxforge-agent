# Cross-entry hash drift

`canonical_result_hash` is computed from the official engineering body: schema version, case id, input hash, authority ids, candidate-space hash, compute status, feasibility class, input validity, validation blockers, warnings, normalized input snapshot, compute config, property-provider identity, structural candidates, qualified ids, case aggregates, provenance, and kernel report hash.

From R4 to R5, and again from R5 to R6, 15 matrix records changed only `canonical_result_hash` and `field_parity_key`. N1 hashes stayed the same. Recorded candidate counts, qualified ids, feasibility class, compute status, kernel report hash, and normalized input hash did not change.

The hash body fields that are not copied into the matrix were not retained by the R5 delivery, so the first changed hashed field cannot be recovered from the stored matrix alone. A current P220 CLI recompute with `max_candidates=32` matches the R6 matrix hash. Two immediate CLI reruns produced the same hash.

This drift is not treated as a change in the recorded engineering comparison fields. It does mean the stored hash is not a stable historical fingerprint across executions unless the full hash body is retained.
