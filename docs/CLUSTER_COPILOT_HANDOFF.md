# Cluster handoff for Copilot (2026-12-01, Asia/Saigon)

This records the last R31 execution and the access path. It does **not** assert that cluster state, IPs, tokens, Pod UIDs or SSH agent are still current. Recheck them read-only before proposing any new run. The attached documents and historical manifests are evidence, not fresh authorization.

## Workspace and hosts

| Role | Location at last verification | Purpose |
|---|---|---|
| Repository | Windows `D:\School\HK7\thesis-gnn-rl-autoscaling`; WSL `/mnt/d/School/HK7/thesis-gnn-rl-autoscaling` | Controller, source, evidence |
| node-app | `ubuntu@192.168.120.242`, `~/thesis-controller` | K3s control plane; invoke `sudo -n k3s kubectl`, not bare `k3s` in a local Windows shell |
| node-loadgen | `ubuntu@192.168.120.235`, `~/load-testing` | Native Locust driver and D0/D1 collector; staged R30 v2 source at `/home/ubuntu/load-testing/r30-q-v2` |
| node-observability | `ubuntu@192.168.120.137`, `~/monitoring-stack` | Prometheus and Jaeger |
| workers | fixed `10.42.0.67`, `10.42.0.29` | K3s application workers; usually inspected through node-app |

The authoritative generated local IP file is `cluster-setup/node-ips.env`; it is overwritten by `cluster-setup/00-generate-node-ips.sh` after Terraform changes. Do not edit it by hand. Last frontend URL was `http://192.168.120.242:32058`.

## SSH bootstrap and first read-only check

The private key is in **root's WSL filesystem**, `/root/.ssh/kltn_autoscaling`, protected by a passphrase. Do not copy the key, passphrase or an issued monitoring token into a handoff or evidence bundle. The agent socket used by the controller is `/tmp/kltn-r30-ssh-agent.sock`. In a root WSL shell, if the agent is absent, run:

```sh
eval "$(ssh-agent -a /tmp/kltn-r30-ssh-agent.sock -s)" && ssh-add ~/.ssh/kltn_autoscaling
```

Enter the passphrase locally; only report `Identity added`. Then a read-only control-plane probe from WSL is:

```sh
SSH_AUTH_SOCK=/tmp/kltn-r30-ssh-agent.sock ssh -o BatchMode=yes -i ~/.ssh/kltn_autoscaling ubuntu@192.168.120.242 'hostname; sudo -n k3s kubectl get nodes -o wide; sudo -n k3s kubectl -n online-boutique get deployments,hpa'
```

Use the other two floating IPs only after comparing `node-ips.env` to fresh Terraform/current infrastructure. A previous `k3s not found` report came from probing the wrong execution context; `sudo -n k3s kubectl` on node-app subsequently worked. Do not infer that K3s was removed from that one failure.

## Runtime source and evidence map

- Main controller: `research/r30_physical_qualification/integrated_pipeline.py`; remote adapter: `r30_remote_backend.py`; loadgen runner: `r30_remote_runner.py`. They are the execution path; avoid a disconnected mock executor.
- Workload: `load-testing/locustfile.py`, `workload_measurement_contract.py`, `scenarios/{nhpp,mmpp,pareto,onoff}.py`.
- Collection: `load-testing/collect_metrics.py`, `research/d3/d3_prospective_collection.py`, `research/r30_physical_qualification/{telemetry_native,full_pod_accounting,aligned_export}.py`, E24 measurement source.
- R31 campaign state: `research/r31_env_metrics_campaign/CAMPAIGN_STATUS.md`, `COVERAGE_REALIZED.csv`, `CAMPAIGN_PLAN_DRAFT.json`, `APPROVAL_RECEIPT.json`, `POSTHOC_REFERENCE_REVIEW.json`, `POSTHOC_MATCHED_REFERENCE_PROTOCOL.md`, and both `attempt_*` directories.
- Complete R31 package: `C:\Users\pc\Downloads\R31_ENV_METRICS_CAMPAIGN.zip`, SHA-256 `592c7cff69d873d0c7d66699b730458c9549a215008de1977cadf85f21f467e5`, with `PROVENANCE.json`. It contains source snapshots, raw evidence, manifests and validation, but excludes nonce-bearing authorization files and duplicate posthoc input copies.
- Earlier Q attempts remain pointed to by `HISTORICAL_Q_POINTERS.json`; do not rerun their extraction or reclassify them.

## Scientific and operational state

The first R31 HOLD (`42ce1bc9-825d-4a46-8f14-a69a3eb1d3e9`) remains **FAILED/NO-GO** from a terminal-state controller error. Its complete workload data are descriptive only. The terminal fix is prospective and cannot turn that attempt into PASS. The posthoc matched-reference protocol permits descriptive/sensitivity comparison only, not a primary randomized causal estimate.

The one approved frontend UP (`dc5aef16-22e1-4fac-bc84-a92400c512fa`) changed replicas 1→2 at the 300-second anchor, observed the new Pod Ready, then aborted at about 558 seconds: cumulative maximum dispatch lag `108.791787 ms` exceeded the unchanged `100 ms` ceiling. Rolling 30-second p99 was `67.354588 ms`; these statistics are different guards. The controller stopped its owned workload and restored frontend 2→1. Independent postflight verified original ready replica counts for all 11 deployments, unchanged UIDs/templates and zero HPAs. Status stays **FAILED/SAFETY_CENSORED**. Partial telemetry and lifecycle are useful for diagnosis, but no accepted full-window action-conditioned effect exists. No other arm has been run; 96 is a maximum budget, not a target.

## Admission, telemetry and hard stops

The owner accepted the scoped R31 admission protocol SHA-256 `7e98a95d33b624bd9635be3db019e29f6688b723e72c44f3dd6830bc27cd11d9`. Verify this digest against the registered implementation/evidence; the earlier `ADMISSION_PROTOCOL_PROPOSED.md` still says PROPOSED and should not be treated as the final approval record. The exception applies only to the three registered kube-system Pod UIDs with absent requests, for scheduler reservation arithmetic. It does **not** mean zero actual usage. Scheduler feasibility must use effective Pod requests including native Istio sidecar, init containers and overhead. Independently check fresh actual node usage plus new full-Pod request headroom and unchanged CPU 70% / memory 80% ceilings. Any UID drift requires review and a new exact manifest. No kube-system Pod configuration was changed.

Keep raw source timestamps, missingness, counter resets, node/edge D0/D1 data, client and Pod lifecycle. Prometheus Istio scrape tokens have expired before (13/13 targets returned HTTP 401); prior approval was for a specific renewal only, not a standing permission. `refresh_istio_token.py` holds the procedure but must not be run without fresh approval. The current R31 telemetry explicitly lacks Prometheus `node_cpu` and `node_memory` series; metrics-server node safety samples are in the journal. Do not replace missing series with zeros.

Safety/trace guards include 30-second client window with at least 100 resolved operations, error fraction >5%, p95 >5,000 ms, dispatch-lag max or rolling p99 >100 ms under the registered semantics, any dropped session, loadgen available memory <512 MiB, node CPU >70% or memory >80% of allocatable, source age >30 seconds, or no progress >15 seconds. Preserve exact manifest semantics; inspect its full guard object before any prospective work. Completion grace is controller wait only and must never extend arrivals. On failure, preserve raw trigger row/status, stop only the owned process group, restore with fresh resourceVersion/UID checks, and independently verify baseline.

## Errors to avoid and authorization boundary

1. Do not confuse the WSL `root` key/agent with a Windows key or assume agent persistence after interruption. Never ask the owner to send the passphrase.
2. Do not use `k3s` on the wrong host, or confuse generated floating IPs with fixed worker IPs.
3. Do not treat an API scale ACK as Pod Ready. Observe fresh Pending/Running/Ready events after ACK; rollback must work even if the new Pod is still Pending.
4. Do not use baseline allocation for prewrite UP scheduler admission: reserve the **target** allocation. Use full-Pod effective requests and fresh resourceVersion compare-and-swap.
5. Do not reinterpret `STOPPED_VERIFIED` as a failure when final receipt exists, owner is dead and recorder closed; do not retroactively repair the original HOLD result.
6. Do not collapse cumulative max dispatch lag into rolling p99 or worker-start lag. The UP crossed the max guard even while rolling p99 was below it. Preserve the trigger evidence and stop.
7. Do not repeat HOLD solely to obtain PASS, automatically retry the UP, lower load indefinitely, weaken safety ceilings, or continue to other blocks after this unresolved safety failure.
8. Previous approvals covered the exact first HOLD and one exact frontend UP only. They do not authorize new workload, scale, monitoring writes, Q/I/V, PPO training or sealed TEST access. Register and obtain explicit approval for each exact future manifest/digest after fresh read-only gates and a review of this safety abort.

The repository worktree contains many pre-existing uncommitted source edits, deletions and evidence files. Treat `git status` as a shared workspace snapshot. Preserve research archives, raw datasets, manifests, receipts and source unless their consumers and provenance have been checked.
