#!/usr/bin/env bash
# Chạy MỘT phiên đối chứng trên node-loadgen: phát trace của phiên (session-v1.json) bằng driver
# luồng mở, ghi từng request phía client, rồi xuất số pod theo thời gian từ Prometheus.
# Script KHÔNG đổi bộ điều khiển của cụm (loadgen không có kubectl): run-comparison.sh gọi
# set-context.sh trên node-app trước khi gọi script này.
#
#   bash ~/evaluation/run-session.sh <bộ_điều_khiển> <OUT_DIR>
#       bộ_điều_khiển : hpa | autoscaler (nhãn ghi vào session_meta.json)
#
# Env:
#   SESSION_SPEC   (~/evaluation/session-v1.json)
#   ENV_FILE       (~/load-testing/node-ips.env)  cần FRONTEND_URL, NODE_OBSERVABILITY_FIXED_IP
#   VENV           (~/evaluation-venv)            venv Locust riêng của evaluation/
#   MAX_CONCURRENT (400, như dataset)
#   EVAL_BG=1      chạy nền (setsid nohup); log ở $LOG_DIR/$TAG.log, mã thoát ở $LOG_DIR/$TAG.rc
#   TAG, LOG_DIR   (~/evaluation-logs)
set -euo pipefail

CTRL="${1:?Usage: run-session.sh <hpa|autoscaler> <OUT_DIR>}"
OUT_DIR="${2:?thiếu OUT_DIR}"
[[ "$CTRL" =~ ^(hpa|autoscaler)$ ]] || { echo "Bộ điều khiển phải là hpa hoặc autoscaler" >&2; exit 2; }

EVAL_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
SESSION_SPEC="${SESSION_SPEC:-$EVAL_DIR/session-v1.json}"
ENV_FILE="${ENV_FILE:-$HOME/load-testing/node-ips.env}"
VENV="${VENV:-$HOME/evaluation-venv}"
LOG_DIR="${LOG_DIR:-$HOME/evaluation-logs}"
MAX_CONCURRENT="${MAX_CONCURRENT:-400}"
OUT_DIR="${OUT_DIR/#\~/$HOME}"

# Chế độ nền: chạy lại chính script trong setsid/nohup rồi thoát ngay (mất SSH không dừng phiên).
if [[ "${EVAL_BG:-0}" == "1" && -z "${EVAL_CHILD:-}" ]]; then
  : "${TAG:?EVAL_BG=1 cần TAG}"
  mkdir -p "$LOG_DIR"
  rm -f "$LOG_DIR/$TAG.rc"
  export RC_FILE="$LOG_DIR/$TAG.rc" EVAL_CHILD=1
  setsid nohup bash -c 'bash "$0" "$@"; echo $? > "$RC_FILE"' "$0" "$CTRL" "$OUT_DIR" \
    > "$LOG_DIR/$TAG.log" 2>&1 < /dev/null &
  echo "started $TAG"
  exit 0
fi

[[ -r "$ENV_FILE" ]] || { echo "Không đọc được $ENV_FILE" >&2; exit 1; }
source "$ENV_FILE"
: "${FRONTEND_URL:?FRONTEND_URL thiếu trong $ENV_FILE}"
: "${NODE_OBSERVABILITY_FIXED_IP:?NODE_OBSERVABILITY_FIXED_IP thiếu trong $ENV_FILE}"
PROMETHEUS_URL="http://${NODE_OBSERVABILITY_FIXED_IP}:9090"

if [[ ! -x "$VENV/bin/locust" ]]; then
  echo "[session] tạo venv Locust tại $VENV ..."
  python3 -m venv "$VENV"
  "$VENV/bin/python" -m pip install --disable-pip-version-check -q -r "$EVAL_DIR/requirements-loadgen.txt"
fi

if [[ -e "$OUT_DIR/requests.csv" ]]; then
  echo "$OUT_DIR đã có kết quả của một phiên: xóa hoặc dùng thư mục khác" >&2; exit 1
fi
mkdir -p "$OUT_DIR"
cp "$SESSION_SPEC" "$OUT_DIR/session.json"

echo "[session] preflight: frontend, Prometheus, kube-state-metrics, trace..."
curl -fsS --connect-timeout 5 --max-time 10 "$FRONTEND_URL" -o /dev/null \
  || { echo "frontend không truy cập được: $FRONTEND_URL" >&2; exit 1; }
curl -fsS --connect-timeout 5 --max-time 10 "$PROMETHEUS_URL/-/ready" -o /dev/null \
  || { echo "Prometheus không truy cập được: $PROMETHEUS_URL" >&2; exit 1; }
cd "$EVAL_DIR"
read -r DURATION DRAIN < <("$VENV/bin/python" -c "
import session_trace as st
s = st.load_spec('$OUT_DIR/session.json')
print(st.phase_bounds(s)[-1][2], int(s.get('drain_sec', 60)))")
"$VENV/bin/python" session_trace.py "$OUT_DIR/session.json"

# Số pod lúc bắt đầu (chỉ ghi lại; set-context.sh đã đưa mọi service về 1 replica)
pods_now() {
  curl -fsS --max-time 10 "$PROMETHEUS_URL/api/v1/query" \
    --data-urlencode "query=sum(kube_deployment_spec_replicas{namespace=\"online-boutique\"})" \
    | "$VENV/bin/python" -c 'import json,sys; r=json.load(sys.stdin)["data"]["result"]; print(int(float(r[0]["value"][1])) if r else "null")'
}
PODS_AT_START="$(pods_now || echo null)"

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
{"controller": "$CTRL", "frontend_url": "$FRONTEND_URL", "prometheus_url": "$PROMETHEUS_URL",
 "start": $START, "end": $END, "duration_sec": $DURATION, "drain_sec": $DRAIN,
 "max_concurrent": $MAX_CONCURRENT, "deployment_replicas_at_start": $PODS_AT_START,
 "locust_exit_code": $LOCUST_EXIT}
META

# Chờ Prometheus scrape mẫu cuối rồi xuất số pod của cả phiên
sleep 20
"$VENV/bin/python" export_instances.py --prometheus "$PROMETHEUS_URL" \
  --start "$START" --end "$END" --out "$OUT_DIR"

[[ -f "$OUT_DIR/driver_report.json" ]] || { echo "Thiếu driver_report.json: driver không chạy hết" >&2; exit 1; }
echo "[session] xong $CTRL (locust exit $LOCUST_EXIT): $OUT_DIR"
