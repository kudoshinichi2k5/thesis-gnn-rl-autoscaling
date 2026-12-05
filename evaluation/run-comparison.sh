#!/usr/bin/env bash
# Đối chứng HPA và autoscaler MAPE-K (GAT-GRU + PPO E80) trên CÙNG một trace (session-v1.json).
# Chạy trên MÁY BUILD từ thư mục gốc repo, điều khiển các node qua SSH:
#   node-app     -> set-context.sh (đổi bộ điều khiển, đưa mọi service về 1 replica), collect-evidence.sh
#   node-loadgen -> evaluation/run-session.sh (phát trace, ghi từng request, xuất số pod)
#
# Thứ tự AB: phiên A = hpa, phiên B = autoscaler. Mỗi phiên chạy liền một mạch hết trace
# (P0 -> NHPP -> MMPP -> P4, khoảng 50 phút), bắt đầu từ mọi service 1 replica.
# Kết thúc: cụm về đúng snapshot (set-context.sh restore).
#
# Usage:
#   bash evaluation/run-comparison.sh --node-app <user@host> --loadgen <user@host> --snap <SNAP_DIR_trên_node-app> \
#        [--tag <tên_phiên>] [--controllers "hpa autoscaler"] [--key ~/.ssh/kltn_autoscaling] \
#        [--no-restore] [--dry-run] --yes
#   --controllers "autoscaler" chỉ chạy lại một phiên (cùng --tag) khi phiên đó lỗi.
#
# CẢNH BÁO: thay đổi cụm dùng chung (bật/xóa HPA, đổi replica). Cần sự đồng ý của người phụ trách cụm.
set -euo pipefail

NODE_APP=""; LOADGEN=""; SNAP=""; KEY="$HOME/.ssh/kltn_autoscaling"
TAG="session-v1-$(date +%Y%m%d-%H%M)"; CONTROLLERS="hpa autoscaler"
RESTORE=1; DRY=0; YES=0
EVAL_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
REPO="$(cd -- "$EVAL_DIR/.." && pwd)"
HPA_SRC="$REPO/k8s-manifests/hpa/hpa-online-boutique.yaml"
RESULTS_BASE='~/evaluation-results'; EVIDENCE_BASE='~/evaluation-evidence'
HPA_REMOTE='~/evaluation-hpa-baseline.yaml'

while [[ $# -gt 0 ]]; do
  case "$1" in
    --node-app) NODE_APP="$2"; shift 2 ;;
    --loadgen) LOADGEN="$2"; shift 2 ;;
    --snap) SNAP="$2"; shift 2 ;;
    --key) KEY="$2"; shift 2 ;;
    --tag) TAG="$2"; shift 2 ;;
    --controllers) CONTROLLERS="$2"; shift 2 ;;
    --no-restore) RESTORE=0; shift ;;
    --dry-run) DRY=1; shift ;;
    --yes) YES=1; shift ;;
    -h|--help) sed -n '2,19p' "$0"; exit 0 ;;
    *) echo "Tham số không hợp lệ: $1" >&2; exit 2 ;;
  esac
done
[[ -n "$NODE_APP" && -n "$LOADGEN" && -n "$SNAP" ]] || { echo "Thiếu --node-app, --loadgen hoặc --snap (xem --help)" >&2; exit 2; }
[[ "$TAG" =~ ^[A-Za-z0-9._-]+$ ]] || { echo "--tag chỉ gồm chữ, số, . _ -" >&2; exit 2; }
for c in $CONTROLLERS; do [[ "$c" =~ ^(hpa|autoscaler)$ ]] || { echo "Bộ điều khiển không hợp lệ: $c" >&2; exit 2; }; done

SSH_OPTS=(-i "$KEY" -o BatchMode=yes -o ServerAliveInterval=30 -o ServerAliveCountMax=6)
rssh() { local host="$1"; shift; ssh "${SSH_OPTS[@]}" "$host" "$@"; }

PY="$(command -v python3 || command -v python)"
DURATION="$(cd "$EVAL_DIR" && "$PY" -c "import session_trace as st; print(st.phase_bounds(st.load_spec('session-v1.json'))[-1][2])")"
N="$(wc -w <<< "$CONTROLLERS")"

echo "=== Kế hoạch đối chứng ==="
echo "Phiên         : $TAG"
echo "Bộ điều khiển : $CONTROLLERS (theo thứ tự)"
(cd "$EVAL_DIR" && "$PY" session_trace.py session-v1.json | sed 's/^/Trace         : /')
echo "Thời gian     : khoảng $(( N * (DURATION / 60 + 8) )) phút (${DURATION}s mỗi phiên + reset, warm-up, xuất dữ liệu)"
echo "Kết quả       : loadgen:${RESULTS_BASE}/${TAG}/<bộ_điều_khiển>/"
echo "Bằng chứng    : node-app:${EVIDENCE_BASE}/${TAG}/<bộ_điều_khiển>/"
echo "HPA baseline  : $HPA_SRC với maxReplicas 15 -> node-app:${HPA_REMOTE}"
echo "Khôi phục     : node-app:${SNAP}"
if [[ "$DRY" == "1" ]]; then echo "(dry-run: không thực thi gì)"; exit 0; fi
if [[ "$YES" != "1" ]]; then echo; echo "Chưa chạy. Thêm --yes sau khi đã được người phụ trách cụm đồng ý."; exit 1; fi

# ---------- Preflight ----------
echo "[preflight] SSH, snapshot, controller, loadgen..."
rssh "$NODE_APP" 'sudo -n true' || { echo "node-app: không có sudo không mật khẩu" >&2; exit 1; }
rssh "$NODE_APP" "test -f $SNAP/hpa.restore.json -a -f $SNAP/replicas.txt" \
  || { echo "node-app: snapshot $SNAP thiếu hpa.restore.json hoặc replicas.txt" >&2; exit 1; }
if [[ "$CONTROLLERS" == *autoscaler* ]]; then
  rssh "$NODE_APP" 'sudo k3s kubectl -n autoscaler get deploy gnn-rl-autoscaler >/dev/null' \
    || { echo "node-app: controller chưa được triển khai (Bước 8 của DEPLOY_AUTOSCALER_MODELS.md)" >&2; exit 1; }
fi
rssh "$LOADGEN" 'test -r ~/load-testing/node-ips.env' \
  || { echo "loadgen: thiếu ~/load-testing/node-ips.env (FRONTEND_URL, NODE_OBSERVABILITY_FIXED_IP)" >&2; exit 1; }
for c in $CONTROLLERS; do
  if rssh "$LOADGEN" "test -e ${RESULTS_BASE}/${TAG}/$c/requests.csv"; then
    echo "loadgen: ${RESULTS_BASE}/${TAG}/$c đã có kết quả. Dùng --tag khác hoặc xóa thư mục đó." >&2; exit 1
  fi
done

echo "[preflight] đồng bộ script lên node-app và loadgen..."
rssh "$NODE_APP" 'rm -rf ~/autoscaler-scripts-new'
scp -q -i "$KEY" -r "$REPO/autoscaler/scripts" "$NODE_APP:~/autoscaler-scripts-new"
rssh "$NODE_APP" 'rm -rf ~/autoscaler-scripts && mv ~/autoscaler-scripts-new ~/autoscaler-scripts'
rsync -a --delete --exclude 'results/' --exclude '__pycache__/' --exclude 'test_*.py' \
  -e "ssh ${SSH_OPTS[*]}" "$EVAL_DIR/" "$LOADGEN:~/evaluation/"

if [[ "$CONTROLLERS" == *hpa* ]]; then
  # HPA baseline như khi thu dataset: CPU 70%, 1..15 replica (file trong repo ghi maxReplicas 10).
  sed 's/^\( *maxReplicas:\) *[0-9]\+/\1 15/' "$HPA_SRC" | rssh "$NODE_APP" "cat > $HPA_REMOTE"
  n_hpa="$(rssh "$NODE_APP" "grep -c 'kind: *HorizontalPodAutoscaler' $HPA_REMOTE")"
  max_set="$(rssh "$NODE_APP" "grep -E '^ *maxReplicas:' $HPA_REMOTE | awk '{print \$2}' | sort -u | tr '\n' ' '")"
  [[ "$n_hpa" == "10" && "$max_set" == "15 " ]] \
    || { echo "HPA baseline không đúng (có $n_hpa HPA, maxReplicas = $max_set)" >&2; exit 1; }
  echo "[preflight] HPA baseline: 10 HPA, CPU 70%, maxReplicas 15"
fi

# Chỉ khôi phục snapshot khi MỌI phiên đã xong. Khi lỗi hoặc bị ngắt: KHÔNG tự khôi phục, KHÔNG tự
# bật HPA; cụm giữ nguyên ngữ cảnh đang chạy để kiểm tra lỗi.
COMPLETED=0
on_exit() {
  if [[ "$COMPLETED" != "1" ]]; then
    echo "[cleanup] dừng giữa chừng: KHÔNG khôi phục, KHÔNG bật HPA. Sau khi xử lý lỗi, trên node-app:" >&2
    echo "          bash ~/autoscaler-scripts/set-context.sh restore --yes --snap $SNAP" >&2
  elif [[ "$RESTORE" == "1" ]]; then
    echo "[cleanup] hoàn tất: khôi phục trạng thái trong snapshot..."
    rssh "$NODE_APP" "bash ~/autoscaler-scripts/set-context.sh restore --yes --snap $SNAP" || \
      echo "[cleanup] KHÔNG khôi phục được tự động; chạy tay: set-context.sh restore --yes --snap $SNAP" >&2
  else
    echo "[cleanup] bỏ qua khôi phục (--no-restore)."
  fi
}
trap on_exit EXIT

run_session() {  # $1 = hpa | autoscaler
  local ctrl="$1" args="" run_tag rc
  [[ "$ctrl" == "hpa" ]] && args="--hpa-manifest $HPA_REMOTE"
  echo; echo "---- Phiên $ctrl ----"
  # Dừng controller, xóa HPA, mọi service về 1 replica, bật đúng một bộ điều khiển (autoscaler chờ 200 s)
  rssh "$NODE_APP" "bash ~/autoscaler-scripts/set-context.sh $ctrl --yes $args"

  run_tag="${TAG}-${ctrl}"
  rssh "$LOADGEN" "EVAL_BG=1 TAG='$run_tag' bash ~/evaluation/run-session.sh '$ctrl' ${RESULTS_BASE}/${TAG}/$ctrl"
  local deadline=$(( $(date +%s) + DURATION + 1800 ))
  until rssh "$LOADGEN" "test -f ~/evaluation-logs/$run_tag.rc"; do
    (( $(date +%s) < deadline )) || { echo "Quá thời gian chờ phiên $run_tag" >&2; exit 1; }
    sleep 60
  done
  rc="$(rssh "$LOADGEN" "cat ~/evaluation-logs/$run_tag.rc")"
  if [[ "$rc" != "0" ]]; then
    echo "Phiên $ctrl thất bại (mã $rc). Xem loadgen:~/evaluation-logs/$run_tag.log" >&2
    echo "Xóa loadgen:${RESULTS_BASE}/${TAG}/$ctrl rồi chạy lại với --tag $TAG --controllers \"$ctrl ...\"" >&2
    exit 1
  fi
  # Bằng chứng: ai đã đặt spec.replicas (HPA = kube-controller-manager, controller = gnn-rl-autoscaler)
  rssh "$NODE_APP" "bash ~/autoscaler-scripts/collect-evidence.sh ${EVIDENCE_BASE}/${TAG}/$ctrl --since $(( DURATION + 900 ))" \
    || echo "Cảnh báo: thu bằng chứng lỗi cho phiên $ctrl" >&2
  echo "Phiên $ctrl xong."
}

for c in $CONTROLLERS; do run_session "$c"; done
COMPLETED=1

echo
echo "=== Hoàn tất ==="
echo "Chuyển kết quả về repo (bản trên node bị xóa sau khi chép):"
echo "  mkdir -p evaluation/results/$TAG"
echo "  rsync -av --remove-source-files -e 'ssh -i $KEY' $LOADGEN:${RESULTS_BASE}/$TAG/ evaluation/results/$TAG/"
echo "  rsync -av --remove-source-files -e 'ssh -i $KEY' $NODE_APP:${EVIDENCE_BASE}/$TAG/ evaluation/results/$TAG/evidence/"
echo "  ssh -i $KEY $LOADGEN 'find ${RESULTS_BASE} -mindepth 1 -type d -empty -delete'"
echo "  ssh -i $KEY $NODE_APP 'find ${EVIDENCE_BASE} -mindepth 1 -type d -empty -delete'"
echo "Tính chỉ số: python evaluation/evaluate.py evaluation/results/$TAG"
