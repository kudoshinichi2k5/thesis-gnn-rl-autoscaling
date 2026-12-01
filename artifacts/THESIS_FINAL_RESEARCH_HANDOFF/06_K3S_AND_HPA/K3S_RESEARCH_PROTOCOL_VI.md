# Protocol K3s/HPA

Chưa thực hiện live mutation. Trước campaign phải kiểm tra context/namespace, node readiness, HPA ownership, tracing, Prometheus/Istio metrics, client logging và clock bounds. Không để HPA và PPO cùng điều khiển một Deployment.

Mỗi episode cần run ID, seed, baseline state, abort threshold, raw receipts, hashes và recovery-to-baseline. API ACK, Pod Ready, Deployment Available và client impact phải được lưu riêng.
