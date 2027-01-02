# R4 correction map

Each diagnostic case was reproduced against the R3 gate before source changes. After remediation, each case enters `build_report(skip_slow=False)`. D21 and D22 also enter `main() --ci`.

| ID | Pre-fix result | R4 result |
| --- | --- | --- |
| D01 | technical accept | reject, `R0_COVERAGE_EMPTY` |
| D02 | technical accept | reject, `R0_REPLAY_NOT_EXECUTED` |
| D03 | technical accept | reject, `R0_HASH_FLAG_INCONSISTENT` |
| D04 | technical accept | reject, G06 energy residual |
| D05 | technical accept | reject, raw fouled duty |
| D06 | technical accept | reject, scenario identity |
| D07 | technical accept | reject, scenario bench identity |
| D08 | technical accept | reject, solve status |
| D09 | technical accept | reject, production producer |
| D10 | technical accept | reject, P250 feasibility |
| D11 | technical accept | reject, cross-entry hash parity |
| D12 | technical accept | reject, empty candidate |
| D13 | technical accept | reject, candidate count mismatch |
| D14 | technical accept | reject, Churchill `PARTIAL` |
| D15 | technical accept | reject, tube property invalid |
| D16 | technical accept | reject, limited Churchill unused |
| D17 | technical accept when the message was absent | reject, extra Task174 exception type |
| D18 | technical accept | reject, generator/disk conflict |
| D19 | technical accept | reject, frozen reference count |
| D20 | technical accept | reject, formula detail failure |
| D21 | technical accept, witness exit overwrote process exit | reject, process exit 1; `main() --ci` returns 1 |
| D22 | second run accepted stale outputs | reject, `SAME_BATCH_STALE_OUTPUT`; `main() --ci` returns 1 |
| D23 | binding still declared complete | approval reject, `APPROVAL_EVIDENCE_DIGEST_MISMATCH` |
| D24 | final acceptance true | approval reject, source unverifiable |
| D25 | final acceptance true | approval reject, future timestamp |
| D26 | final acceptance true | approval reject, package rejection |
| D27 | final acceptance true | approval reject, package HEAD mismatch |

Controls C01-C06 remain valid. C01 keeps technical passage with approval and final acceptance false. The isolated positive approval fixture grants final acceptance only inside the temporary test directory.

R3 tests 67-69 reject engineering approval. They do not require the technical gate to fail. A rejected receipt publishes no obtained authorization.
