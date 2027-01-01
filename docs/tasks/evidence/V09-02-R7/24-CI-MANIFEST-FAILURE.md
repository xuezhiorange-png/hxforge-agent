# CI manifest failure on `9eb25805`

Run `53145853809` failed `parse-manifest` and `verify-manifest`.

```
test file ownership mismatch; missing=['tests/evidence/test_v09_02_r7_approval_and_execution.py'], stale=[]
```

The R7 test file is now registered in `ci-shard-manifest.yml` on the same shard as the other V09-02 evidence tests.
