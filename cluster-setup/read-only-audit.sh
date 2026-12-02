#!/usr/bin/env bash
set -uo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd -- "${SCRIPT_DIR}/.." && pwd)"
IPS_FILE="${SCRIPT_DIR}/node-ips.env"

if [[ ! -r "$IPS_FILE" ]]; then
  echo "ERROR: Missing $IPS_FILE. Generate current node IPs before running this audit." >&2
  exit 2
fi

# This generated file contains node addresses and is already used by cluster-setup scripts.
# shellcheck source=/dev/null
source "$IPS_FILE"
: "${NODE_APP_FLOATING_IP:?NODE_APP_FLOATING_IP is missing from node-ips.env}"
: "${NODE_OBSERVABILITY_FLOATING_IP:?NODE_OBSERVABILITY_FLOATING_IP is missing from node-ips.env}"

SSH_KEY="${SSH_KEY:-$HOME/.ssh/kltn_autoscaling}"
if [[ ! -r "$SSH_KEY" ]]; then
  echo "ERROR: SSH key is not readable: $SSH_KEY" >&2
  exit 2
fi

SSH=(ssh -i "$SSH_KEY" -o BatchMode=yes -o ConnectTimeout=10 -o IdentitiesOnly=yes)
NODE_APP="ubuntu@${NODE_APP_FLOATING_IP}"
NODE_OBSERVABILITY="ubuntu@${NODE_OBSERVABILITY_FLOATING_IP}"
AUDIT_FAILED=0

print_header() {
  printf '\n========== %s ==========\n' "$1"
}

run_local_check() {
  local title="$1"
  shift
  printf '\n--- %s ---\n' "$title"
  if "$@"; then
    printf 'RESULT: OK\n'
  else
    local status=$?
    printf 'RESULT: ERROR (exit %s)\n' "$status"
    AUDIT_FAILED=1
  fi
}

run_kubernetes_audit() {
  print_header "Kubernetes audit via node-app"
  if "${SSH[@]}" "$NODE_APP" 'bash -s' <<'REMOTE_KUBERNETES'
set -uo pipefail
FAILED=0
k() { sudo -n k3s kubectl "$@"; }
check() {
  local title="$1"
  shift
  printf '\n--- %s ---\n' "$title"
  if "$@"; then
    printf 'RESULT: OK\n'
  else
    local status=$?
    printf 'RESULT: ERROR (exit %s)\n' "$status"
    FAILED=1
  fi
}
allocated_resources() { k describe nodes | sed -n '/Allocated resources:/,+6p'; }

hostname
check "API readiness" k get --raw=/readyz
check "Node readiness, pressure, runtime and allocatable capacity" \
  k get nodes -o 'custom-columns=NAME:.metadata.name,READY:.status.conditions[?(@.type=="Ready")].status,MEM_PRESSURE:.status.conditions[?(@.type=="MemoryPressure")].status,DISK_PRESSURE:.status.conditions[?(@.type=="DiskPressure")].status,PID_PRESSURE:.status.conditions[?(@.type=="PIDPressure")].status,KUBELET:.status.nodeInfo.kubeletVersion,RUNTIME:.status.nodeInfo.containerRuntimeVersion,CPU_ALLOC:.status.allocatable.cpu,MEM_ALLOC:.status.allocatable.memory,TAINTS:.spec.taints'
check "Allocated node requests and limits" allocated_resources
check "Metrics APIService" k get apiservices v1beta1.metrics.k8s.io -o wide
check "Node resource usage" k top nodes
check "Online Boutique container resource usage" k top pods -n online-boutique --containers
check "Deployment images, service accounts, requests and limits" \
  k -n online-boutique get deployments -o 'custom-columns=NAME:.metadata.name,SA:.spec.template.spec.serviceAccountName,IMAGES:.spec.template.spec.containers[*].image,REQ_CPU:.spec.template.spec.containers[*].resources.requests.cpu,REQ_MEM:.spec.template.spec.containers[*].resources.requests.memory,LIM_CPU:.spec.template.spec.containers[*].resources.limits.cpu,LIM_MEM:.spec.template.spec.containers[*].resources.limits.memory'
check "Deployment readiness, rollout strategy and probes" \
  k -n online-boutique get deployments -o 'custom-columns=NAME:.metadata.name,READY:.status.readyReplicas,AVAILABLE:.status.availableReplicas,STRATEGY:.spec.strategy.type,MAXSURGE:.spec.strategy.rollingUpdate.maxSurge,MAXUNAVAILABLE:.spec.strategy.rollingUpdate.maxUnavailable,TERM_GRACE:.spec.template.spec.terminationGracePeriodSeconds,READY_HTTP:.spec.template.spec.containers[*].readinessProbe.httpGet.path,READY_TCP:.spec.template.spec.containers[*].readinessProbe.tcpSocket.port,READY_GRPC:.spec.template.spec.containers[*].readinessProbe.grpc.port,READY_EXEC:.spec.template.spec.containers[*].readinessProbe.exec.command,LIVE_HTTP:.spec.template.spec.containers[*].livenessProbe.httpGet.path,LIVE_TCP:.spec.template.spec.containers[*].livenessProbe.tcpSocket.port,LIVE_GRPC:.spec.template.spec.containers[*].livenessProbe.grpc.port,LIVE_EXEC:.spec.template.spec.containers[*].livenessProbe.exec.command,STARTUP_HTTP:.spec.template.spec.containers[*].startupProbe.httpGet.path,STARTUP_GRPC:.spec.template.spec.containers[*].startupProbe.grpc.port,STARTUP_EXEC:.spec.template.spec.containers[*].startupProbe.exec.command'
check "All Pods and restart counts" k get pods -A
check "Pod security context summary" \
  k get pods -A -o 'custom-columns=NS:.metadata.namespace,NAME:.metadata.name,NODE:.spec.nodeName,SA:.spec.serviceAccountName,POD_NONROOT:.spec.securityContext.runAsNonRoot,POD_USER:.spec.securityContext.runAsUser,SECCOMP:.spec.securityContext.seccompProfile.type,AUTOMOUNT:.spec.automountServiceAccountToken,CONTAINER_NONROOT:.spec.containers[*].securityContext.runAsNonRoot,CONTAINER_USER:.spec.containers[*].securityContext.runAsUser,PRIVILEGED:.spec.containers[*].securityContext.privileged,READONLY_FS:.spec.containers[*].securityContext.readOnlyRootFilesystem,ALLOW_PRIV_ESC:.spec.containers[*].securityContext.allowPrivilegeEscalation,CAP_DROP:.spec.containers[*].securityContext.capabilities.drop'
check "HPA inventory" k get hpa -A
check "NetworkPolicy inventory" k get networkpolicies -A
check "Warning events" k get events -A --field-selector=type=Warning --sort-by=.lastTimestamp
check "ClusterRoleBinding inventory" \
  k get clusterrolebindings -o 'custom-columns=NAME:.metadata.name,ROLE:.roleRef.name,SUBJECTS:.subjects[*].kind,SUBJECT_NAMES:.subjects[*].name,SUBJECT_NAMESPACES:.subjects[*].namespace'
check "RoleBinding inventory" \
  k get rolebindings -A -o 'custom-columns=NS:.metadata.namespace,NAME:.metadata.name,ROLE:.roleRef.name,SUBJECTS:.subjects[*].kind,SUBJECT_NAMES:.subjects[*].name'
check "Kubelet API admin role rules" k get clusterrole system:kubelet-api-admin -o yaml
check "Prometheus kubelet binding" k get clusterrolebinding prometheus-remote-kubelet-binding -o yaml
check "ServiceAccount inventory (no token contents)" \
  k get serviceaccounts -A -o 'custom-columns=NS:.metadata.namespace,NAME:.metadata.name,AUTOMOUNT:.automountServiceAccountToken'
check "Service inventory" \
  k get services -A -o 'custom-columns=NS:.metadata.namespace,NAME:.metadata.name,TYPE:.spec.type,PORTS:.spec.ports[*].port,NODEPORTS:.spec.ports[*].nodePort'
check "Ingress inventory" k get ingress -A
check "EndpointSlices" k get endpointslices.discovery.k8s.io -A
check "PersistentVolumes" k get pv
check "PersistentVolumeClaims" k get pvc -A
check "StorageClasses" k get storageclasses
check "PodDisruptionBudgets, ResourceQuotas and LimitRanges" \
  k get poddisruptionbudgets,resourcequotas,limitranges -A
check "Namespace labels" k get namespaces --show-labels

exit "$FAILED"
REMOTE_KUBERNETES
  then
    printf '\nKubernetes section: OK\n'
  else
    local status=$?
    printf '\nKubernetes section: ERROR (SSH or one or more remote checks failed; exit %s)\n' "$status"
    AUDIT_FAILED=1
  fi
}

run_observability_audit() {
  print_header "Observability audit via node-observability"
  if "${SSH[@]}" "$NODE_OBSERVABILITY" 'bash -s' <<'REMOTE_OBSERVABILITY'
set -uo pipefail
FAILED=0
check() {
  local title="$1"
  shift
  printf '\n--- %s ---\n' "$title"
  if "$@"; then
    printf 'RESULT: OK\n'
  else
    local status=$?
    printf 'RESULT: ERROR (exit %s)\n' "$status"
    FAILED=1
  fi
}
prometheus_query() {
  curl -fsS --max-time 10 -G http://127.0.0.1:9090/api/v1/query --data-urlencode "query=$1"
}
prometheus_targets_check() {
  local payload
  payload="$(curl -fsS --max-time 10 'http://127.0.0.1:9090/api/v1/targets?state=active')" || return $?
  printf '%s' "$payload" | python3 -c '
import json
import sys

targets = json.load(sys.stdin).get("data", {}).get("activeTargets", [])
if not targets:
    print("ERROR: Prometheus returned no active targets.")
    raise SystemExit(1)

failed = False
for target in targets:
    job = target.get("labels", {}).get("job", "<unknown>")
    health = target.get("health", "unknown")
    error = target.get("lastError") or "-"
    print(f"job={job} health={health} lastError={error}")
    failed |= health != "up"

raise SystemExit(1 if failed else 0)
'
}
metric_freshness_check() {
  local label="$1"
  local query="$2"
  local limit="$3"
  local warning="$4"
  local payload
  payload="$(prometheus_query "$query")" || return $?
  printf '%s' "$payload" | python3 -c '
import json
import sys

label, limit, warning = sys.argv[1], float(sys.argv[2]), float(sys.argv[3])
result = json.load(sys.stdin).get("data", {}).get("result", [])
if not result:
    print(f"ERROR: no samples found for {label}.")
    raise SystemExit(1)

failed = False
for sample in result:
    age = float(sample["value"][1])
    job = sample.get("metric", {}).get("job", "<unknown>")
    print(f"job={job} age={age:.3f}s limit={limit:.1f}s")
    if age > limit:
        print(f"ERROR: {label} exceeds the freshness limit.")
        failed = True
    elif age >= warning:
        print(f"WARNING: {label} is close to the freshness limit.")

raise SystemExit(1 if failed else 0)
' "$label" "$limit" "$warning"
}
jaeger_services_summary() {
  local payload
  payload="$(curl -fsS --max-time 10 http://127.0.0.1:16686/api/services)" || return $?
  printf '%s' "$payload" | python3 -c '
import json
import sys

response = json.load(sys.stdin)
services = response.get("data", [])
if services:
    print("Indexed Jaeger services: " + ", ".join(services))
else:
    print("INFO: Jaeger has no indexed services; trace activity/freshness is not established.")
'
}

hostname
check "Monitoring container status" sudo -n docker ps --format 'table {{.Names}}\t{{.Image}}\t{{.Status}}'
check "Prometheus readiness" curl -fsS --max-time 10 http://127.0.0.1:9090/-/ready
check "Prometheus active target health and scrape errors" prometheus_targets_check
check "Prometheus target health by job" prometheus_query 'sum by(job)(up)'
check "Prometheus target sample age" \
  metric_freshness_check "up metric" 'max by(job)(time()-timestamp(up))' 30 25
check "cAdvisor CPU metric freshness" \
  metric_freshness_check "cAdvisor CPU metric" 'max by(job)(time()-timestamp(container_cpu_usage_seconds_total))' 30 25
check "cAdvisor memory metric freshness" \
  metric_freshness_check "cAdvisor memory metric" 'max by(job)(time()-timestamp(container_memory_working_set_bytes))' 30 25
check "Node CPU metric freshness" \
  metric_freshness_check "node CPU metric" 'max by(job)(time()-timestamp(node_cpu_seconds_total))' 30 25
check "Node memory metric freshness" \
  metric_freshness_check "node memory metric" 'max by(job)(time()-timestamp(node_memory_MemAvailable_bytes))' 30 25
check "Jaeger indexed services" jaeger_services_summary

exit "$FAILED"
REMOTE_OBSERVABILITY
  then
    printf '\nObservability section: OK\n'
  else
    local status=$?
    printf '\nObservability section: ERROR (SSH or one or more remote checks failed; exit %s)\n' "$status"
    AUDIT_FAILED=1
  fi
}

collect_openstack_audit() {
  if ! command -v openstack >/dev/null 2>&1; then
    echo "ERROR: OpenStack CLI is not installed in this WSL environment."
    return 127
  fi
  if ! command -v timeout >/dev/null 2>&1; then
    echo "ERROR: GNU timeout is not installed; refusing unbounded OpenStack requests."
    return 127
  fi

  local call_timeout="${OPENSTACK_CALL_TIMEOUT:-10}"
  local failed=0
  local group_ids
  local group_name
  local id

  openstack_request() {
    local title="$1"
    shift
    printf '\n[OpenStack] %s (timeout %ss)\n' "$title" "$call_timeout" >&2
    timeout --foreground "${call_timeout}s" "$@"
    local status=$?
    if [[ "$status" -eq 124 ]]; then
      printf 'ERROR: OpenStack request timed out: %s\n' "$title" >&2
    elif [[ "$status" -ne 0 ]]; then
      printf 'ERROR: OpenStack request failed (exit %s): %s\n' "$status" "$title" >&2
    fi
    return "$status"
  }

  if ! openstack_request "VM inventory" openstack server list --long -f table -c ID -c Name -c Status -c Flavor; then
    failed=1
  fi
  if ! openstack_request "Port and attached security-group inventory" \
    openstack port list --long -f table -c ID -c Name -c Status -c "Security Groups" -c "Device Owner" -c "Device ID"; then
    failed=1
  fi

  group_ids="$(openstack_request "Security-group ID inventory" openstack security group list -f value -c ID)" || return $?
  if [[ -z "$group_ids" ]]; then
    echo "ERROR: OpenStack returned no security group IDs; verify the active project context."
    failed=1
  else
    while IFS= read -r id; do
      [[ -n "$id" ]] || continue
      printf '\n--- Security group %s ---\n' "$id"
      group_name="$(openstack_request "Security-group name for $id" openstack security group show "$id" -f value -c name)" || {
        failed=1
        group_name="unknown"
      }
      printf 'Name: %s\n' "$group_name"
      if ! openstack_request "Rules for security group $group_name" \
        openstack security group rule list "$id" --long -f yaml; then
        failed=1
      fi
    done <<< "$group_ids"
  fi

  return "$failed"
}

main() {
  print_header "Read-only cluster audit"
  printf 'Started: %s\n' "$(date -Is)"
  printf 'Targets: node-app, node-observability; workers are inspected through the Kubernetes API.\n'

  run_kubernetes_audit
  run_observability_audit
  run_local_check "OpenStack VM and security-group inventory (local CLI)" collect_openstack_audit

  print_header "Audit result"
  if [[ "$AUDIT_FAILED" -eq 0 ]]; then
    echo "All requested read-only sections completed successfully."
  else
    echo "One or more sections failed. Review each ERROR above; no failed check was silently ignored."
  fi
  printf 'Finished: %s\n' "$(date -Is)"

  return "$AUDIT_FAILED"
}

cd "$REPO_ROOT"
main
