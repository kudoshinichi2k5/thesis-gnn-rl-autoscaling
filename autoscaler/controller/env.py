"""Hợp đồng PPO E80: observation 226 chiều, action Discrete(21) có mặt nạ.

Cài đặt lại đúng các hàm tham chiếu của notebook huấn luyện
(notebooks/rl/E80_SINGLE_PREDICTIVE_CRITIC_REUSE_491520.ipynb, cell "reference_functions.py"):
    build_raw_observation, policy_observation, causal_telemetry_history, append_client_qos,
    build_action_mask.
Test offline (autoscaler/tests/test_controller_offline.py) chạy chính các hàm trong notebook trên cùng
dữ liệu và đối chiếu từng phần tử với cài đặt ở đây.

Mọi mảng theo service dùng thứ tự `all_services` của hợp đồng (trùng thứ tự 11 nút của GAT-GRU);
`scaled_services` (10 service, thứ tự của PPO) chọn ra bằng chỉ số CI.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

import forecast_data as fd


class ContractError(ValueError):
    pass


def load_contract(path: str | Path) -> dict:
    c = json.loads(Path(path).read_text(encoding="utf-8"))
    validate_contract(c)
    return c


def validate_contract(c: dict) -> None:
    errs = []
    if list(c.get("all_services", [])) != list(fd.SERVICES):
        errs.append("all_services khác thứ tự 11 nút của GAT-GRU (forecast_data.SERVICES)")
    scaled = list(c.get("scaled_services", []))
    if len(scaled) != 10 or not set(scaled) <= set(fd.SERVICES) or set(scaled) & set(c.get("fixed_services", [])):
        errs.append("scaled_services phải gồm 10 service của mô hình, không trùng fixed_services")
    if len(c.get("per_service_features", [])) != 6 or len(c.get("global_features", [])) != 5:
        errs.append("cần 6 per_service_features và 5 global_features")
    if len(c.get("obs_scale_105", [])) != 105 or not all(float(v) > 0 for v in c.get("obs_scale_105", [])):
        errs.append("obs_scale_105 phải có 105 giá trị dương")
    if c.get("observation_dim") != 226:
        errs.append("observation_dim phải là 226")
    a = c.get("action_space", {})
    if a.get("type") != "Discrete" or a.get("n") != 1 + 2 * len(scaled):
        errs.append("action_space phải là Discrete(1 + 2 x số scaled_services)")
    f = c.get("forecast", {})
    if f.get("targets_order") != ["cpu_cores", "rps_in"] or len(f.get("horizon_index", [])) != 2:
        errs.append("forecast cần targets_order [cpu_cores, rps_in] và 2 horizon_index")
    # Các giá trị dưới đây được cài cứng trong ObservationBuilder: hợp đồng phải khớp, không được lệch im lặng
    if f.get("clip_min") != 0.0:
        errs.append("forecast.clip_min phải là 0.0 (raw_base chặn dự báo tại 0)")
    h = c.get("history", {})
    if (h.get("blocks"), h.get("bins_per_block"), h.get("targets_order")) != (6, 3, ["cpu_cores", "rps_in"]):
        errs.append("history phải là 6 khối x 3 bin, targets_order [cpu_cores, rps_in] (history() cài cứng)")
    if c.get("decision_period_sec") != 30:
        errs.append("decision_period_sec phải là 30 (chu kỳ quyết định lúc huấn luyện E80)")
    req = c.get("app_cpu_request_per_pod", {})
    if set(req) != set(fd.SERVICES) or not all(float(v) > 0 for v in req.values()):
        errs.append("app_cpu_request_per_pod cần giá trị dương cho đủ 11 service")
    if float(c.get("cooldown_sec", 0)) <= 0 or float(c.get("client_qos", {}).get("scale_ms", 0)) <= 0:
        errs.append("cooldown_sec và client_qos.scale_ms phải dương")
    if errs:
        raise ContractError("Hợp đồng PPO không hợp lệ: " + "; ".join(errs))


class ObservationBuilder:
    """Dựng observation 226 chiều từ cửa sổ 18 bước (đúng feature của GAT-GRU) và trạng thái Deployment."""

    def __init__(self, contract: dict, node_features: list, targets: list):
        self.c = contract
        self.S = list(contract["all_services"])
        self.C = list(contract["scaled_services"])
        self.CI = np.array([self.S.index(s) for s in self.C])
        self.fe = self.S.index("frontend")
        self.redis = self.S.index("redis-cart")
        nf = list(node_features)
        self.i_cpu, self.i_rps, self.i_p95 = nf.index("cpu_cores"), nf.index("rps_in"), nf.index("latency_p95_ms")
        self.n_node_features = len(nf)
        self.request = np.array([float(contract["app_cpu_request_per_pod"][s]) for s in self.S])
        self.scale = np.asarray(contract["obs_scale_105"], dtype=np.float64)
        self.signed = int(contract.get("signed_slot", 62))
        self.h_idx = [int(h) for h in contract["forecast"]["horizon_index"]]
        self.t_idx = [list(targets).index(t) for t in contract["forecast"]["targets_order"]]
        # Thang của lịch sử telemetry: đúng thang dự báo (cpu: 65+4j, rps: 66+4j) như lúc huấn luyện
        self.cpu_scale = np.array([self.scale[65 + 4 * j] for j in range(len(self.C))])
        self.rps_scale = np.array([self.scale[66 + 4 * j] for j in range(len(self.C))])
        self.qos_scale = float(contract["client_qos"]["scale_ms"])

    def raw_base(self, x, forecast, desired, ready, physical, cooldown) -> np.ndarray:
        """build_raw_observation(predictive=True): 105 giá trị thô."""
        x = np.asarray(x, dtype=np.float32)
        desired, ready, physical, cooldown = (np.asarray(a, dtype=float) for a in (desired, ready, physical, cooldown))
        if x.shape != (18, len(self.S), self.n_node_features) or not np.isfinite(x).all():
            raise ValueError(f"Cửa sổ GAT-GRU sai shape hoặc có NaN: {x.shape}")
        for a in (desired, ready, physical, cooldown):
            if a.shape != (len(self.S),) or not np.isfinite(a).all():
                raise ValueError("Trạng thái Deployment sai shape hoặc có NaN")
        if not (np.all(physical >= ready) and np.all((cooldown >= 0) & (cooldown <= 1))):
            raise ValueError("Cần physical >= ready và cooldown trong [0, 1]")
        cpu = np.maximum(x[-1, :, self.i_cpu], 0.)
        util = cpu / np.maximum(self.request * physical, 1e-9)
        rates = np.maximum(x[:, :, self.i_rps], 0.)
        current, previous = rates[-3:].mean(axis=0), rates[-6:-3].mean(axis=0)
        fe = self.fe
        span_present = bool(rates[-1, fe] > 0)
        span_p95 = max(0., float(x[-1, fe, self.i_p95])) if span_present else 0.
        CI = self.CI
        base = np.column_stack([util[CI], current[CI], desired[CI], ready[CI], physical[CI], cooldown[CI]]).ravel()
        base = np.r_[base, current[fe], span_p95, current[fe] - previous[fe], util[self.redis],
                     float(span_present)].astype(np.float32)
        pred = np.asarray(forecast)
        if pred.shape != (6, len(self.S), 2) or not np.isfinite(pred).all():
            raise ValueError(f"Dự báo GAT-GRU sai shape hoặc có NaN: {pred.shape}")
        out = np.array([pred[h, i, k] for i in CI for h in self.h_idx for k in self.t_idx], dtype=np.float32)
        return np.r_[base, np.maximum(out, 0.)].astype(np.float32)

    def policy_observation(self, raw) -> np.ndarray:
        raw = np.asarray(raw, dtype=np.float64)
        if raw.shape != self.scale.shape or not np.isfinite(raw).all() or np.any(np.delete(raw, self.signed) < 0):
            raise ValueError("Observation thô sai shape, có NaN, hoặc có giá trị âm ngoài slot xu hướng")
        return (np.sign(raw) * np.log1p(np.abs(raw) / self.scale)).astype(np.float32)

    def history(self, x) -> np.ndarray:
        """causal_telemetry_history: 6 khối 30 s x 10 service x (cpu, rps)."""
        x = np.asarray(x, dtype=np.float64)
        ci = self.CI
        cpu = np.maximum(x[:, ci, self.i_cpu], 0.).reshape(6, 3, len(ci)).mean(axis=1) / self.cpu_scale
        rps = np.maximum(x[:, ci, self.i_rps], 0.).reshape(6, 3, len(ci)).mean(axis=1) / self.rps_scale
        return np.log1p(np.stack([cpu, rps], axis=-1)).reshape(-1).astype(np.float32)

    def client_qos(self, p95_ms) -> np.float32:
        v = float(p95_ms)
        if not np.isfinite(v) or v < 0:
            raise ValueError("p95 phía client không hợp lệ hoặc không có")
        return np.float32(np.log1p(v / self.qos_scale))

    def build(self, x, forecast, desired, ready, physical, cooldown, client_p95_ms):
        """-> (obs[226], raw[105])"""
        raw = self.raw_base(x, forecast, desired, ready, physical, cooldown)
        obs = np.r_[self.policy_observation(raw), self.history(x), self.client_qos(client_p95_ms)].astype(np.float32)
        if obs.shape != (self.c["observation_dim"],) or not np.isfinite(obs).all():
            raise ValueError("Observation có NaN/Inf hoặc sai số chiều")
        return obs, raw


def action_mask(contract, desired, ready, physical, cooldown, min_replicas, max_replicas) -> np.ndarray:
    """build_action_mask của notebook (pod_budget=None như lúc huấn luyện: không có trần tổng), thêm trần
    max_replicas mỗi service chỉ có khi triển khai. Chỉ ràng buộc khả thi, không ưu tiên action nào."""
    S, C = list(contract["all_services"]), list(contract["scaled_services"])
    CI = [S.index(s) for s in C]
    desired, ready, physical, cooldown = (np.asarray(a, dtype=float) for a in (desired, ready, physical, cooldown))
    m = np.zeros(1 + 2 * len(C), dtype=bool)
    m[0] = True
    for j, i in enumerate(CI):
        stable = desired[i] == ready[i] == physical[i] and cooldown[i] <= 1e-9
        m[1 + 2 * j] = stable and desired[i] > min_replicas
        m[2 + 2 * j] = stable and desired[i] < max_replicas
    return m


def decode_action(contract, action: int):
    """-> (service | None, delta). 0 = HOLD; 1+2j = DOWN; 2+2j = UP."""
    a = int(action)
    C = list(contract["scaled_services"])
    if not 0 <= a < 1 + 2 * len(C):
        raise ValueError(f"Action {a} ngoài khoảng")
    if a == 0:
        return None, 0
    return C[(a - 1) // 2], (1 if a % 2 == 0 else -1)


def mask_string(mask) -> str:
    return "".join("1" if v else "0" for v in mask)
