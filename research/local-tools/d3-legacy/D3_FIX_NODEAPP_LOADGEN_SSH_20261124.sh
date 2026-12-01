#!/usr/bin/env bash
# Verify and register node-loadgen's SSH host public key on node-app; check agent auth.
# No private-key copying, Kubernetes mutation, Locust launch or live experiment.
set -Eeuo pipefail
APP="ubuntu@192.168.120.242"
LOADGEN="ubuntu@192.168.120.235"
LOADGEN_IP="192.168.120.235"
KEY="/root/.ssh/kltn_autoscaling"

fail() { printf 'SSH_GATE_NO_GO: %s\n' "$*" >&2; exit 2; }
[[ -f "$KEY" ]] || fail "Missing SSH key: $KEY"
command -v ssh-add >/dev/null || fail 'ssh-add not installed'
ssh-add -l >/dev/null 2>&1 || fail 'No loaded ssh-agent identity. Run eval "$(ssh-agent -s)"; ssh-add /root/.ssh/kltn_autoscaling'
[[ -f "$HOME/.ssh/known_hosts" ]] || fail 'WSL known_hosts not found'
ssh-keygen -F "$LOADGEN_IP" -f "$HOME/.ssh/known_hosts" >/dev/null 2>&1 || fail 'WSL has not trusted node-loadgen; authenticate its host key first'

SSH=(-T -i "$KEY" -o IdentitiesOnly=yes -o BatchMode=yes -o StrictHostKeyChecking=yes -o ConnectTimeout=8 -o NumberOfPasswordPrompts=0)

tmp="$(mktemp)"
trap 'rm -f "$tmp"' EXIT
printf '%s\n' 'Reading node-loadgen ED25519 host public key over verified WSL -> loadgen SSH ...'
ssh "${SSH[@]}" "$LOADGEN" 'cat /etc/ssh/ssh_host_ed25519_key.pub' \
  | awk -v host="$LOADGEN_IP" '$1=="ssh-ed25519" && NF>=2 {print host " " $1 " " $2}' > "$tmp" \
  || fail 'Cannot retrieve verified host public key'
[[ "$(wc -l < "$tmp")" -eq 1 ]] || fail 'Unexpected host public key; refusing install'
printf 'VERIFIED_LOADGEN_HOST_FINGERPRINT: '
ssh-keygen -lf "$tmp" -E sha256 || fail 'Invalid host public key'

# Query whether host already exists to avoid appending duplicate keys.
if ssh "${SSH[@]}" "$APP" "ssh-keygen -F '$LOADGEN_IP' -f \"\$HOME/.ssh/known_hosts\" >/dev/null 2>&1"; then
    echo 'HOST_KEY_ALREADY_REGISTERED_ON_NODE_APP'
else
    ssh "${SSH[@]}" "$APP" \
       'umask 077; mkdir -p "$HOME/.ssh"; chmod 700 "$HOME/.ssh"; cat >> "$HOME/.ssh/known_hosts"; chmod 600 "$HOME/.ssh/known_hosts"' \
       < "$tmp" || fail 'Cannot install verified loadgen public host key on node-app'
    echo 'HOST_KEY_INSTALLED_ON_NODE_APP'
fi

printf '%s\n' 'Testing WSL -> node-app -> node-loadgen using forwarded SSH agent ...'
ssh -A "${SSH[@]}" "$APP" \
  "test -S \"\$SSH_AUTH_SOCK\" && ssh -T -o BatchMode=yes -o StrictHostKeyChecking=yes -o ConnectTimeout=8 '$LOADGEN' hostname" \
  || fail 'Nested SSH failed: check forwarded agent is authorized on node-loadgen'
echo 'NESTED_SSH_OK'

printf '%s\n' 'Checking node-loadgen HTTP access to node-app frontend candidate :80 (single GET) ...'
if ssh "${SSH[@]}" "$LOADGEN" \
   'curl -fSs --connect-timeout 4 --max-time 8 -o /dev/null -w "FRONTEND_HTTP=%{http_code}\n" http://192.168.120.242/'; then
   echo 'FRONTEND_HTTP_OK (candidate endpoint)'
else
   echo 'FRONTEND_HTTP_NOT_VERIFIED: identify actual ServiceLB/Ingress frontend endpoint before pilot'
fi

printf '%s\n' 'SSH_GATE_OK: node-app trusts verified node-loadgen host key; forwarded-agent SSH works in this session.'
printf '%s\n' 'IMPORTANT: agent forwarding is session-scoped. Start future node-app D3 bridge from an ssh -A login session, or configure a dedicated scoped identity; do not copy the WSL private key.'
