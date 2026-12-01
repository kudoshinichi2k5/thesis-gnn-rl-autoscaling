# Local research handoffs

These versioned packages are research records, not the current deploy or training source. Keep new handoffs in the relevant group rather than at the repository root.

- [D3 telemetry and patch packages](d3/)
- [M7.3 measurement and replay packages](m7-3/)
- [Digital Twin audits and corrections](digital-twin/)
- [GAT-GRU and PPO 105D historical packages](gatgru-ppo105d/)
- [R30 qualification](r30-qualification/) and [R32 D1 VALID control](r32-control/)
- [V42 evaluation](v42/)
- [Old research notes](../../docs/research-history/)
- Historical helpers: [D3](../../research/local-tools/d3-legacy), [M7.3](../../research/m7-3/legacy-tools/), [PPO 105D](../../research/ppo105d/legacy-tools/). If using a helper that expects repo-relative inputs, invoke it from the repo root and pass the required input paths. No helper was run as part of this move.

[Root relocation manifest](ROOT_RELOCATION_2026-12-01.json) records original paths and SHA-256 hashes. Historical inventory files retain their original paths and are not rewritten.
