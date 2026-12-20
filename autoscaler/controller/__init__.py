"""Controller autoscaler PPO E89 cho Online Boutique (vòng lặp MAPE-K), hai nhánh: GAT-GRU + PPO và PPO reactive.

Module:
  config      đọc chính sách từ ConfigMap (mount thành thư mục /config)
  monitor     Monitor: thu Prometheus + Jaeger bằng CHÍNH code của load-testing/collect_metrics.py; p95 Istio của frontend
  features    dựng X/E bằng CHÍNH forecast_data.build_run_arrays (giống hệt lúc huấn luyện)
  analyze     Analyze: GAT-GRU (fine-tune, khởi tạo từ v05 seed 4) dự báo t+1..t+6 (chỉ nhánh GAT-GRU), tự kiểm tra, sai số online
  env         hợp đồng PPO E89: observation 226 chiều theo nhánh, mặt nạ action, giải mã Discrete(21)
  plan        Plan: nạp MaskablePPO E89 của nhánh, self-test, kiểm tra biên cuối trước khi scale
  execute     Execute: đọc trạng thái (desired/ready/physical) và PATCH deployments/scale qua Kubernetes API
  telemetry   /metrics, /healthz, Decision Log (JSONL), khôi phục cooldown
  main        vòng lặp chính
"""
