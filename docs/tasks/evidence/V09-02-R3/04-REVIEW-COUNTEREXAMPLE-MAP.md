# Independent-review counterexample closure

Each case enters `build_report` through an isolated execution directory. A technical rejection is required for items 55-74. Item 75 must keep technical passage and leave engineering approval false.

| ID | Injected fault | Required result | Pytest |
| --- | --- | --- | --- |
| 55 | A3 EXECUTION_ID from another batch | technical gate rejects | `test_55_a3_execution_id_from_another_batch` |
| 56 | BENCH-001 Q actual set to 0, PASS summaries retained | A3 recomputation fails | `test_56_a3_bench001_q_zero_keeps_pass_summaries` |
| 57 | A4 REFERENCE_DIGEST replaced | A4 authority check fails | `test_57_a4_reference_digest_wrong` |
| 58 | R0 nonzero exit, witness still PASS | R0 exit code enforced | `test_58_r0_nonzero_exit_with_historical_pass_witness` |
| 59 | approval package exit 0, file absent | technical gate rejects | `test_59_approval_package_exit_zero_without_file` |
| 60 | approval package JSON corrupt | technical gate rejects | `test_60_approval_package_json_corrupt` |
| 61 | engineering regression `cases={}` | regression completeness fails | `test_61_engineering_regression_cases_empty` |
| 62 | P1_250kW missing | regression completeness fails | `test_62_engineering_regression_missing_p1` |
| 63 | cross-entry matrix keeps only 9 results | exact 18 check fails | `test_63_cross_entry_matrix_only_nine_results` |
| 64 | G06 `bench_rows=[]` with CLOSED status | G06 recomputation fails | `test_64_g06_empty_bench_rows_with_closed_status` |
| 65 | Task027 blocked and Task029 declared successful | status contradiction blocks | `test_65_task029_declared_success_while_task027_blocked` |
| 66 | Task174 actual RuntimeError, locator still known topology | actual record wins | `test_66_task174_runtime_error_not_masked_by_locator` |
