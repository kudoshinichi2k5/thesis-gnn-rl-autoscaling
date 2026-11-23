# Cross-scenario execution handoff

## Current admission state

The executor now reports structured preflight evidence for Kubernetes,
Prometheus, Jaeger, clocks, ownership, inventory and manifest parity. Those
remote checks have **not been verified from this workspace** because the
node-app SSH route timed out; local fixtures are not remote evidence. A
positive coordinator-to-executor integration test exercises result validation
and campaign-state commit with generated fixtures, but it is not a live
acquisition test.

The frozen v3 window contract records zero-start windows as `NO_TRAFFIC` with
undefined latency/SLO, separately from telemetry coverage. Session emission
reconciliation and campaign-wide background fencing are implemented. No
integration smoke, live workload, or scaling has been run. **Live admission
remains NO_GO** pending a successful remote read-only preflight and the
separately approved smoke.

The last user-supplied node-app preflight snapshot was PASS (five dependencies,
16 desired/physical/READY, no pending/terminating, HPA absent). It is historical
and must not substitute for a fresh preflight immediately before mutation.

## Offline commands

From WSL source truth:

The frozen 12-pair v3 registry is
[`cross_scenario_registry_v3.json`](./cross_scenario_registry_v3.json), with
canonical registry SHA-256
`f0b18a4ab48fb223a040d41f41ed2c9686b3d8f51593a16c67085e50f45e918d`.
The allowlist manifest is
[`cross_scenario_sync_manifest_v3.json`](./cross_scenario_sync_manifest_v3.json),
SHA-256 `0738c25a24ccbb0ec5d7fa2b4790a704ba4b4ca17a2c53ca0d63e9552c601616`.
Both local role manifests and all 16 registry source hashes were verified.
The prior v2.1 registry remains preserved.

The registration command can be tested using a temporary registry outside the
dataset. It does not contact Kubernetes:

```bash
tmpdir=$(mktemp -d)
python3 load-testing/cross_scenario_intervention.py --register \
  --registry "$tmpdir/registry.json"
python3 load-testing/cross_scenario_intervention.py --dry-run \
  --registry "$tmpdir/registry.json" --state "$tmpdir/state.json"
```

Do not rerun registration against the frozen v3 path or overwrite v2.1 or
historical evidence.

The historical [v11.9 candidate](twin_candidate_v11_9.json) is preserved. The
current engineering identity is separately frozen as
[v11.10](twin_candidate_v11_10.json), with the 100-dimensional observation
contract and reward helper hashes. It is not a trained or runtime-validated PPO
candidate: no policy checkpoint was trained against this contract, and
historical Twin weights/current notebook compatibility remains unverified.
Neither sealed D1 TEST nor P2 outcomes were used. `analyze_twin_effects.py`
verifies component hashes before comparing separately supplied predictions and
validated pair results; its output is descriptive, not independent causal
validation or PPO readiness.

## One sync command

Only after v3 is frozen and after verifying the internal loadgen route from
node-app and loading the passphrase-protected WSL key into `ssh-agent`:

```bash
LOADGEN_TARGET=ubuntu@10.42.0.27 \
  bash load-testing/sync-cross-scenario.sh
```

The script allowlists files, performs WSL -> node-app -> loadgen sync, uses no
`--delete`, excludes data/notebooks/secrets, and checks Python imports. If the
verified internal address differs, set `LOADGEN_TARGET` accordingly.

## Safe shadow recommendation

`load-testing/shadow_controller.py` is an offline, fail-closed recommendation
check. It consumes a timestamped JSON snapshot, requires stable desired/ready/
physical capacity, rejects stale or incomplete inputs, enforces cooldown and
the 17-pod physical budget, and emits at most one bounded service action. Its
output always includes `mutates_cluster=false`; it never invokes Kubernetes.

```bash
python3 load-testing/shadow_controller.py --snapshot /path/to/snapshot.json
```

This is diagnostic evidence only. It is not the missing intervention executor
and does not authorize or apply a scale operation.

## Live command template (not admitted yet)

For a future approved campaign, from the node-app repository root, with the
verified context and loadgen route:

```bash
python3 load-testing/cross_scenario_intervention.py \
  --execute --approve-live \
  --registry research/p2/cross_scenario_registry_v3.json \
  --state research/p2/cross_scenario_progress_v3.json \
  --executor "$PWD/load-testing/cross_scenario_live_executor.py" \
  --kube-context "$KUBE_CONTEXT" --namespace online-boutique \
  --loadgen-target "$LOADGEN_TARGET" \
  --ssh-key /home/ubuntu/.ssh/profiling_controller
```

Do not run this template until the remaining contracts are implemented,
fault-injection tested, synced by hash, and a fresh node-app preflight and
separately approved short smoke pass. A short isolated smoke command has not yet
been implemented. Real execution must run in tmux on node-app, one pair at a
time. Any exception or lost SSH
marks `MANUAL_RECOVERY_REQUIRED`; inspect and restore rather than deleting the
checkpoint or replaying the ID.

## Monitoring lifetime

The repository uses long-lived ServiceAccount token Secrets, not an evidenced
8-hour projected token. Current live expiry was not accessible from this
session. Before a 17.2 h full campaign, inspect the actual token `exp` and
Prometheus target freshness; if expiry is inside pair duration plus recovery,
stop before mutation and rotate between pairs with an audit record. Never
bypass telemetry gates.
