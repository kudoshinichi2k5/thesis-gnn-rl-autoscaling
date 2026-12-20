"""Vòng lặp MAPE-K của controller autoscaler (PPO E89, hai nhánh).

Mỗi step_sec (10 s):  Monitor (Prometheus + Jaeger + p95 Istio) -> Analyze (nhánh GAT-GRU: GAT-GRU dự báo
                      t+1..t+6; nhánh reactive: không dự báo, chỉ dựng cửa sổ 18 bước)
Mỗi decision_period_sec (30 s): Plan (observation 226 chiều -> mặt nạ action -> PPO E89 chọn HOLD hoặc
một service ±1; giữ nguyên replica khi thiếu dữ liệu) -> Execute (PATCH deployments/scale)
Nhánh do gói PPO quyết định (forecast_representation của hợp đồng); mode phải khớp nhánh.
Ở nhánh reactive, gói GAT-GRU chỉ cung cấp lược đồ feature/cạnh/độ dài cửa sổ; predictor không được gọi.
Knowledge: /metrics, /healthz, Decision Log JSONL trong decision_log_dir.

Chạy trong pod:   python -m controller.main          (CONFIG_DIR=/config)
"""
from __future__ import annotations

import logging
import math
import os
import signal
import sys
import time

import numpy as np

import forecast_data as fd

from . import telemetry as tm
from .analyze import Forecaster, ForecastErrorTracker, verify_checksums
from .config import Policy, load_policy
from .env import ObservationBuilder, action_mask, decode_action, mask_string, uses_forecast
from .features import build_window, select
from .plan import PPOPolicy, check_bounds

log = logging.getLogger("autoscaler")


class Controller:
    def __init__(self, policy: Policy, monitor, k8s, forecaster: Forecaster, ppo: PPOPolicy,
                 decision_log: tm.DecisionLog | None = None, health: tm.Health | None = None):
        if ppo is None:
            raise RuntimeError("Controller cần PPO E89 đã nạp")
        self.p = policy
        self.monitor, self.k8s, self.fc, self.ppo = monitor, k8s, forecaster, ppo
        self.contract = ppo.contract
        if set(self.contract["scaled_services"]) != set(policy.scaled_services):
            raise ValueError("scaled_services của hợp đồng PPO khác ConfigMap")
        if policy.decision_period_sec != self.contract["decision_period_sec"]:
            raise ValueError(f"decision_period_sec của ConfigMap ({policy.decision_period_sec}) khác hợp đồng PPO "
                             f"({self.contract['decision_period_sec']})")
        self.uses_forecast = uses_forecast(self.contract)
        check_mode(policy.mode, self.contract)
        self.policy_label = "gatgru-ppo" if self.uses_forecast else "reactive-ppo"
        self.S = list(self.contract["all_services"])
        self.C = list(self.contract["scaled_services"])
        self.cooldown_sec = float(self.contract["cooldown_sec"])
        self.builder = ObservationBuilder(self.contract, forecaster.node_features, forecaster.targets)
        self.dlog = decision_log
        self.health = health or tm.Health(stale_after=3 * policy.step_sec + 30)
        self.errors = ForecastErrorTracker(forecaster.targets)
        # Cooldown của mặt nạ action phải sống qua lần khởi động lại: đọc lại từ Decision Log
        self.last_scale: dict[str, float] = (decision_log.recent_scales(time.time(), self.cooldown_sec)
                                             if decision_log else {})
        self.next_decision = 0.0
        self.jaeger_fail = 0
        self.arrays = None
        self.forecast = None
        self.quality: dict = {}
        self.health.set(True, [])

    # ------------------------------------------------------------------ Monitor + Analyze
    def observe(self, now: float) -> None:
        t0 = time.time()
        try:
            snap = self.monitor.fetch(now)
            self.quality = snap.quality
            self.arrays = build_window(snap, self.fc.edges, self.fc.window)
            if self.uses_forecast:
                self.errors.observe(self.arrays)
                self.forecast = self.fc.forecast(self.arrays)
                self.errors.add_forecast(self.arrays.step_ts[-1], self.p.step_sec, self.forecast)
        except Exception as exc:  # noqa: BLE001  (giữ vòng lặp sống, ghi lý do)
            log.exception("Monitor/Analyze lỗi: %s", exc)
            self.quality = {"prometheus_ok": False, "jaeger_ok": False, "istio_ok": False, "error": str(exc)}
            self.arrays, self.forecast = None, None
        self.jaeger_fail = 0 if self.quality.get("jaeger_ok") else self.jaeger_fail + 1
        for src in ("prometheus", "jaeger", "istio"):
            tm.DATA_OK.labels(src).set(1 if self.quality.get(f"{src}_ok") else 0)
        if self.quality.get("client_p95_ms") is not None:
            tm.CLIENT_P95.set(float(self.quality["client_p95_ms"]))
        if self.forecast is not None:
            for svc in self.p.scaled_services:
                s = fd.SERVICES.index(svc)
                for j, tgt in enumerate(self.fc.targets):
                    for h in (1, 3, 6):
                        tm.FORECAST.labels(svc, tgt, f"t{h}").set(float(self.forecast[h - 1, s, j]))
        for tgt, v in self.errors.mae().items():
            if v is not None:
                tm.FORECAST_ERR.labels(tgt).set(v)
        tm.CYCLE.set(time.time() - t0)
        self.health.beat()

    # ------------------------------------------------------------------ Plan + Execute
    def _hold_reason(self, state: dict) -> str | None:
        """Thiếu dữ liệu hoặc cụm khác giả định huấn luyện: giữ nguyên replica (không có cơ chế dự phòng nào khác)."""
        q = self.quality
        if q.get("error"):
            return f"lỗi Monitor/Analyze: {q['error']}"
        if not q.get("prometheus_ok"):
            return "mất dữ liệu Prometheus"
        if self.jaeger_fail >= self.p.jaeger_fail_cycles_before_hold:
            return f"mất Jaeger {self.jaeger_fail} chu kỳ"
        if not q.get("istio_ok") or q.get("client_p95_ms") is None:
            return f"không có p95 Istio của frontend ({q.get('note', '')})"
        if self.arrays is None:
            return "chưa có cửa sổ 18 bước"
        if self.uses_forecast and self.forecast is None:
            return "chưa có dự báo GAT-GRU"
        req = self.contract["app_cpu_request_per_pod"]
        bad = [f"{s}={state[s]['cpu_request']}" for s in self.S
               if state[s].get("cpu_request") is not None and abs(state[s]["cpu_request"] - float(req[s])) > 1e-9]
        if bad:
            return "CPU request của container ứng dụng khác hợp đồng E89: " + ", ".join(bad)
        return None

    def decide(self, now: float) -> dict:
        S, C = self.S, self.C
        state = self.k8s.state(S)
        desired = np.array([state[s]["replicas"] for s in S], dtype=float)
        ready = np.array([state[s]["ready"] for s in S], dtype=float)
        physical = np.array([state[s]["physical"] for s in S], dtype=float)
        cooldown = np.array([min(1.0, max(0.0, 1.0 - (now - self.last_scale.get(s, -1e18)) / self.cooldown_sec))
                             for s in S])
        reason = self._hold_reason(state)
        used = "hold" if reason else self.policy_label
        record = {"ts": now, "mode": self.p.mode, "arm": self.contract.get("arm"),
                  "contract_id": self.contract["contract_id"], "policy_used": used, "hold_reason": reason,
                  "quality": self.quality, "forecast_mae": self.errors.mae() if self.uses_forecast else None,
                  "client_p95_ms": self.quality.get("client_p95_ms"),
                  "desired": {s: int(desired[i]) for i, s in enumerate(S)},
                  "ready": {s: int(ready[i]) for i, s in enumerate(S)},
                  "physical": {s: int(physical[i]) for i, s in enumerate(S)},
                  "cooldown": {s: round(float(cooldown[S.index(s)]), 3) for s in C}}
        notes = []
        mask = None
        if reason:
            action = 0
        else:
            x, _ = select(self.arrays, self.fc.node_features, self.fc.edge_features)
            obs, _ = self.builder.build(x, self.forecast if self.uses_forecast else None,
                                          desired, ready, physical, cooldown,
                                          self.quality["client_p95_ms"])
            mask = action_mask(self.contract, desired, ready, physical, cooldown,
                               self.p.min_replicas, self.p.max_replicas)
            action, probs = self.ppo.act(obs, mask)
            record.update({"observation": [round(float(v), 5) for v in obs],
                           "action_mask": mask_string(mask),
                           "action_probs": [round(float(v), 5) for v in probs]})

        svc, delta = decode_action(self.contract, action)
        desired_scaled = {s: int(desired[S.index(s)]) for s in C}
        block = check_bounds(desired_scaled, svc, delta, self.p)
        if block:
            notes.append(f"bỏ action {action}: {block}")
            svc, delta = None, 0
        final = dict(desired_scaled)
        if svc is not None:
            final[svc] += delta
        execute = self.p.mode != "shadow" and used != "hold" and svc is not None
        done, failed = {}, {}
        if execute:
            try:
                self.k8s.scale(svc, final[svc])
                self.last_scale[svc] = now
                done[svc] = final[svc]
                tm.SCALES.labels(svc, "up" if delta > 0 else "down").inc()
            except Exception as exc:  # noqa: BLE001
                log.error("PATCH scale %s thất bại: %s", svc, exc)
                failed[svc] = str(exc)

        for s in C:
            tm.ACTION.labels(s).set(delta if s == svc else 0)
            tm.TARGET.labels(s).set(final[s])
        tm.ACTION_INDEX.set(action)
        tm.ACTION_ALLOWED.set(int(mask.sum()) if mask is not None else 1)
        tm.DECISIONS.labels(used, str(bool(done)).lower()).inc()

        if self.forecast is not None:
            ti = {t: self.fc.targets.index(t) for t in ("rps_in", "cpu_cores")}
            record["forecast"] = {s: {f"{t}_t{(h + 1) * self.p.step_sec}s": round(float(self.forecast[h, fd.SERVICES.index(s), ti[t]]), 4)
                                      for h in self.contract["forecast"]["horizon_index"] for t in ti}
                                  for s in C}
        label = "HOLD" if svc is None else f"{'UP' if delta > 0 else 'DOWN'} {svc}"
        record.update({"action": int(action), "action_label": label, "final": final, "notes": notes,
                       "executed": execute and bool(done), "scaled": done, "failed": failed,
                       "data_step_last": self.arrays.step_ts[-1] if self.arrays is not None else None})
        if self.dlog:
            self.dlog.write(record)
        log.info("quyết định [%s/%s] %s %s%s", self.p.mode, used, label,
                 "(thực thi)" if record["executed"] else "(không thực thi)", f" — {reason}" if reason else "")
        return record

    def cycle(self, now: float) -> dict | None:
        self.observe(now)
        if now >= self.next_decision:
            self.next_decision = now + self.p.decision_period_sec
            try:
                return self.decide(now)
            except Exception as exc:  # noqa: BLE001
                log.exception("Plan/Execute lỗi: %s", exc)
        return None


def check_mode(mode: str, contract: dict) -> None:
    """gatgru-ppo cần gói nhánh dùng dự báo, reactive-ppo cần gói nhánh không dự báo; shadow nhận cả hai."""
    need = {"gatgru-ppo": True, "reactive-ppo": False}.get(mode)
    if need is not None and need != uses_forecast(contract):
        raise ValueError(f"mode '{mode}' không khớp gói PPO đang nạp (nhánh '{contract.get('arm')}', "
                         f"{contract['forecast_representation']}): sửa ppo_dir/ppo_policy trong ConfigMap")


def startup(policy: Policy):
    """Kiểm tra gói model, nạp GAT-GRU và PPO E89. Lỗi ở đây làm pod khởi động thất bại."""
    n = verify_checksums(policy.gatgru_dir)
    log.info("GAT-GRU: checksum %d file OK", n)
    fc = Forecaster(policy.gatgru_dir, policy.gatgru_checkpoint)
    st = fc.self_test()
    log.info("GAT-GRU: %s, self-test OK (max_abs_diff=%.2e), window=%d, horizon=%d",
             fc.model_version, st["max_abs_diff"], fc.window, fc.horizon)

    ppo = PPOPolicy(policy.ppo_dir, policy.ppo_policy, fc.model_version)
    pt = ppo.self_test()
    check_mode(policy.mode, ppo.contract)
    log.info("PPO: %s (contract %s, nhánh %s), checksum %d file, self-test OK (%d mẫu, max_abs_diff=%.2e)",
             ppo.version, ppo.contract["contract_id"], ppo.contract.get("arm"), ppo.n_checked, pt["n"],
             pt["max_abs_diff"])
    if not ppo.uses_forecast:
        log.info("Nhánh reactive: GAT-GRU chỉ dùng cho lược đồ feature và cửa sổ, KHÔNG dự báo")
    if set(ppo.contract["scaled_services"]) != set(policy.scaled_services):
        raise ValueError("scaled_services của PPO khác ConfigMap")
    b = ppo.contract["replica_bounds"]
    if (b["min"], b["max"]) != (policy.min_replicas, policy.max_replicas):
        log.warning("replica_bounds của hợp đồng %s khác ConfigMap; mặt nạ action dùng ConfigMap", b)
    return fc, ppo


def main() -> int:
    logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"),
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s", stream=sys.stdout)
    policy = load_policy()
    log.info("Chính sách: mode=%s, %d service, replica %d..%d, p95 Istio cửa sổ %s",
             policy.mode, len(policy.scaled_services), policy.min_replicas, policy.max_replicas,
             policy.client_p95_window)
    health = tm.Health(stale_after=3 * policy.step_sec + 30)
    tm.serve(policy.http_port, health)

    from .execute import K8sClient
    from .monitor import Monitor

    fc, ppo = startup(policy)
    monitor = Monitor(policy)
    if not policy.restore_history_on_start:
        monitor.min_bucket = int(time.time() // policy.step_sec) * policy.step_sec
    ctrl = Controller(policy, monitor, K8sClient(policy.namespace, policy.field_manager), fc, ppo,
                      tm.DecisionLog(policy.decision_log_dir), health)
    if ctrl.last_scale:
        log.info("Cooldown khôi phục từ Decision Log: %s", ctrl.last_scale)
    tm.INFO.labels(policy.mode, ppo.contract["contract_id"],
                   (fc.model_version or "-") if ppo.uses_forecast else "-", ppo.version).set(1)

    stop = {"flag": False}
    signal.signal(signal.SIGTERM, lambda *_: stop.update(flag=True))
    signal.signal(signal.SIGINT, lambda *_: stop.update(flag=True))
    while not stop["flag"]:
        now = time.time()
        ctrl.cycle(now)
        nxt = (math.floor(time.time() / policy.step_sec) + 1) * policy.step_sec + 1   # +1 s sau mốc bước
        while not stop["flag"] and time.time() < nxt:
            time.sleep(min(0.5, max(0.0, nxt - time.time())))
    log.info("Dừng controller")
    return 0


if __name__ == "__main__":
    sys.exit(main())
