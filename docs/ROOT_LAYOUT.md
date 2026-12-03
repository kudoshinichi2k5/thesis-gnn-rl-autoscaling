# Repository layout

The repository root keeps entry documentation and 13 purpose-based folders.

- Infrastructure: cluster-setup, k8s-manifests, monitoring-stack, terraform-openstack.
- Collection and inputs: load-testing, dataset, configs.
- Active modeling and evaluation: modeling-common, notebooks, research, tests.
- Supporting material: docs and artifacts.

Digital Twin history (E11–E25) is under research/digital-twin/history; researchers should use the active R30/R31/R34 builders for the current path layout. Historical capsules, data, and manifests were not rewritten to make old runs appear newly registered. Frozen scripts and manifests may refer to the old checkout layout; use the relocation map to reconstruct those original paths in a separate copy if reproducing a historical capsule. Prior live registrations and their source hashes remain historical; do not use them as authority to run against the reorganized checkout.

Handoffs and pilot archives are under artifacts/handoffs. Local evidence is under artifacts/local-evidence and local helper tools under research/local-tools. Old training notes and reports are under docs/research-history. See [old-to-new paths](ROOT_RELOCATION_MAP.json).

The E74 archive lives [outside the checkout](research-history/e74-archive.md). No training, deployment, or live collection is part of this migration.
