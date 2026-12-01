# Source changes and provenance

At-run source hashes are pinned in `R31_FIRST_HOLD_REGISTERED.json`. The exact at-run `r30_remote_backend.py` bytes are preserved as `AT_RUN_r30_remote_backend.py` and match its registered SHA-256 `1cef99367f21b5166f06c02672583ff0e349d6b91f2ab556fd141958a6e5b417`.

- `E24_PHYSICAL_PREFLIGHT_RESULTS/SOURCE/measurement.py`: final ingestion uses `dispatch_events.csv` when present; historical files retain labeled worker-start lag semantics.
- `E24_PHYSICAL_PREFLIGHT_RESULTS/SOURCE/campaign_executor.py`: admission accepts an injected request calculator while default E24 behavior remains unchanged.
- `research/r30_physical_qualification/integrated_pipeline.py`: exact-UID admission; independent actual-usage-plus-request headroom; action intent, fresh resourceVersion compare-and-swap rollback, bounded restore convergence, full Pod lifecycle samples, partial evidence copy, aligned export for successful R31 receipts.
- `research/r30_physical_qualification/r30_remote_backend.py`: raw trigger status preservation and loadgen-host D0/D1 collector integration. After this attempt, a prospective fix accepts `STOPPED_VERIFIED` only with final receipt present, owner dead and recorder closed. It was **not** used by the failed attempt.
- `load-testing/locustfile.py`, `load-testing/workload_measurement_contract.py`, `research/r30_physical_qualification/r30_remote_runner.py`: pre-existing R30 v2 dispatch-time lag contract reused; remote bundle v2 staged with 11/11 SHA-256 matches.

Validation: 20 integrated pipeline tests, six workload contract tests, one final dispatch ingestion regression test; dry-run trace match and read-only remote backend gates passed before launch. Admission validation showed scheduled full-Pod placement and operational headroom, UID drift rejection, and high-usage rejection. The prospective terminal fix passed its new test after the failed run.

## Prospective frontend UP integration

Before the approved UP, `integrated_pipeline.py` gained R31 source/reference pin checks and fresh prelaunch gates. The action admission now reserves the target allocation before writing and requires a post-ACK readiness snapshot; ownership-safe rollback accepts an owned Pending Pod while checking fresh resourceVersion, UID, template, HPA and full baseline. `test_integrated_pipeline.py` and `test_r31_up_safety.py` cover these paths. `review_posthoc_reference.py` pins the original HOLD evidence without changing its FAILED/NO-GO classification. After the UP abort, `align_d0_d1.py` accepted explicit partial run/output/cut arguments for descriptive alignment; it did not change runtime measurement or the registered manifest. Final local checks: 21 integrated, six measurement-contract, two UP safety and one dispatch-ingestion tests passed.
