# R8 merge-ref CI failure

Run `53187458016` on commit `d88eb01ebd6e0846d52b6dcc9b9d27cad840a8c4` failed in `shard-merge-ref` for the official compute cross-entry shard.

The merge-preview checkout SHA differed from the pull-request head. The approval gate still compared `REVIEWED_SOURCE_COMMIT` with report `HEAD_SHA`, which is the checkout commit. Positive isolated approvals then failed with `APPROVAL_PACKAGE_REQUIRED_FIELD_MISMATCH`. End-to-end receipts that still bound `APPROVED_COMMIT_SHA` to the checkout commit failed earlier with `APPROVAL_HEAD_MISMATCH`.

The gate now compares the reviewed source commit with the reviewed source commit. Receipts bind to the reviewed source commit. Execution identity remains the checkout commit.

Run `53197674133` on commit `a660a3bd083cad1041d33ece145a37dff208cbec` failed the same merge-ref shard on two stale-receipt checks. Those checks re-verified the receipt against report `HEAD_SHA`, which is the merge-preview checkout. The receipt is bound to the reviewed source commit, so the check reported `APPROVAL_HEAD_MISMATCH` before the evidence-digest mismatch. The stale-receipt verification now uses `REVIEWED_SOURCE_COMMIT`.
