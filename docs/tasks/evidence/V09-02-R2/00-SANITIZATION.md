# Public evidence sanitization note

The repository is public. Review reports were scanned for credentials, tokens,
private keys, personal data, and internal environment paths.

No credentials, tokens, or private keys were found.

Internal absolute paths from the local execution environment were replaced in
the published copies. Numerical results, gate flags, hashes of registered
authority files, and pass/fail judgments were not changed.

| Original path | Published replacement |
|---|---|
| `/tmp/v09-r2-gate/out4` | `ISOLATED_EXECUTION_OUTPUT` |
| `/tmp/v09-evidence-wt` | `REPOSITORY_ROOT` |
| `/tmp/hxforge-r0-v08-l5hi4pd_` | `R0_BASELINE_TEMP` |
| `/opt/cursor/artifacts` | `LOCAL_ARTIFACT_DIR` |

Source files and `03-CANDIDATE.patch` were not rewritten. The candidate patch
SHA256 remains `a1aaa599f8deca192655f8560e16b73b92625798676899aa75ab5b6fc587ed03`.

The delivery request cited review-package ZIP SHA256
`e0c3db25c199a22dc232419653b21fd911f1c1270c8ad52466df7065ae725de8`.
That ZIP is not present in this environment. The complete local package rebuilt
from execution `r2-full-gate-20261219d` has ZIP SHA256
`1ffddc58a8a1d0b51cf2978e8d96d4090f473beb8bf0126fd3a1c04256101e65`.
Published files below are sanitized copies of that package.

## Original digests of files whose published copies were sanitized

- `01-BASELINE.json` original `456a39150a4a17303bcd0de997da93569962360db9f55fc47018926d039ffa36` published `228be1e2b0890294bafaf3a713b7caeb112b95345731bca6174e3225d015442d`
- `05-TECHNICAL-GATE-REPORT.json` original `70e814542ef9eb94ec1b4f77098799856001cbc5642f673a6005546d029b2782` published `cb76d2922d4a2c542ddec133658d34f9ff18e85a7c17bb389322a06ea29d3e8e`
- `12-REFERENCE-ISOLATION-AUDIT.json` original `cefb75e8698009d8ee12ffd1c9387d106a565529b80a8899f7242ea8c9fefc95` published `5394e93ff85d60296cd7018028c708d9c2e1c0704daf495e3f8271af418e044c`
- `13-NUMERICAL-DIFF.json` original `c8b5fd0980dc49cd38ae31d395f0418ee5c23fb545ee17229d5af02aaeb93c0d` published `f1f274c9f740ddfb679befd2294772ab66348c04b9b33992d55b785a14c15311`
- `15-TEST-LOGS/full-technical-gate.log` original `bcef1bb3ef0cbc5c4c986bf2ffb749a8ef9cf10b5723a1543f143b06ce35010d` published `9d814f0b1835e8fe875668d078db3cffaab82001ee8c540705f917632218f50c`
- `15-TEST-LOGS/independent-reference-execution.json` original `092b3a05f861436ff617bcd166fe317b2700eeea9adde2176f84cfbcc0e61340` published `37bb71252b53f00a73101ebc4416c735f294e43a32ce6d07ce9585e13a3409d1`
- `15-TEST-LOGS/r0-v08-exact-replay-witness.json` original `ceb1e78e494570ed992af45b04ba22b788ae1fdd5a7b20372a8e3a321761a36e` published `24f082a0ee4398d906e1e16895eeb058fc29e33245ce88006155f7e89450cceb`
- `15-TEST-LOGS/reference-regen/IEC-BENCH-AMENDED-MANIFEST.json` original `260e0e2b0a1452d67962c1ab958ea4073d5a3f7413ae8f12fbebe7e88130ab41` published `230b37410a741ff182a1fc9870943b733c4097862492e0e9241f19411e8b13be`

Unlisted published files kept their original bytes.
