# V10 environment repair package

This package records the V10 preflight and supplies a simulator RPC observer
prototype plus a read-only readiness audit. It does not train PPO and does not
make the current GAT input contract ready.

## Run locally

```powershell
python -m pytest tests/test_rpc_telemetry_collector.py
python -m pytest tests/test_v10_training_readiness.py
python research/v10_environment_repair/training_readiness.py --zip <V10_CLOSED_LOOP_PREFLIGHT.zip> --out research/v10_environment_repair/readiness_recomputed.json
```

The ZIP-based audit requires the raw Kaggle preflight archive. That archive was
not present in the supplied kit or repository at integration time; the supplied
summary is preserved as `readiness_v10.json`.

`modeling-common/rpc_telemetry_collector.py` accepts only explicitly attributed
caller-to-callee events. It is deliberately not wired into the Kaggle notebook
or request-stage simulator yet: the verified source package/callsite provenance
and measurement mappings required for a valid integration are unavailable.
Its output is simulated telemetry, not Jaeger-equivalent data, and
`gat_input_ready` remains false.

## Status

**NO-GO for main predictive PPO.** See `feature_contract_audit.csv`,
`readiness_v10.json`, and the Vietnamese report in
`docs/V10_ENV_REPAIR_REPORT_VI.md`.
