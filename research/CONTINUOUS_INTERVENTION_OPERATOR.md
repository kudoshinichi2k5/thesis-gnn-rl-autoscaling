# Handoff vận hành pilot can thiệp liên tục bốn arm

Registration: `load-testing/continuous-intervention-frontend-v1.json`.
Runtime đăng ký trước overhead truyền artifact: 2.580 giây (43 phút). Không chạy
chung với P2 v3. Archive raw dự kiến:
`dataset/continuous-intervention-v1/frontend-pilot-20261120.zip`.

## Đồng bộ có allowlist

Từ checkout trên máy người dùng (không dùng `--delete`):

```bash
rsync -av --relative \
  load-testing/continuous_intervention.py \
  load-testing/continuous-intervention-frontend-v1.json \
  load-testing/instrumentation_smoke.py \
  load-testing/continuous_capture.py \
  load-testing/cross_scenario_live_executor.py \
  load-testing/run-profile-loadgen.sh \
  load-testing/locustfile.py \
  load-testing/collect_metrics.py \
  load-testing/arrival_models.py \
  load-testing/scenarios/mmpp.py \
  research/analyze_continuous_requests.py \
  node-app:~/thesis-controller/
```

Trên `node-app`, đồng bộ đúng workload sources đã đăng ký sang loadgen:

```bash
cd ~/thesis-controller
source node-ips.env
rsync -av -e "ssh -i $HOME/.ssh/profiling_controller -o BatchMode=yes" \
  load-testing/{arrival_models.py,collect_metrics.py,locustfile.py,run-profile-loadgen.sh} \
  "ubuntu@${NODE_LOADGEN_FIXED_IP}:/home/ubuntu/load-testing/"
rsync -av -e "ssh -i $HOME/.ssh/profiling_controller -o BatchMode=yes" \
  load-testing/scenarios/mmpp.py \
  "ubuntu@${NODE_LOADGEN_FIXED_IP}:/home/ubuntu/load-testing/scenarios/"
```

## Biến dùng chung

```bash
cd ~/thesis-controller
source node-ips.env
export KUBE_CONTEXT="$(kubectl config current-context)"
export LOADGEN_TARGET="ubuntu@${NODE_LOADGEN_FIXED_IP}"
export OBSERVABILITY_TARGET="ubuntu@${NODE_OBSERVABILITY_FIXED_IP}"
export K3S_TARGET="ubuntu@${NODE_APP_FIXED_IP}"
export PILOT_OUTPUT="dataset/continuous-intervention-v1/frontend-pilot-20261120"
export CONTROLLER_KEY="$HOME/.ssh/profiling_controller"
```

## Preflight read-only

```bash
python3 -B load-testing/continuous_intervention.py \
  --preflight-only \
  --registration load-testing/continuous-intervention-frontend-v1.json \
  --output "$PILOT_OUTPUT" \
  --kube-context "$KUBE_CONTEXT" --namespace online-boutique \
  --loadgen-target "$LOADGEN_TARGET" \
  --observability-target "$OBSERVABILITY_TARGET" \
  --k3s-target "$K3S_TARGET" \
  --ssh-key "$CONTROLLER_KEY"
```

## Chạy pilot sau phê duyệt riêng

```bash
python3 -u -B load-testing/continuous_intervention.py \
  --execute --approve-live \
  --registration load-testing/continuous-intervention-frontend-v1.json \
  --output "$PILOT_OUTPUT" \
  --kube-context "$KUBE_CONTEXT" --namespace online-boutique \
  --loadgen-target "$LOADGEN_TARGET" \
  --observability-target "$OBSERVABILITY_TARGET" \
  --k3s-target "$K3S_TARGET" \
  --ssh-key "$CONTROLLER_KEY"
```

## Phân tích sau run

Chỉ chạy khi `execution_manifest.json` có `COMPLETE_RESTORED`,
`restore_verified=true`, `lock_released=true`:

```bash
python3 -B research/analyze_continuous_requests.py \
  --input "$PILOT_OUTPUT" \
  --output "${PILOT_OUTPUT}-analysis.json"
```

Analyzer bắt buộc xác minh trace, conservation, action thực thi, baseline tương
đương, lifecycle evidence và restoration. Thiếu attribution drain theo từng Pod
được ghi `UNAVAILABLE`; EndpointSlice removal không được coi là bằng chứng drain.
