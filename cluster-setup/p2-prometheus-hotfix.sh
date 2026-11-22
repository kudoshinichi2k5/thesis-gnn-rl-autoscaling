#!/usr/bin/env bash
# P2 Istio metrics hotfix. Run from thesis repo root on WSL.
# Default is READ-ONLY. --apply mutates dedicated RBAC and Prometheus only.
# --rollback restores last remotely backed up Prometheus config and revokes P2 reader.
# --refresh rotates the dedicated short-lived token without altering Kubernetes workloads.
set -euo pipefail
MODE="${1:---check}"
[[ "$MODE" == --check || "$MODE" == --apply || "$MODE" == --rollback || "$MODE" == --refresh ]] || { echo "Usage: bash cluster-setup/p2-prometheus-hotfix.sh [--check|--apply|--refresh|--rollback]" >&2; exit 2; }
[[ -f cluster-setup/node-ips.env ]] || { echo "Run from repository root" >&2; exit 2; }
source cluster-setup/node-ips.env
: "${KUBECONFIG:?Export KUBECONFIG for the working SSH tunnel first}"
: "${NODE_APP_FIXED_IP:?}" "${NODE_OBSERVABILITY_FLOATING_IP:?}"
SSH_KEY="${SSH_KEY:-$HOME/.ssh/kltn_autoscaling}"
[[ -r "$SSH_KEY" ]] || { echo "SSH key not readable" >&2; exit 2; }
OBS="ubuntu@${NODE_OBSERVABILITY_FLOATING_IP}"
SSH=(ssh -i "$SSH_KEY" -o BatchMode=yes -o ConnectTimeout=10)
SCP=(scp -i "$SSH_KEY" -o BatchMode=yes)
NAMESPACE=online-boutique
SA=p2-istio-reader
JOB=p2-istio-envoy

say() { printf '%s\n' "$*"; }
remote() { "${SSH[@]}" "$OBS" "$@"; }
precheck() {
  say '== K3s =='
  kubectl get --raw=/readyz >/dev/null
  kubectl get nodes -o custom-columns=NAME:.metadata.name,READY:.status.conditions[-1].status --no-headers || true
  say '== Active monitoring configuration (no changes) =='
  remote 'test -f "$HOME/monitoring-stack/prometheus.yml" && test -f "$HOME/monitoring-stack/docker-compose.yml" && sudo docker ps --format "{{.Names}}: {{.Status}}" | grep -E "^(prometheus|jaeger):"'
  say '== Current P2 scrape targets =='
  remote 'curl -fsS --max-time 10 http://127.0.0.1:9090/api/v1/targets?state=active' | python3 -c 'import json,sys; x=json.load(sys.stdin); a=[(t.get("labels",{}).get("job"),t.get("health")) for t in x["data"]["activeTargets"]]; print("\n".join(map(str,a)))'
  say 'Read-only check completed. --apply is required for any changes.'
}

if [[ "$MODE" == --check ]]; then precheck; exit 0; fi

if [[ "$MODE" == --refresh ]]; then
  TMP=$(mktemp -d); trap 'rm -rf "$TMP"' EXIT; chmod 700 "$TMP"
  kubectl -n "$NAMESPACE" get serviceaccount "$SA" >/dev/null
  kubectl -n "$NAMESPACE" create token "$SA" --duration=8h > "$TMP/new-token.txt"
  chmod 600 "$TMP/new-token.txt"
  python3 - "$TMP/new-token.txt" <<'PYREFRESH'
import base64,json,sys,time
s=open(sys.argv[1]).read().strip().split('.')
p=json.loads(base64.urlsafe_b64decode(s[1]+'='*((-len(s[1]))%4)))
left=p['exp']-time.time()
if left<7200: raise SystemExit('BLOCKED: issued token valid < 2 hours')
print('New token lifetime: %.1f h'%(left/3600))
PYREFRESH
  # Overwrite existing token inode so Docker bind mount sees the change.
  remote 'test -f "$HOME/monitoring-stack/p2-istio-token.txt" && sudo test -f "$HOME/monitoring-stack/docker-compose.yml"'
  "${SSH[@]}" "$OBS" 'sudo tee "$HOME/monitoring-stack/p2-istio-token.txt" >/dev/null' < "$TMP/new-token.txt"
  remote 'cd "$HOME/monitoring-stack" && sudo docker compose up -d --no-deps --force-recreate prometheus'
  say 'Dedicated P2 token refreshed; Prometheus-only recreate completed. Verify metrics targets before pilot.'
  exit 0
fi

if [[ "$MODE" == --rollback ]]; then
  say 'Rollback requested: restore Prometheus/Compose only, then revoke dedicated P2 reader.'
  remote 'set -e; cd "$HOME/monitoring-stack"; b=$(find . -maxdepth 1 -type d -name ".p2-backup-*" | sort | tail -1); test -n "$b" || { echo "No P2 backup found" >&2; exit 1; }; cp "$b/prometheus.yml" prometheus.yml; cp "$b/docker-compose.yml" docker-compose.yml; sudo docker compose up -d --no-deps --force-recreate prometheus; printf "Restored backup: %s\n" "$b"'
  kubectl -n "$NAMESPACE" delete rolebinding "$SA" --ignore-not-found
  kubectl -n "$NAMESPACE" delete role "$SA" --ignore-not-found
  kubectl -n "$NAMESPACE" delete serviceaccount "$SA" --ignore-not-found
  remote 'rm -f "$HOME/monitoring-stack/p2-istio-token.txt"'
  say 'Rollback complete. Verify original Prometheus targets.'
  exit 0
fi

# Explicit --apply is the operator's approval; never scale or restart K3s workloads.
precheck
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT
chmod 700 "$TMP"

say '== Creating dedicated namespace-scoped read-only API credentials =='
kubectl -n "$NAMESPACE" apply -f - <<YAML
apiVersion: v1
kind: ServiceAccount
metadata:
  name: $SA
  namespace: $NAMESPACE
---
apiVersion: rbac.authorization.k8s.io/v1
kind: Role
metadata:
  name: $SA
  namespace: $NAMESPACE
rules:
- apiGroups: [""]
  resources: ["pods"]
  verbs: ["get", "list", "watch"]
- apiGroups: [""]
  resources: ["pods/proxy"]
  verbs: ["get"]
---
apiVersion: rbac.authorization.k8s.io/v1
kind: RoleBinding
metadata:
  name: $SA
  namespace: $NAMESPACE
roleRef:
  apiGroup: rbac.authorization.k8s.io
  kind: Role
  name: $SA
subjects:
- kind: ServiceAccount
  name: $SA
  namespace: $NAMESPACE
YAML

kubectl -n "$NAMESPACE" auth can-i list pods --as="system:serviceaccount:${NAMESPACE}:${SA}" | grep -qx yes
kubectl -n "$NAMESPACE" auth can-i get pods/proxy --as="system:serviceaccount:${NAMESPACE}:${SA}" | grep -qx yes
kubectl -n "$NAMESPACE" create token "$SA" --duration=8h > "$TMP/p2-istio-token.txt"
chmod 600 "$TMP/p2-istio-token.txt"
python3 - "$TMP/p2-istio-token.txt" <<'PY'
import base64,json,sys,time
v=open(sys.argv[1]).read().strip().split('.')
p=json.loads(base64.urlsafe_b64decode(v[1]+'='*((-len(v[1]))%4)))
remaining=p['exp']-time.time()
if remaining < 2*3600: raise SystemExit('BLOCKED: API issued token valid < 2h; do not start pilot with this token')
print('Istio token lifetime: %.1f h; renew before expiry' % (remaining/3600))
PY

CA_DATA="$(kubectl config view --raw --minify -o jsonpath='{.clusters[0].cluster.certificate-authority-data}')"
if [[ -n "$CA_DATA" ]]; then
  printf '%s' "$CA_DATA" | base64 -d > "$TMP/k3s-ca.crt"
else
  CA_PATH="$(kubectl config view --raw --minify -o jsonpath='{.clusters[0].cluster.certificate-authority}')"
  [[ -n "$CA_PATH" && -r "$CA_PATH" ]] || { echo 'No trusted Kubernetes CA in kubeconfig' >&2; exit 1; }
  cp "$CA_PATH" "$TMP/k3s-ca.crt"
fi
[[ -s "$TMP/k3s-ca.crt" ]] || { echo 'Empty CA' >&2; exit 1; }

POD="$(kubectl -n "$NAMESPACE" get pods -l app=frontend -o jsonpath='{.items[0].metadata.name}')"
API="$(kubectl config view --minify -o jsonpath='{.clusters[0].cluster.server}')"
API="$API" POD="$POD" NAMESPACE="$NAMESPACE" TOKEN_FILE="$TMP/p2-istio-token.txt" CA_FILE="$TMP/k3s-ca.crt" python3 - <<'PY'
import os,ssl,urllib.request
url=os.environ['API'].rstrip('/')+'/api/v1/namespaces/'+os.environ['NAMESPACE']+'/pods/'+os.environ['POD']+':15020/proxy/stats/prometheus'
req=urllib.request.Request(url, headers={'Authorization':'Bearer '+open(os.environ['TOKEN_FILE']).read().strip()})
try:
  with urllib.request.urlopen(req,context=ssl.create_default_context(cafile=os.environ['CA_FILE']),timeout=15) as r: data=r.read(12*1024*1024)
except Exception as e:
  raise SystemExit('BLOCKED: pod API proxy request via dedicated token failed: '+str(e))
print('Dedicated token pod-proxy PASS; bytes=%d; Istio request metric=%s' % (len(data), b'istio_requests_total' in data))
PY

say '== Preparing Prometheus-only patch from CURRENT remote files =='
"${SCP[@]}" "$OBS:/home/ubuntu/monitoring-stack/prometheus.yml" "$TMP/prometheus.yml"
"${SCP[@]}" "$OBS:/home/ubuntu/monitoring-stack/docker-compose.yml" "$TMP/docker-compose.yml"
if grep -q 'job_name:.*p2-istio-envoy' "$TMP/prometheus.yml"; then
  say 'P2 scrape job already exists in remote Prometheus; refusing duplicate. Use --rollback or inspect config.' >&2
  exit 1
fi
cat >> "$TMP/prometheus.yml" <<YAML

  # P2: scrape a native Istio sidecar through Kubernetes API pod proxy.
  - job_name: '$JOB'
    scheme: https
    tls_config:
      ca_file: /etc/prometheus/k3s-ca.crt
    bearer_token_file: /etc/prometheus/p2-istio-token.txt
    kubernetes_sd_configs:
    - api_server: https://${NODE_APP_FIXED_IP}:6443
      role: pod
      namespaces:
        names: [online-boutique]
      tls_config:
        ca_file: /etc/prometheus/k3s-ca.crt
      bearer_token_file: /etc/prometheus/p2-istio-token.txt
    relabel_configs:
    - source_labels: [__meta_kubernetes_pod_annotation_sidecar_istio_io_status]
      regex: .+
      action: keep
    - source_labels: [__meta_kubernetes_pod_phase]
      regex: Running
      action: keep
    - source_labels: [__meta_kubernetes_pod_container_name]
      regex: server|redis
      action: keep
    - source_labels: [__meta_kubernetes_pod_name]
      target_label: pod
    - source_labels: [__meta_kubernetes_pod_label_app]
      target_label: service
    - source_labels: [__meta_kubernetes_namespace, __meta_kubernetes_pod_name]
      regex: (.+);(.+)
      target_label: __metrics_path__
      replacement: /api/v1/namespaces/\$1/pods/\$2:15020/proxy/stats/prometheus
    - target_label: __address__
      replacement: ${NODE_APP_FIXED_IP}:6443
YAML
python3 - "$TMP/docker-compose.yml" <<'PY'
from pathlib import Path
import sys
p=Path(sys.argv[1]); s=p.read_text()
mount='      - ./p2-istio-token.txt:/etc/prometheus/p2-istio-token.txt:ro\n'
if mount not in s:
  needle='      - ./prometheus.yml:/etc/prometheus/prometheus.yml:ro\n'
  if s.count(needle)!=1: raise SystemExit('BLOCKED: unexpected docker-compose layout')
  s=s.replace(needle,needle+mount,1)
  p.write_text(s)
print('Prometheus-only bind mount prepared')
PY

say '== Uploading STAGED files (not active yet) =='
"${SCP[@]}" "$TMP/prometheus.yml" "$OBS:/home/ubuntu/monitoring-stack/prometheus.yml.p2-new"
"${SCP[@]}" "$TMP/docker-compose.yml" "$OBS:/home/ubuntu/monitoring-stack/docker-compose.yml.p2-new"
"${SCP[@]}" "$TMP/p2-istio-token.txt" "$OBS:/home/ubuntu/monitoring-stack/p2-istio-token.txt"
"${SCP[@]}" "$TMP/k3s-ca.crt" "$OBS:/home/ubuntu/monitoring-stack/k3s-ca.crt"

say '== Remote TLS, config validation, backup, Prometheus-only update =='
remote "K3S_PRIVATE_IP=${NODE_APP_FIXED_IP} bash -s" <<'REMOTE'
set -euo pipefail
cd "$HOME/monitoring-stack"
# Prometheus image is normally UID/GID 65534. Validate this before changing permissions.
uid="$(sudo docker exec prometheus id -u)"
gid="$(sudo docker exec prometheus id -g)"
[[ "$uid" =~ ^[0-9]+$ && "$gid" =~ ^[0-9]+$ ]] || { echo 'Cannot identify Prometheus UID/GID' >&2; exit 1; }
sudo chown "$uid:$gid" p2-istio-token.txt
sudo chmod 0400 p2-istio-token.txt
chmod 0644 k3s-ca.crt
http_code="$(curl -sS --cacert k3s-ca.crt --connect-timeout 5 --max-time 10 -o /dev/null -w '%{http_code}' https://${K3S_PRIVATE_IP}:6443/version)"
[[ "$http_code" == 200 || "$http_code" == 401 || "$http_code" == 403 ]] || { echo "K3s API TLS check HTTP=$http_code" >&2; exit 1; }
sudo docker compose -f docker-compose.yml.p2-new config -q
sudo docker run --rm --entrypoint=/bin/promtool \
  -v "$PWD/prometheus.yml.p2-new:/etc/prometheus/prometheus.yml:ro" \
  -v "$PWD/file_sd:/etc/prometheus/file_sd:ro" \
  -v "$PWD/k3s-ca.crt:/etc/prometheus/k3s-ca.crt:ro" \
  -v "$PWD/p2-istio-token.txt:/etc/prometheus/p2-istio-token.txt:ro" \
  -v "$PWD/prometheus-remote-token.txt:/var/run/secrets/kubernetes.io/serviceaccount/token:ro" \
  prom/prometheus:v2.54.1 check config /etc/prometheus/prometheus.yml
backup=".p2-backup-$(date -u +%Y%m%dT%H%M%SZ)"
mkdir "$backup"
cp -p prometheus.yml docker-compose.yml "$backup/"
cp prometheus.yml.p2-new prometheus.yml
cp docker-compose.yml.p2-new docker-compose.yml
if ! sudo docker compose up -d --no-deps --force-recreate prometheus; then
  echo 'Recreate failed: restoring Prometheus backup' >&2
  cp "$backup/prometheus.yml" prometheus.yml
  cp "$backup/docker-compose.yml" docker-compose.yml
  sudo docker compose up -d --no-deps --force-recreate prometheus || true
  exit 1
fi
printf 'Prometheus-only applied. Backup: %s\n' "$backup"
REMOTE

say '== Target health / metric check (no traffic generated) =='
remote 'sleep 15; curl -fsS --max-time 10 http://127.0.0.1:9090/api/v1/targets?state=active' | python3 -c 'import json,sys; x=json.load(sys.stdin); a=[t for t in x["data"]["activeTargets"] if t.get("labels",{}).get("job")=="p2-istio-envoy"]; print("P2 target count:",len(a),"UP:",sum(t.get("health")=="up" for t in a)); [print(t.get("labels",{}).get("pod"),t.get("health"),t.get("lastError","")[:100]) for t in a[:8]]; sys.exit(0 if a and any(t.get("health")=="up" for t in a) else 1)'
remote 'curl -fsSG --max-time 10 --data-urlencode "query=count(istio_requests_total)" http://127.0.0.1:9090/api/v1/query' | python3 -c 'import json,sys; print("istio_requests_total:",json.load(sys.stdin)["data"]["result"][:1])'
say 'GO for metrics-readiness verification only; NOT approval to run P2 pilot. Token expires; refresh before next campaign.'
