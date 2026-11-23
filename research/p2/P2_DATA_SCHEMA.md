# P2 cross-scenario data schema

## Immutable registry

`cross-scenario-intervention-registry-v1` contains study/plan/source hashes and
12 pair records. A pair binds `pair_id`, independent run ID, scenario,
multiplier, unique seed, AB/BA/A/A order, treatment levels, trace hashes and a
pair identity hash. Registration is create-only.

## Progress lifecycle

`cross-scenario-progress-v1` is atomically replaced and bound to the registry
hash. Valid states are `READY`, `MUTATING` and
`MANUAL_RECOVERY_REQUIRED`. Only `COMPLETE_RESTORED` results enter `completed`.
An existing output directory, partial export, registry mismatch or manual
recovery state blocks resume.

## Pair result

Required top-level fields:

```text
schema, study_id, pair_id, pair_identity_sha256, status, restored,
periods[2], censored, unfinished, dropped
```

Each period must bind its registered level and identical trace identity, raw
artifact manifest/hash, desired/READY/physical capacity evidence, clock bound,
offered/achieved counts and primary/secondary metrics. Promotion requires
`status=COMPLETE_RESTORED`, authoritative `restored=true`, exact order/trace
parity and zero censored/unfinished/dropped work.

## Analysis outputs

`analyze_cross_scenario.py` emits pair deltas, scenario summaries and explicit
exclusions. It bootstraps independent pairs, never requests/windows. With only
two treatment pairs per scenario, summaries are marked `DESCRIPTIVE_ONLY`;
placebo drift remains a separate column and is never pooled as treatment.
