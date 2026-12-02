# Kiến trúc triển khai K3s multi-node

Thư mục này chứa automation dựng lại môi trường benchmark trên OpenStack. K3s chạy trên ba máy trong cùng một cluster: một control-plane và hai worker giống nhau. Prometheus/Grafana/Jaeger và load generator tiếp tục chạy trên hai VM standalone để hạn chế nhiễu tài nguyên lên workload.

## Sơ đồ tổng thể

```text
             K3s cluster (private network 10.42.0.0/24)
     +------------------+       +--------------------+
     | node-app         |       | node-app-worker-1  |
     | control-plane    |------>| app workloads      |
     | label + taint    |       | label app-worker   |
     +--------+---------+       +--------------------+
           |                 +--------------------+
           +---------------->| node-app-worker-2  |
                       | app workloads      |
                       | label app-worker   |
                       +----------+---------+
                              |
[node-loadgen] -- HTTP/80 -- ServiceLB/K3s -+- Online Boutique
                              |
                cAdvisor :10250 <-----+---- Prometheus
                Istio/Envoy traces --------> Jaeger :9411
                                   Grafana :3000
                                   Prometheus :9090
                                   Jaeger UI :16686
```

## Năm node

| Node | Vai trò | Flavor | vCPU | Boot volume | Floating IP | Kubernetes placement |
|---|---|---|---:|---:|---|---|
| `node-app` | K3s control-plane | `gp.small-2c` (`00-0000-0002-02`) | 2 | 20 GB | Có | `node-role=control-plane`; taint `dedicated=control-plane:NoSchedule` |
| `node-app-worker-1` | K3s application worker | `gp.large-4c` (`00-0000-0008-04`) | 4 | 40 GB | Không | `node-role=app-worker`; nhận Online Boutique pods |
| `node-app-worker-2` | K3s application worker | `gp.large-4c` (`00-0000-0008-04`) | 4 | 40 GB | Không | `node-role=app-worker`; nhận Online Boutique pods |
| `node-observability` | Standalone monitoring/tracing | `gp.medium-4c` (`00-0000-0004-04`) | 4 | 50 GB | Có | Không thuộc cluster; Docker Compose |
| `node-loadgen` | Standalone load generator | `gp.small-1c` (`00-0000-0002-01`) | 1 | 30 GB | Có | Không thuộc cluster; Locust/load patterns |

Tổng theo flavor CPU và cấu hình volume là 15 vCPU và 180 GB. Với quota 16 vCPU/200 GB, còn 1 vCPU và 20 GB storage. Dung lượng RAM phải được đối chiếu với catalog flavor OpenStack trước khi apply và không được vượt quota 24 GB; không tự suy ra RAM từ tên flavor.

## Labels, taint và scheduling

- Server node được đặt tên Kubernetes cố định là `node-app`, gắn label `node-role=control-plane` và taint `dedicated=control-plane:NoSchedule` ngay trong `01-install-server.sh`, trước khi join worker. Điều này ngăn khoảng thời gian workload ứng dụng bị schedule nhầm lên control-plane.
- Hai agent được đặt tên `node-app-worker-1` và `node-app-worker-2`, mỗi node được gắn label `node-role=app-worker` sau khi đạt `Ready`.
- Istiod có `nodeSelector: node-role=control-plane` và toleration tương ứng với taint `dedicated=control-plane:NoSchedule`.
- Helm chart Online Boutique dùng preferred pod anti-affinity theo app label, topology `kubernetes.io/hostname`, weight `100`. Replicas cùng service được khuyến khích đặt trên hai worker khác nhau; đây là preference, không phải hard constraint. Taint control-plane là lớp chặn workload trên node-app.
- Các daemon/system pods có thể tiếp tục chạy trên control-plane nếu chúng toleration taint; mục tiêu là workload ứng dụng không chiếm tài nguyên control-plane.

## Luồng cài đặt

Thực hiện tuần tự; mỗi bước cần được xác nhận trước khi chuyển bước tiếp:

1. Từ repo root, nạp OpenStack credentials trong WSL/Bash, sau đó chạy Terraform `init`, `plan`, xem đủ 5 instance và đúng 3 Floating IP (control-plane, observability, loadgen), rồi mới `apply`.
2. Chạy `bash cluster-setup/00-generate-node-ips.sh`. File `node-ips.env` được sinh tự động, gồm floating IP cho ba node public và fixed IP cho cả hai worker.
3. Chạy `bash cluster-setup/01-install-server.sh`. Script cài K3s `v1.34.9+k3s1`, tải kubeconfig dùng endpoint `127.0.0.1:6443`, lưu `k3s-node-token.txt` với quyền `0600`, rồi label/taint node-app qua SSH.
   Trước khi dùng `kubectl` từ WSL, mở SSH tunnel tới API và giữ terminal đó hoạt động:

  ```bash
  source cluster-setup/node-ips.env
  ssh -i "$HOME/.ssh/kltn_autoscaling" -N \
    -L 127.0.0.1:6443:127.0.0.1:6443 \
    -o ExitOnForwardFailure=yes -o ServerAliveInterval=30 \
    "ubuntu@${NODE_APP_FLOATING_IP}"
  ```
4. Export kubeconfig và join từng worker qua control-plane bằng ProxyJump:

  ```bash
  export KUBECONFIG="$HOME/.kube/config"
  source cluster-setup/node-ips.env
  bash cluster-setup/01b-install-worker.sh "$NODE_WORKER1_FIXED_IP"
  bash cluster-setup/01b-install-worker.sh "$NODE_WORKER2_FIXED_IP"
  ```

  Script đợi mỗi worker tối đa 60 giây. Nếu chưa `Ready`, nó lấy `journalctl -u k3s-agent` qua ProxyJump và dừng.
5. Chạy `bash cluster-setup/02-install-istio.sh`. Istio `1.31.0` và Istiod được pin vào control-plane; tracing provider dùng Jaeger fixed/private IP cổng `9411`.
6. Chạy `bash cluster-setup/03-deploy-online-boutique.sh`. Script vendor chart, áp dụng lại probe patch và anti-affinity, rồi deploy trong namespace `online-boutique`.
7. Xem pod/service và thử scale frontend lên 2 replicas để xác nhận preferred anti-affinity phân tán chúng giữa hai worker. Scale frontend về 1 sau phép thử.
8. Service `frontend-external` là LoadBalancer. K3s ServiceLB dùng host port của Service (mặc định HTTP port `80`); security group Terraform có rule `frontend-http` TCP/80. Truy cập Floating IP của control-plane cần ServiceLB pod/listener hoạt động trên node đó.
9. Chạy `bash cluster-setup/04-setup-monitoring.sh`. Script sinh file-based discovery từ fixed IP mới của control-plane và hai worker; Prometheus scrape cả ba kubelet tại TCP/10250.
10. Chạy `bash cluster-setup/05-setup-tracing.sh` để áp Telemetry sampling 10% và restart deployment để Envoy nhận cấu hình.
11. Chạy `bash cluster-setup/06-setup-loadgen.sh` để đồng bộ `load-testing/` lên `node-loadgen`, tạo virtual environment và cài dependency.
12. Chạy `bash cluster-setup/07-setup-hpa.sh apply` trước khi thu dataset baseline; dùng `status` để kiểm tra và `delete` khi chuyển sang controller khác.

## Script và file

- `00-generate-node-ips.sh`: lấy Terraform output; không sửa tay `node-ips.env`.
- `01-install-server.sh`: cài K3s server, cấp kubeconfig/token, và đặt label/taint trước worker.
- `01b-install-worker.sh`: nhận một worker private IP, xác thực IP thuộc một trong hai worker, SSH qua control-plane, cài K3s agent, chờ Ready, label node và in danh sách node.
- `verify-istio-injection.sh`: tạo pod server-side dry-run để xác nhận MutatingWebhookConfiguration thêm `istio-proxy`; với `--check-existing`, kiểm tra mọi pod đang chạy trong namespace. Script 02/03/05 gọi helper và dừng nếu admission injection không đạt.
- `02-install-istio.sh`: cài Istio, cấu hình tài nguyên, scheduling Istiod và Jaeger extension provider.
- `03-deploy-online-boutique.sh`: vendor/install Helm chart và áp patch có thể tái tạo sau `rsync --delete`.
- `04-setup-monitoring.sh`: tạo RBAC, kubeconfig KSM, Prometheus config và file SD target list rồi triển khai Docker Compose ở node-observability.
- `05-setup-tracing.sh`: bật Telemetry sampling 10%, restart ứng dụng và kiểm tra rollout frontend.
- `06-setup-loadgen.sh`: cài dependency và đồng bộ code sinh tải lên `node-loadgen`.
- `07-setup-hpa.sh`: apply/delete/status HPA baseline cho các deployment được cấu hình.
- `istio-tracing.yaml`: Istio Telemetry resource dùng provider `external-jaeger`.
- `node-ips.env`: file runtime được sinh từ Terraform và bị gitignore.
- `k3s-node-token.txt`: token join worker, secret bị gitignore; không commit/in nội dung.

## Quota và dữ liệu benchmark

- Quota: tối đa 16 vCPU, 24 GB RAM, 200 GB storage.
- CPU theo flavor IDs: 15 vCPU tổng. Boot volume: 180 GB tổng.
- Cần xác nhận tổng RAM flavor từ OpenStack trước `apply`; Terraform không khai báo RAM trực tiếp.
- Giữ cố định K3s `v1.34.9+k3s1`, Istio `1.31.0`, requests/limits, replica count, scheduling policy và sampling rate giữa các lượt benchmark nếu cần so sánh dataset.
- `preferred` anti-affinity không đảm bảo rải replica tuyệt đối khi node thiếu tài nguyên hoặc scheduler có ràng buộc khác; kiểm tra node placement thực tế.

## Luồng metrics và traces

- Prometheus scrape HTTPS `/metrics/cadvisor` trên ba fixed IP cổng `10250`, xác thực bằng token kubelet; discovery list được `04-setup-monitoring.sh` sinh trong `monitoring-stack/file_sd/kubelet-targets.json`.
- Kube-state-metrics chạy standalone trong Docker, đọc Kubernetes API bằng ServiceAccount `ksm-reader` và scrape tại `kube-state-metrics:8080`.
- Istio/Envoy gửi Zipkin spans tới Jaeger trên node-observability cổng `9411`; Jaeger UI ở `16686`, Prometheus ở `9090`, Grafana ở `3000`.
- Locust chạy trên node-loadgen riêng; không dùng loadgenerator template upstream vì script vendor xóa template đó.

## Kiểm toán chỉ đọc từ một nơi

Từ WSL tại repository root, chạy một entrypoint để kiểm tra K3s, monitoring và OpenStack mà không cần SSH thủ công vào từng VM:

```bash
bash cluster-setup/read-only-audit.sh
```

Script đọc IP hiện tại từ file runtime `cluster-setup/node-ips.env`, SSH tới `node-app` và `node-observability`, rồi kiểm tra cả worker qua Kubernetes API. OpenStack CLI được chạy ngay trên WSL để lấy VM/security-group inventory; cần CLI đã đăng nhập vào đúng project. Mặc định SSH dùng `~/.ssh/kltn_autoscaling`; nếu key ở nơi khác, chạy `SSH_KEY="$HOME/.ssh/<key>" bash cluster-setup/read-only-audit.sh`. Nạp key vào SSH agent trước nếu key được bảo vệ bằng passphrase; script dùng `BatchMode` và không hỏi/ghi passphrase.

Entry point này chỉ gọi lệnh đọc, không lấy nội dung Secret, thay đổi tài nguyên, chạy workload hay scale replica. Mỗi mục lỗi được in rõ; script vẫn chạy tiếp các nguồn còn lại và trả exit code khác `0` nếu có kiểm tra không hoàn tất. Nếu một IP trong file runtime đã cũ, cập nhật file bằng quy trình Terraform hiện có rồi chạy lại.

Phần OpenStack dùng danh sách VM/port tổng hợp thay vì truy vấn từng VM; mỗi lời gọi có timeout mặc định 10 giây và thông báo riêng nếu timeout/lỗi. Với OpenStack API phản hồi chậm, có thể tăng giới hạn, ví dụ `OPENSTACK_CALL_TIMEOUT=20 bash cluster-setup/read-only-audit.sh`.

## Bảo mật

### Xoay token scrape Istio cho P2 (mã nguồn, chưa xác nhận triển khai)

Các file `p2-istio-token-rotation-rbac.yaml`, `p2-istio-token-rotator.py`, `p2-istio-token-rotator.service` và `p2-istio-token-rotator.timer` là cấu hình bổ sung cho việc xoay token của job Prometheus `p2-istio-envoy`. Chúng không nằm trong luồng cài đặt `00`–`07` ở trên; sự hiện diện của file không chứng minh timer đang chạy trên VM.

- Role trong namespace `online-boutique` chỉ cho ServiceAccount `kube-system/prometheus-remote` tạo TokenRequest cho `p2-istio-reader`.
- Script chạy trên `node-observability`, đọc token xác thực và CA trong `/home/ubuntu/monitoring-stack`, yêu cầu token mới có hạn 8 giờ, thay file `p2-istio-token.txt`, tạo lại container Prometheus và chỉ báo thành công khi cả 13 target Istio của job đều UP. Nếu kiểm tra thất bại, script phục hồi file token trước đó và thử tạo lại Prometheus.
- Timer systemd được khai báo chạy mỗi 4 giờ theo UTC, có độ trễ ngẫu nhiên tối đa 5 phút. Trước khi triển khai cần kiểm tra endpoint Kubernetes API `10.42.0.208:6443`, đường dẫn file, quyền truy cập, tên job và số target theo môi trường hiện tại. Việc áp RBAC, cài service/timer và xác nhận trạng thái thực tế cần thực hiện riêng.

- Không commit hoặc chia sẻ `k3s-node-token.txt`, kubeconfig, Prometheus token, `ksm-kubeconfig`, OpenRC credentials, SSH private key hoặc Terraform state.
- Token kubelet hiện gắn quyền `system:kubelet-api-admin`; bảo vệ/rotate nếu có dấu hiệu bị lộ.
- Các UI và một số security-group rules có thể đang mở rộng cho lab. Giới hạn ingress tới IP quản trị trước khi dùng lâu dài.
- Không in token ra terminal khi tạo worker; script truyền token qua stdin của SSH.
### Baseline Tài nguyên (Sau khi cài K3s + Istio)
```text
Allocated resources:
  (Total limits may be over 100 percent, i.e., overcommitted.)
  Resource           Requests     Limits
  --------           --------     ------
  cpu                400m (20%)   500m (25%)
  memory             396Mi (20%)  682Mi (34%)
  ephemeral-storage  0 (0%)       0 (0%)
  hugepages-1Gi      0 (0%)       0 (0%)
--
Allocated resources:
  (Total limits may be over 100 percent, i.e., overcommitted.)
  Resource           Requests      Limits
  --------           --------      ------
  cpu                1200m (30%)   13 (325%)
  memory             1408Mi (17%)  6912Mi (87%)
  ephemeral-storage  0 (0%)        0 (0%)
  hugepages-1Gi      0 (0%)        0 (0%)
--
Allocated resources:
  (Total limits may be over 100 percent, i.e., overcommitted.)
  Resource           Requests      Limits
  --------           --------      ------
  cpu                1420m (35%)   15125m (378%)
  memory             1992Mi (25%)  8448Mi (106%)
  ephemeral-storage  0 (0%)        0 (0%)
  hugepages-1Gi      0 (0%)        0 (0%)
```
