# P2 — TRAIN-only diagnostics (NOT a gate PASS)

- TRAIN: 11 runs / 2320 ticks; D1 actions: 33, D2 Pilot actions: 12.
- Snapshot availability: 99.5%; requires freshness/clock review before policy deployment.
- TEST/VALIDATION source files not read. No parameters were fitted.

## Lag diagnostics: ON/OFF server-p95

| Past RPS lag | Median Spearman (run-wise) | Independent runs |
|---|---:|---:|
| 0s | 0.294 | 3 |
| 10s | 0.115 | 3 |
| 20s | -0.010 | 3 |
| 30s | 0.028 | 3 |
| 60s | 0.038 | 3 |

Spearman associations are not causal and do not prove a new model improves SLO.

## Next implementation gate

Use TRAIN grouped cross-validation, estimate measurement alignment, then patch dynamics/latency. Preserve original validation thresholds and sealed TEST; compare the frozen candidate once.
