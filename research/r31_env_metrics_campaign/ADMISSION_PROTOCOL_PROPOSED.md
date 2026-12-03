# R31 admission protocol proposal — owner review required

Status: PROPOSED / NOT AUTHORIZED. No scaling may use this policy until the owner explicitly approves its exact digest and a fresh read-only preflight passes.

## Current blocker

The 2026-12-01 snapshot contains three kube-system Pods without CPU or memory requests or limits: local-path-provisioner on node-app, and one svclb-frontend-external Pod on each worker. E24 admission rejects any missing request. This is a proof gap, not a measured resource shortage. The controlled 11-service Pods have explicit requests, including Istio native sidecars.

## Proposed scoped change

For these three exact Pod UIDs only, account missing CPU/memory requests as zero for scheduler-reservation arithmetic. Preserve their Pod-slot occupancy. Do not infer actual usage as zero. Continue to enforce the existing node-usage abort ceilings (CPU >70%, memory >80% of allocatable), source freshness <=30 seconds, pressure/Ready gates, physical Pod budget, and all client/lag ceilings. Before each UP write, re-read all Pods, nodes, UIDs, resource requests, pressure and metrics; if any Pod identity, resource field, or placement differs, fail closed and require a new manifest. All other missing requests remain a hard block. Compute full-Pod effective requests for the new Pod, including the 100m CPU / 128Mi Istio native sidecar, and reserve one extra Pod slot. Independently require (fresh actual node usage + the new Pod's full effective request) / node allocatable to stay at or below the unchanged 70% CPU and 80% memory ceilings on its proposed placement node. Keep atomic UID/resourceVersion/replica compare-and-swap for the write. A successful API ACK does not prove scheduling; record Pending/Running/Ready transitions and abort on the existing readiness timeout. Restore the registered baseline with a fresh compare-and-swap and bounded convergence, even if client collection fails.

This changes admission evidence, not any existing safety threshold. Kubernetes documents effective Pod request accounting and native sidecar ordering at https://kubernetes.io/docs/concepts/resource-management/effective-pod-requests-limits/ . Zero request for an omitted field is the scheduler-reservation interpretation, not a physical usage bound. The latter remains controlled by live node metrics.

## Required before use

1. Owner approves this exact scoped protocol separately from any workload/scale manifest.
2. Implement and test the UID allowlist, zero-request scheduler arithmetic, and fail-closed drift checks; do not alter E24 default behavior.
3. Fresh read-only preflight confirms the same three Pod UIDs, no other missing requests, all nodes Ready, no HPA, full telemetry, trace identity, and source hashes.
4. Register each finite block and obtain separate explicit approval of its exact manifest SHA-256, canonical digest, workload and replica mutation scope.

Historical Q attempts remain SAFETY_CENSORED / NO-GO as recorded; this proposal has no retrospective effect.
