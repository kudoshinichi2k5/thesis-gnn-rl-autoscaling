# Cấu hình cluster nghiên cứu

**Cập nhật:** 14/11/2026

Tài liệu này tổng hợp cấu hình **được khai báo trong repository**. Các giá trị bên dưới
không chứng minh hạ tầng hiện đang tồn tại hoặc đang healthy. Địa chỉ IP thực tế, RAM của
flavor, trạng thái node/pod, placement, HPA, metrics và tracing phải được kiểm tra trên
OpenStack/K3s trước mỗi campaign.

## 1. Kiến trúc tổng thể

```mermaid
flowchart LR
    LG["node-loadgen<br/>Locust"] -->|HTTP :80| CP["node-app<br/>K3s control-plane"]
    CP --- W1["node-app-worker-1<br/>Online Boutique"]
    CP --- W2["node-app-worker-2<br/>Online Boutique"]
    W1 -->|cAdvisor :10250| OBS["node-observability<br/>Prometheus / Grafana / Jaeger"]
    W2 -->|cAdvisor :10250| OBS
    CP -->|cAdvisor :10250| OBS
    W1 -->|Envoy Zipkin :9411| OBS
    W2 -->|Envoy Zipkin :9411| OBS
```

Hệ thống có năm VM. Chỉ `node-app` và hai `node-app-worker-*` thuộc cluster K3s;
observability và load generator chạy độc lập để giảm nhiễu tài nguyên lên workload.
Đây là cluster nghiên cứu non-HA với một control-plane.

## 2. Inventory OpenStack

| Node | Vai trò | Flavor | vCPU | Boot volume | Floating IP |
|---|---|---|---:|---:|---|
| `node-app` | K3s control-plane | `gp.small-2c` / `00-0000-0002-02` | 2 | 20 GB | Có |
| `node-app-worker-1` | K3s application worker | `gp.large-4c` / `00-0000-0008-04` | 4 | 40 GB | Không |
| `node-app-worker-2` | K3s application worker | `gp.large-4c` / `00-0000-0008-04` | 4 | 40 GB | Không |
| `node-observability` | Monitoring và tracing | `gp.medium-4c` / `00-0000-0004-04` | 4 | 50 GB | Có |
| `node-loadgen` | Locust và collector | `gp.small-1c` / `00-0000-0002-01` | 1 | 30 GB | Có |

Tổng cấu hình là **15 vCPU và 180 GB boot volume**. Quota dự án được tài liệu hóa là
16 vCPU, 24 GB RAM và 200 GB storage, còn dư 1 vCPU và 20 GB storage. Terraform không
khai báo RAM trực tiếp; phải đối chiếu catalog flavor để xác nhận tổng RAM không vượt 24 GB.

Các VM dùng Ubuntu 22.04 từ image ID trong `terraform.tfvars`. Mỗi VM boot từ Cinder
volume có `delete_on_termination=true`. Floating IP chỉ được cấp cho control-plane,
observability và loadgen; worker được truy cập bằng fixed IP qua ProxyJump `node-app`.

## 3. Mạng và cổng

| Thành phần | Giá trị khai báo |
|---|---|
| External network | `Public_Net` |
| Private network / subnet | `k8s-cluster-net` / `k8s-cluster-subnet` |
| Private CIDR | `10.42.0.0/24` |
| Pod CIDR | `10.244.0.0/16` |
| Service CIDR | `10.96.0.0/16` |
| CNI | Flannel VXLAN, UDP `8472` |
| DNS qua DHCP | `1.1.1.1`, `8.8.8.8` |
| Kubernetes API | TCP `6443` |
| Frontend | TCP `80`, K3s ServiceLB |
| Kubelet/cAdvisor | TCP `10250` |
| NodePort dự phòng | TCP `30000-32767` |
| Prometheus / Grafana | TCP `9090` / `3000` |
| Jaeger Zipkin / UI | TCP `9411` / `16686` |

Security group hiện mở SSH, Kubernetes API, HTTP frontend, NodePort, Prometheus, Grafana,
Jaeger UI và ICMP từ `0.0.0.0/0`. Flannel, kubelet metrics và Jaeger collector được giới
hạn theo security group nội bộ. Đây là cấu hình lab; nên giới hạn các rule public theo IP
quản trị trước khi vận hành lâu dài.

Private CIDR là giá trị cấu hình mẫu và phải được xác nhận không overlap trước khi apply.
Floating IP thực tế được sinh vào `cluster-setup/node-ips.env`; không ghi IP hoặc secret
runtime vào tài liệu hay source control.

## 4. K3s, Istio và scheduling

| Mục | Cấu hình |
|---|---|
| K3s | `v1.34.9+k3s1` |
| Control-plane | `node-app`, Traefik tắt, ServiceLB giữ bật |
| Worker | `node-app-worker-1`, `node-app-worker-2` |
| Control-plane label | `node-role=control-plane` |
| Control-plane taint | `dedicated=control-plane:NoSchedule` |
| Worker label | `node-role=app-worker` |
| Istio | `1.31.0`, profile `minimal` |
| Istiod resources | request `200m/256Mi`, limit `500m/512Mi` |
| Sidecar injection | namespace `online-boutique` bật `istio-injection=enabled` |
| Workload placement | preferred pod anti-affinity, weight `100`, topology hostname |

Istiod được pin lên control-plane bằng nodeSelector và toleration. Online Boutique được
trải trên hai worker theo preferred anti-affinity; đây là preference, không đảm bảo tuyệt
đối. Cần kiểm tra placement thực tế sau deploy và sau mỗi scale event.

## 5. Online Boutique

Load generator trong chart upstream bị xóa; Locust chạy trên `node-loadgen`. Namespace ứng
dụng là `online-boutique`. Mỗi service khởi đầu với một replica nếu không có override runtime.
`redis-cart` giữ cố định một replica và không thuộc HPA/controller comparison.

| Service | CPU request / limit | Memory request / limit |
|---|---:|---:|
| frontend | `150m / 500m` | `128Mi / 256Mi` |
| adservice | `150m / 500m` | `256Mi / 512Mi` |
| cartservice | `150m / 500m` | `256Mi / 512Mi` |
| checkoutservice | `150m / 500m` | `128Mi / 256Mi` |
| currencyservice | `150m / 500m` | `128Mi / 256Mi` |
| paymentservice | `150m / 500m` | `256Mi / 512Mi` |
| productcatalogservice | `150m / 500m` | `128Mi / 256Mi` |
| shippingservice | `150m / 500m` | `128Mi / 256Mi` |
| emailservice | `100m / 1000m` | `128Mi / 512Mi` |
| recommendationservice | `150m / 1000m` | `256Mi / 512Mi` |

Email và recommendation được patch liveness/readiness probe với initial delay 60 giây và
timeout 5 giây. Frontend nội bộ là ClusterIP; `frontend-external` là LoadBalancer và được
K3s ServiceLB expose qua TCP/80.

## 6. Baseline HPA và không gian điều khiển nghiên cứu

HPA baseline áp dụng cho 10 stateless service, dùng `ContainerResource` CPU của container
`server`:

- min/max replica: `1/10`;
- CPU target: `70%` so với CPU request;
- scale-up không có stabilization window, tối đa `100%` hoặc 4 Pod mỗi 15 giây;
- scale-down có stabilization 300 giây, tối đa 1 Pod mỗi 60 giây;
- `redis-cart` không scale ngang.

Campaign nhận dạng Digital Twin chỉ điều khiển năm service: `frontend`, `cartservice`,
`currencyservice`, `productcatalogservice`, `recommendationservice`. Mỗi service nằm trong
dải 1-3 replica, tổng budget ứng dụng tối đa 17 Pod. HPA phải được xóa khi chuyển sang
controller khác để tránh hai control loop cùng ghi replica count.

## 7. Observability và load generation

`node-observability` chạy Docker Compose:

| Thành phần | Image / cấu hình chính |
|---|---|
| Prometheus | `prom/prometheus:v2.54.1`, scrape interval 10 giây, TSDB volume |
| Grafana | `grafana/grafana:11.2.0`, port 3000 |
| kube-state-metrics | `v2.13.0`, đọc API qua kubeconfig riêng |
| Jaeger | `all-in-one:1.60.0`, Badger persistent, TTL span 3 giờ |

Prometheus scrape `/metrics/cadvisor` của cả ba node K3s qua HTTPS `:10250` và scrape
kube-state-metrics tại `:8080`. Istio/Envoy gửi Zipkin span tới Jaeger `:9411`; Telemetry
sampling được đặt ở **10%**. Raw span được export sau mỗi run vì Jaeger chỉ giữ cửa sổ cứu
hộ ba giờ.

`node-loadgen` chạy Locust và collector trong virtual environment riêng. Protocol v6.2
khai báo trần concurrency 2000, cửa sổ đo 30 giây, mỗi run 2100 giây và safety envelope
frontend peak không quá 60 RPS, `rho_peak` không quá 1,3. Đây là cấu hình protocol nghiên
cứu, không phải capacity đã được xác nhận của cluster.

## 8. Kiểm tra live trước campaign

Các kiểm tra tối thiểu cần có bằng chứng mới trước khi chạy:

```bash
terraform -chdir=terraform-openstack/environments/dev plan
kubectl get nodes -o wide
kubectl get pods -n online-boutique -o wide
kubectl get svc -n online-boutique
kubectl get hpa -n online-boutique
kubectl top nodes
kubectl top pods -n online-boutique --containers
```

Ngoài ra cần xác nhận Istio sidecar injection, ServiceLB listener TCP/80, Prometheus target,
Jaeger trace, fixed/floating IP và RAM flavor. Không dùng tài liệu cấu hình làm bằng chứng
thay cho các kết quả live này.

## 9. Nguồn cấu hình

- `terraform-openstack/environments/dev/terraform.tfvars.example`
- `terraform-openstack/environments/dev/main.tf`
- `cluster-setup/01-install-server.sh`
- `cluster-setup/01b-install-worker.sh`
- `cluster-setup/02-install-istio.sh`
- `cluster-setup/03-deploy-online-boutique.sh`
- `k8s-manifests/online-boutique/values-override.yaml`
- `k8s-manifests/hpa/hpa-online-boutique.yaml`
- `monitoring-stack/docker-compose.yml`
- `monitoring-stack/prometheus.yml`
- `load-testing/profiling-plan.json`
