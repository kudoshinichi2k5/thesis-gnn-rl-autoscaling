# E22 runbook (offline first)

From the extracted `E22_MEASUREMENT_EXECUTION_READY` directory:

```text
python SOURCE/prepare_registration.py
python SOURCE/factorial_analysis.py --self-test
python -m unittest discover -s TESTS -v
python SOURCE/campaign_executor.py --manifest REGISTRATION/manifest.json --out run_offline
```

The first three commands are offline. The executor command without `--execute` prints `OFFLINE_PLAN_ONLY` and performs no live call. Do not invoke `--execute` until a finalized manifest binds a verified context, namespace UID, server, deployment UID/resourceVersion snapshot, resource/placement proof, workload host, Prometheus endpoint, workload source hashes, safety rules and a separate operator authorization file. The authorization must explicitly set approved, allow_workload and allow_rollback, bind the manifest hash, expire in UTC, and identify context/namespace/server/namespace UID.

The read-only collector is available as:

```text
python SOURCE/measurement.py collect --authorize-read-only --prometheus <verified-prometheus> --namespace <verified-namespace> --start <epoch> --end <epoch> --out preflight.json
```

This command is a prepared interface only; no endpoint is verified in this package. `collect` does not mutate Kubernetes. Future live use requires separate explicit authorization and the context/namespace checks in the finalized executor manifest.

For measured arm summaries, run:

```text
python SOURCE/factorial_analysis.py --input measured_rows.json --manifest finalized_manifest.json --out factorial_effects.json
```

Never pass a raw arbitrary summary without the registered manifest. A retry must carry its predecessor attempt, exclusion reason and retry authorization ID. `RESTORE_UNCERTAIN`, stale metrics, dropped arrivals, censoring or failed acquisition stop the campaign and require manual reconciliation.
