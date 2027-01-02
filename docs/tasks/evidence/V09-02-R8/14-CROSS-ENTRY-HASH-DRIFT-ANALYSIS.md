# Cross-entry hash drift

R8 saved the canonical hash body, hash version, recorded hash, and recomputed hash for all 18 records.
Two repeat executions of the same inputs produced identical hashes and identical hash bodies.
15 hashes still differ from the R7 raw matrix. R7 did not store the hash body, so the historical changed field remains unrecovered.
The production hash algorithm was not changed.
