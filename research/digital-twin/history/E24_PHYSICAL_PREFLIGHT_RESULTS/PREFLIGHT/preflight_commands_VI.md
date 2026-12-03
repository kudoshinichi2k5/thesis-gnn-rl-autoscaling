# Lệnh preflight chỉ đọc và log

Context hiện tại đã được đọc bằng `kubectl config get-contexts -o name` và không được query vì là `aks-tasktracker-dev`, không phải thesis K3s. Danh sách thực tế chỉ có:

```text
aks-tasktracker-dev
arn:aws:eks:ap-southeast-1:820242917493:cluster/nt548-eks-cluster
arn:aws:eks:us-east-1:306989527393:cluster/eks-cluster
arn:aws:eks:us-east-1:306989527393:cluster/nt531-eks-cluster
```

Sau khi VPN/kubeconfig thesis được khôi phục, chạy chỉ đọc với context cụ thể, không dùng context mặc định:

```text
kubectl --context <THESIS_CONTEXT> cluster-info
kubectl --context <THESIS_CONTEXT> version -o yaml
kubectl --context <THESIS_CONTEXT> get namespace online-boutique -o json
kubectl --context <THESIS_CONTEXT> -n online-boutique get deploy,pod,hpa -o json
kubectl --context <THESIS_CONTEXT> get pods -A -o json
kubectl --context <THESIS_CONTEXT> get nodes -o json
kubectl --context <THESIS_CONTEXT> get events --all-namespaces --sort-by=.lastTimestamp -o json
kubectl --context <THESIS_CONTEXT> -n online-boutique get deploy -o json
```

Nếu kubeconfig chỉ tồn tại trên `node-app`, remediation read-only là:

```text
ssh -i ~/.ssh/kltn_autoscaling ubuntu@192.168.120.242 'sudo k3s kubectl config view --raw'
```

Lưu ý: lệnh trên chỉ được chạy sau khi VPN/SSH connectivity được khôi phục; không ghi kubeconfig/token vào archive. Kết nối E24 đã thử `ssh -o BatchMode=yes -o StrictHostKeyChecking=yes -o ConnectTimeout=5 -i ~/.ssh/kltn_autoscaling ubuntu@192.168.120.242 hostname` và nhận `Connection timed out`.

Prometheus chỉ đọc sau khi xác định cùng cluster và endpoint:

```text
python SOURCE/measurement.py collect --authorize-read-only --prometheus <VERIFIED_PROMETHEUS_URL> --namespace online-boutique --start <EPOCH_START> --end <EPOCH_END> --out PREFLIGHT/metrics.json
```

Không được dùng snapshot giả này để finalize manifest hoặc chạy `--execute`.
