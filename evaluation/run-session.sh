#!/usr/bin/env bash
# Chạy MỘT phiên đối chứng trên node-loadgen: phát trace của phiên (session-v1.json) bằng driver
# luồng mở, ghi từng request phía client, rồi xuất số pod theo thời gian từ Prometheus.
# Script KHÔNG đổi bộ điều khiển của cụm (loadgen không có kubectl): trước đó chạy
# set-context.sh <hpa|autoscaler> trên node-app (DEPLOY_AUTOSCALER_MODELS.md, Bước 10.2).
#
#   bash ~/evaluation/run-session.sh <hpa|autoscaler> <TAG>
#       kết quả : ~/evaluation-results/<TAG>/<hpa|autoscaler>/
#       log     : ~/evaluation-logs/<TAG>-<hpa|autoscaler>.log   (mã thoát: .rc, ghi khi phiên xong)
#
# Các kiểm tra chạy NGAY trên terminal; qua hết thì phiên (khoảng 51 phút) chạy nền bằng setsid/nohup,
# nên đóng SSH không dừng phiên. Theo dõi: tail -f ~/evaluation-logs/<TAG>-<hpa|autoscaler>.log
# Kiểm tra trước khi phát tải (đọc kube-state-metrics qua Prometheus), DỪNG nếu sai:
#   - 10 service được scale đều 1 replica;
#   - phiên hpa: có 10 HPA, controller dừng (0 pod); phiên autoscaler: không có HPA, controller 1 pod.
#
# Env: SESSION_SPEC (~/evaluation/session-v1.json), ENV_FILE (~/load-testing/node-ips.env: FRONTEND_URL,
#      NODE_OBSERVABILITY_FIXED_IP), VENV (~/evaluation-venv), RESULTS_BASE (~/evaluation-results),
#      LOG_DIR (~/evaluation-logs), MAX_CONCURRENT (400, như dataset), FOREGROUND=1 (không chạy nền)
set -euo pipefail

CTRL="${1:?Usage: run-session.sh <hpa|autoscaler> <TAG>}"
TAG="${2:?Usage: run-session.sh <hpa|autoscaler> <TAG>}"
[[ "$CTRL" =~ ^(hpa|autoscaler)$ ]] || { echo "Bộ điều khiển phải là hpa hoặc autoscaler" >&2; exit 2; }
[[ "$TAG" =~ ^[A-Za-z0-9._-]+$ ]] || { echo "TAG chỉ gồm chữ, số, . _ -" >&2; exit 2; }

EVAL_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
SESSION_SPEC="${SESSION_SPEC:-$EVAL_DIR/session-v1.json}"
ENV_FILE="${ENV_FILE:-$HOME/load-testing/node-ips.env}"
VENV="${VENV:-$HOME/evaluation-venv}"
RESULTS_BASE="${RESULTS_BASE:-$HOME/evaluation-results}"
LOG_DIR="${LOG_DIR:-$HOME/evaluation-logs}"
MAX_CONCURRENT="${MAX_CONCURRENT:-400}"
OUT_DIR="$RESULTS_BASE/$TAG/$CTRL"
LOG="$LOG_DIR/$TAG-$CTRL.log"
RC="$LOG_DIR/$TAG-$CTRL.rc"

# ---------------------------------------------------------------- phần chạy nền: phát trace, xuất số pod
if [[ -n "${EVAL_CHILD:-}" ]]; then
  source "$ENV_FILE"
  PROMETHEUS_URL="http://${NODE_OBSERVABILITY_FIXED_IP}:9090"
  cd "$EVAL_DIR"
  read -r DURATION DRAIN < <("$VENV/bin/python" -c "
import session_trace as st
s = st.load_spec('$OUT_DIR/session.json')
print(st.phase_bounds(s)[-1][2], int(s.get('drain_sec', 60)))" | tr -d '\r')

  echo "[session] $CTRL: phát trace ${DURATION}s (+${DRAIN}s drain) -> $OUT_DIR"
  START=$(date +%s)
  set +e
  SESSION_SPEC="$OUT_DIR/session.json" OUT_DIR="$OUT_DIR" MAX_CONCURRENT="$MAX_CONCURRENT" \
    "$VENV/bin/locust" -f locustfile.py --headless --only-summary \
    --users 1 --spawn-rate 1 --run-time "$(( DURATION + DRAIN ))s" --stop-timeout 5 \
    --host "$FRONTEND_URL" --csv "$OUT_DIR/locust"
  LOCUST_EXIT=$?
  set -e
  END=$(date +%s)

  cat > "$OUT_DIR/session_meta.json" <<META
{"controller": "$CTRL", "tag": "$TAG", "frontend_url": "$FRONTEND_URL", "prometheus_url": "$PROMETHEUS_URL",
 "start": $START, "end": $END, "duration_sec": $DURATION, "drain_sec": $DRAIN,
 "max_concurrent": $MAX_CONCURRENT, "locust_exit_code": $LOCUST_EXIT}
META

  # Chờ Prometheus scrape mẫu cuối rồi xuất số pod của cả phiên
  sleep 20
  "$VENV/bin/python" export_instances.py --prometheus "$PROMETHEUS_URL" \
    --start "$START" --end "$END" --out "$OUT_DIR"

  [[ -f "$OUT_DIR/driver_report.json" ]] || { echo "Thiếu driver_report.json: driver không chạy hết" >&2; exit 1; }
  echo "[session] XONG phiên $CTRL (locust exit $LOCUST_EXIT): $OUT_DIR"
  exit 0
fi

# ---------------------------------------------------------------- kiểm tra trước (chạy trên terminal)
[[ -r "$ENV_FILE" ]] || { echo "Không đọc được $ENV_FILE" >&2; exit 1; }
source "$ENV_FILE"
: "${FRONTEND_URL:?FRONTEND_URL thiếu trong $ENV_FILE}"
: "${NODE_OBSERVABILITY_FIXED_IP:?NODE_OBSERVABILITY_FIXED_IP thiếu trong $ENV_FILE}"
PROMETHEUS_URL="http://${NODE_OBSERVABILITY_FIXED_IP}:9090"

if [[ -e "$OUT_DIR/requests.csv" ]]; then
  echo "$OUT_DIR đã có kết quả: dùng TAG khác, hoặc xóa thư mục đó nếu là phiên dở" >&2; exit 1
fi
if [[ -f "$RC" ]] || ! [[ -e "$LOG" ]]; then :; else
  echo "Phiên $TAG-$CTRL có vẻ đang chạy (có $LOG nhưng chưa có .rc). Kiểm tra: tail $LOG" >&2
  echo "Nếu phiên đó đã chết (không còn tiến trình locust): xóa $LOG và $OUT_DIR rồi chạy lại" >&2; exit 1
fi

if [[ ! -x "$VENV/bin/locust" ]]; then
  echo "[session] tạo venv Locust tại $VENV ..."
  python3 -m venv "$VENV"
  "$VENV/bin/python" -m pip install --disable-pip-version-check -q -r "$EVAL_DIR/requirements-loadgen.txt"
fi

echo "[session] kiểm tra frontend, Prometheus..."
curl -fsS --connect-timeout 5 --max-time 10 "$FRONTEND_URL" -o /dev/null \
  || { echo "frontend không truy cập được: $FRONTEND_URL" >&2; exit 1; }
curl -fsS --connect-timeout 5 --max-time 10 "$PROMETHEUS_URL/-/ready" -o /dev/null \
  || { echo "Prometheus không truy cập được: $PROMETHEUS_URL" >&2; exit 1; }
cd "$EVAL_DIR"
"$VENV/bin/python" session_trace.py "$SESSION_SPEC"

# Trạng thái đầu phiên phải do set-context.sh tạo ra (đọc từ kube-state-metrics, loadgen không có kubectl)
"$VENV/bin/python" - "$PROMETHEUS_URL" "$CTRL" <<'EOF'
import json, sys, urllib.parse, urllib.request
prom, ctrl = sys.argv[1:3]
SCALED = ["frontend", "cartservice", "checkoutservice", "currencyservice", "productcatalogservice",
          "recommendationservice", "adservice", "emailservice", "paymentservice", "shippingservice"]
def q(expr):
    url = prom.rstrip('/') + '/api/v1/query?' + urllib.parse.urlencode({'query': expr})
    with urllib.request.urlopen(url, timeout=10) as r:
        return json.load(r)['data']['result']
spec = {s['metric'].get('deployment'): float(s['value'][1])
        for s in q('kube_deployment_spec_replicas{namespace="online-boutique"}')}
n_hpa = len(q('kube_horizontalpodautoscaler_info{namespace="online-boutique"}'))
c = q('kube_deployment_spec_replicas{namespace="autoscaler",deployment="gnn-rl-autoscaler"}')
ctrl_pods = int(float(c[0]['value'][1])) if c else 0
errors = []
not_one = {d: spec.get(d) for d in SCALED if spec.get(d) != 1.0}
if not_one:
    errors.append(f'service chưa ở 1 replica: {not_one}')
if ctrl == 'hpa' and (n_hpa != len(SCALED) or ctrl_pods != 0):
    errors.append(f'phiên hpa cần 10 HPA và controller dừng; đang có {n_hpa} HPA, controller {ctrl_pods} pod')
if ctrl == 'autoscaler' and (n_hpa != 0 or ctrl_pods != 1):
    errors.append(f'phiên autoscaler cần 0 HPA và controller 1 pod; đang có {n_hpa} HPA, controller {ctrl_pods} pod')
if errors:
    print('[session] cụm chưa ở trạng thái đầu phiên ' + ctrl + ':', *errors, sep='\n  ', file=sys.stderr)
    print(f'  -> trên node-app chạy set-context.sh {ctrl} (Bước 10.2), chờ in "xong", rồi chạy lại', file=sys.stderr)
    sys.exit(1)
print(f'[session] trạng thái đầu phiên {ctrl}: 10 service 1 replica, {n_hpa} HPA, controller {ctrl_pods} pod')
EOF

mkdir -p "$OUT_DIR" "$LOG_DIR"
cp "$SESSION_SPEC" "$OUT_DIR/session.json"
rm -f "$RC"
export EVAL_CHILD=1 VENV RESULTS_BASE LOG_DIR MAX_CONCURRENT ENV_FILE
if [[ "${FOREGROUND:-0}" == "1" ]]; then
  set +e; bash "$0" "$CTRL" "$TAG" 2>&1 | tee "$LOG"; rc=${PIPESTATUS[0]}; echo "$rc" > "$RC"; exit "$rc"
fi
setsid nohup bash -c 'bash "$0" "$1" "$2"; echo $? > "$3"' "$0" "$CTRL" "$TAG" "$RC" > "$LOG" 2>&1 < /dev/null &
echo "[session] đã bắt đầu phiên $CTRL (chạy nền, khoảng 51 phút)."
echo "  theo dõi : tail -f $LOG"
echo "  xong khi : cat $RC   (0 = thành công)"
echo "  kết quả  : $OUT_DIR"
