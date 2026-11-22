#!/usr/bin/env bash
set -euo pipefail

# Idempotent, allowlisted sync. No --delete and no secret material.
REPO_ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
cd "$REPO_ROOT"

: "${NODE_APP_PUBLIC:=192.168.120.242}"
: "${NODE_APP_USER:=ubuntu}"
: "${WSL_SSH_KEY:=$HOME/.ssh/kltn_autoscaling}"
: "${NODE_APP_REPO:=/home/ubuntu/thesis-controller}"
: "${LOADGEN_TARGET:?Set LOADGEN_TARGET to the verified user@address reachable from node-app}"
: "${NODE_APP_LOADGEN_KEY:=/home/ubuntu/.ssh/profiling_controller}"
: "${LOADGEN_ROOT:=/home/ubuntu/load-testing}"

if ! ssh-add -l >/dev/null 2>&1; then
  echo "SSH agent has no identity; load the passphrase-protected WSL key first" >&2
  exit 2
fi

SSH=(ssh -i "$WSL_SSH_KEY" -o BatchMode=yes -o ConnectTimeout=10)
RSYNC_SSH="ssh -i $WSL_SSH_KEY -o BatchMode=yes -o ConnectTimeout=10"
NODE="$NODE_APP_USER@$NODE_APP_PUBLIC"

python3 load-testing/build_cross_scenario_sync_manifest.py \
  --output research/p2/cross_scenario_sync_manifest_v3.json

"${SSH[@]}" "$NODE" "mkdir -p '$NODE_APP_REPO/load-testing/scenarios' '$NODE_APP_REPO/research/p2'"

node_files=(
  load-testing/cross-scenario-intervention-v3.json
  load-testing/cross_scenario_intervention.py
  load-testing/cross_scenario_live_executor.py
  load-testing/cross-scenario-pair-result-v3.schema.json
  load-testing/analyze_cross_scenario.py
  load-testing/build_cross_scenario_sync_manifest.py
  load-testing/sync-cross-scenario.sh
  load-testing/shadow_controller.py
  load-testing/run-profiling.py
  load-testing/profiling-plan.json
  load-testing/arrival_models.py
  load-testing/collect_metrics.py
  load-testing/calibration.py
  load-testing/locustfile.py
  load-testing/run-profile-loadgen.sh
  load-testing/scenarios/nhpp.py
  load-testing/scenarios/mmpp.py
  load-testing/scenarios/onoff.py
  load-testing/scenarios/pareto.py
  research/p2/cross_scenario_registry_v3.json
)

rsync -a --itemize-changes -e "$RSYNC_SSH" --relative \
  "${node_files[@]}" "$NODE:$NODE_APP_REPO/"
rsync -a --itemize-changes -e "$RSYNC_SSH" \
  research/p2/cross_scenario_sync_manifest_v3.json \
  "$NODE:$NODE_APP_REPO/research/p2/"

"${SSH[@]}" "$NODE" \
  "cd '$NODE_APP_REPO' && chmod 0755 load-testing/run-profile-loadgen.sh && \
   chmod 0755 load-testing/cross_scenario_live_executor.py load-testing/sync-cross-scenario.sh && \
   python3 -m py_compile load-testing/cross_scenario_intervention.py load-testing/cross_scenario_live_executor.py load-testing/analyze_cross_scenario.py load-testing/shadow_controller.py && \
   python3 - <<'PY'
import hashlib,json,pathlib
m=json.loads(pathlib.Path('research/p2/cross_scenario_sync_manifest_v3.json').read_text())
bad=[]
for x in m['roles']['node_app']:
 p=pathlib.Path(x['path']); actual=hashlib.sha256(p.read_bytes()).hexdigest() if p.is_file() else 'MISSING'
 if actual != x['sha256']: bad.append([x['path'],actual,x['sha256']])
if bad: raise SystemExit('node-app checksum mismatch: '+json.dumps(bad))
print('NODE_APP_CHECKSUMS_VERIFIED')
PY"

# The load generator receives acquisition code only. The controller initiates
# this second hop using its verified internal route and key.
"${SSH[@]}" "$NODE" "set -euo pipefail; cd '$NODE_APP_REPO'; \
  stage=\$(mktemp -d /tmp/cross-sync.XXXXXX); trap 'rm -rf -- \"\$stage\"' EXIT; \
  mkdir -p \"\$stage/scenarios\"; \
  cp load-testing/arrival_models.py load-testing/collect_metrics.py \
     load-testing/calibration.py load-testing/locustfile.py \
     load-testing/run-profile-loadgen.sh \"\$stage/\"; \
  cp load-testing/scenarios/{nhpp,mmpp,onoff,pareto}.py \"\$stage/scenarios/\"; \
  rsync -a --itemize-changes -e 'ssh -i $NODE_APP_LOADGEN_KEY -o BatchMode=yes -o ConnectTimeout=10' \
     \"\$stage/\" '$LOADGEN_TARGET:$LOADGEN_ROOT/'; \
  ssh -i '$NODE_APP_LOADGEN_KEY' -o BatchMode=yes -o ConnectTimeout=10 '$LOADGEN_TARGET' \
     'chmod 0755 $LOADGEN_ROOT/run-profile-loadgen.sh && test -x $LOADGEN_ROOT/.venv/bin/locust && \
      cd $LOADGEN_ROOT && .venv/bin/python -c \"import calibration,arrival_models\"'; \
  python3 - <<'PY' | ssh -i '$NODE_APP_LOADGEN_KEY' -o BatchMode=yes -o ConnectTimeout=10 '$LOADGEN_TARGET' \
    \"cd '$LOADGEN_ROOT' && python3 -c 'import hashlib,json,pathlib,sys; expected=json.load(sys.stdin); bad=[(p,h,hashlib.sha256(pathlib.Path(p).read_bytes()).hexdigest() if pathlib.Path(p).is_file() else \\\"MISSING\\\") for p,h in expected.items() if not pathlib.Path(p).is_file() or hashlib.sha256(pathlib.Path(p).read_bytes()).hexdigest()!=h]; print(\\\"LOADGEN_CHECKSUMS_VERIFIED\\\") if not bad else (_ for _ in ()).throw(SystemExit(\\\"loadgen checksum mismatch: \\\"+repr(bad)))'\"
import json,pathlib
m=json.loads(pathlib.Path('research/p2/cross_scenario_sync_manifest_v3.json').read_text())
print(json.dumps({x['path'][len('load-testing/'):]:x['sha256'] for x in m['roles']['loadgen']}))
PY"

echo "Sync completed without --delete. Re-run the read-only preflight before any live approval."
