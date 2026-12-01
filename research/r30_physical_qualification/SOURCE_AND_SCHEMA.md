# Source inventory and measurement contract

## Existing components

| Purpose | Existing source or evidence | Reuse decision |
|---|---|---|
| Native workload | `load-testing/locustfile.py`, `modeling-common/session_workload.py`, `load-testing/d3_locust_adapter.py` | Inspect and hash exact launcher before registration |
| D3 acquisition | `research/d3/d3_prospective_collection.py`, `load-testing/d3_remote_runner.py` | Reuse ownership and log contracts after fresh access |
| E21 preparation | `E21_PHYSICAL_IDENTIFICATION_EVIDENCE/MEASUREMENT_PROTOCOL/prepare_campaign.py` | Historical registration input |
| E22-E24 execution | `E22_MEASUREMENT_EXECUTION_READY/SOURCE/campaign_executor.py`, `E24_PHYSICAL_PREFLIGHT_RESULTS/SOURCE/campaign_executor.py` | Reuse snapshot/admission/receipt primitives; existing E24 scales before workload |
| E45/E44 accounting | `research/e46_r1_final_package/slo_accounting.py`, `research/e44_existing_intervention_slo/audit_e44.py` | Reuse operation-start cohort definition |
| E46-R1 timing | `research/e46_r1_final_package/e46_r1_executor.py`, `pilot_accounting.py` | Reuse timing idea; historical adapter has no live backend |

## Export contract (proposed; no rows generated)

One row per operation: `run_id, trace_sha256, event_hash, block_id, arm_id, operation_id, class, endpoint, start_epoch, end_epoch|null, status|null, error|null, unresolved, latency_ms|null`. Preserve operation starts as denominator. An unresolved operation has null latency and remains in the count. Offered work comes from native trace events; completed work comes from operation logs. These are separate columns.

One row per service and timestamp: `run_id, service, sample_epoch, cpu_usage_cores|null, cpu_request_cores|null, cpu_limit_cores|null, throttled_period_fraction|null, ready_replicas|null, available_replicas|null, desired_replicas|null, source_sample_epoch|null`. Resource cost is time integral of effective application Pod CPU requests while observed; do not replace it with CPU usage.

One row per action/Pod lifecycle event: `run_id, arm_id, service, requested_replicas, api_request_epoch|null, api_ack_epoch|null, pod_ready_epoch|null, deployment_available_epoch|null, pod_last_not_ready_epoch|null, pod_termination_epoch|null, restore_ack_epoch|null, restored_epoch|null`. Missing receipt remains null. Preserve raw timestamp domain and clock error bounds.

One aligned window row: `run_id, class|null, window_start, window_end, offered_operations, started_operations, completed_operations, errors, unresolved, observed_p95_ms|null, modeled_p95_ms|null, cpu_request_core_seconds|null, cpu_usage_core_seconds|null, quality_flags`. Aggregate and class-aware views derive from the same raw operations. Do not equate modeled and observed latency.

## Campaign skeleton requiring fresh preflight and owner registration

Q qualifies native trace, clocks, logs, safety and telemetry with HOLD only. I uses registered matched HOLD/UP/DOWN arms, counterbalanced across repeated blocks and low/near-capacity regimes after admission. V uses held-out trace blocks excluded from fitting and selection. Optional factorial arms require evidence of complementarity and separate registration. Exact arm count, trace identities, allocations, thresholds, ordering, washout and commands are **unregistered** until fresh preflight and owner review are available. This is a staged design from the supplied R30 protocol, not authorization to execute.
