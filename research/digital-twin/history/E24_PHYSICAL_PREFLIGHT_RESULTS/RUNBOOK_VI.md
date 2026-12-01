# Runbook E24

Offline verification:

```text
python -X utf8 -m unittest discover -s E24_PHYSICAL_PREFLIGHT_RESULTS/TESTS -v
python -X utf8 E24_PHYSICAL_PREFLIGHT_RESULTS/TESTS/test_e24_production_contract.py -v
python -X utf8 E24_PHYSICAL_PREFLIGHT_RESULTS/SOURCE/prepare_registration.py --out E24_PHYSICAL_PREFLIGHT_RESULTS/TEST_RESULTS/registration_rebuilt
python -X utf8 E24_PHYSICAL_PREFLIGHT_RESULTS/SOURCE/campaign_executor.py --manifest E24_PHYSICAL_PREFLIGHT_RESULTS/QUALIFICATION/CAMPAIGN/REGISTRATION/manifest.json --out E24_PHYSICAL_PREFLIGHT_RESULTS/TEST_RESULTS/plan_run
```

The executor command without `--execute` is plan-only. After a valid snapshot, finalize with:

```text
python E24_PHYSICAL_PREFLIGHT_RESULTS/SOURCE/finalize_registration.py --registration E24_PHYSICAL_PREFLIGHT_RESULTS/QUALIFICATION/CAMPAIGN/REGISTRATION/manifest.json --snapshot E24_PHYSICAL_PREFLIGHT_RESULTS/PREFLIGHT/snapshot.json --operator-config E24_PHYSICAL_PREFLIGHT_RESULTS/QUALIFICATION/operator_config_template.json --out E24_PHYSICAL_PREFLIGHT_RESULTS/QUALIFICATION/finalized_manifest.json
```

Then verify source/trace hashes and create an authorization restricted to Q01. E24 did not run workload, mutation, Prometheus query or kubectl against the cluster.
