"""
export_instances.py - xuất số pod của từng Deployment theo thời gian trong một phiên, từ
kube-state-metrics qua Prometheus (node-loadgen không có kubectl). Chạy sau khi phiên kết thúc.

    python export_instances.py --prometheus http://<OBS_IP>:9090 --start <epoch> --end <epoch> \
        --out <OUT_DIR> [--step 10] [--namespace online-boutique]

Ghi <OUT_DIR>/instances.csv: timestamp, deployment, ready, desired
    ready   = kube_deployment_status_replicas_ready  (pod Ready: dùng cho chỉ số instance)
    desired = kube_deployment_spec_replicas          (số bộ điều khiển yêu cầu; desired > ready
              kéo dài nghĩa là pod Pending vì cụm hết chỗ)
Nếu Prometheus không có series ready, dùng kube_deployment_status_replicas_available và ghi lại
trong instances_meta.json.
"""
import argparse
import csv
import json
import os
import sys
import urllib.parse
import urllib.request


def query_range(base, promql, start, end, step):
    qs = urllib.parse.urlencode({'query': promql, 'start': start, 'end': end, 'step': step})
    with urllib.request.urlopen(f"{base.rstrip('/')}/api/v1/query_range?{qs}", timeout=60) as r:
        payload = json.load(r)
    if payload.get('status') != 'success':
        raise RuntimeError(f'Prometheus trả về lỗi cho {promql}: {payload}')
    out = {}
    for series in payload['data']['result']:
        dep = series['metric'].get('deployment')
        for ts, v in series['values']:
            out[(int(float(ts)), dep)] = float(v)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--prometheus', required=True)
    ap.add_argument('--start', type=int, required=True)
    ap.add_argument('--end', type=int, required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--step', type=int, default=10)
    ap.add_argument('--namespace', default='online-boutique')
    a = ap.parse_args()

    sel = f'{{namespace="{a.namespace}"}}'
    ready_metric = 'kube_deployment_status_replicas_ready'
    ready = query_range(a.prometheus, ready_metric + sel, a.start, a.end, a.step)
    if not ready:
        ready_metric = 'kube_deployment_status_replicas_available'
        ready = query_range(a.prometheus, ready_metric + sel, a.start, a.end, a.step)
    desired = query_range(a.prometheus, 'kube_deployment_spec_replicas' + sel, a.start, a.end, a.step)
    if not ready:
        sys.exit('Không có series số pod nào từ kube-state-metrics trong khoảng thời gian của phiên')

    os.makedirs(a.out, exist_ok=True)
    with open(os.path.join(a.out, 'instances.csv'), 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(['timestamp', 'deployment', 'ready', 'desired'])
        for key in sorted(set(ready) | set(desired)):
            w.writerow([key[0], key[1], ready.get(key, ''), desired.get(key, '')])
    meta = dict(ready_metric=ready_metric, desired_metric='kube_deployment_spec_replicas',
                start=a.start, end=a.end, step=a.step, namespace=a.namespace,
                deployments=sorted({k[1] for k in ready}), samples=len(ready))
    with open(os.path.join(a.out, 'instances_meta.json'), 'w') as f:
        json.dump(meta, f, indent=1)
    print(f"[instances] {len(ready)} mẫu ({ready_metric}), {len(meta['deployments'])} Deployment -> "
          f"{os.path.join(a.out, 'instances.csv')}")


if __name__ == '__main__':
    main()
