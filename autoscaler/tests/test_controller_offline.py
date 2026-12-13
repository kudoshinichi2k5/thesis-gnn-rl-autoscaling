"""Kiểm tra controller KHÔNG cần cụm: phát lại một run trong dataset như thể đang chạy online.

0. Monitor: đệm Jaeger theo bước, cửa sổ, chất lượng dữ liệu; p95 Istio của frontend (giả lập Prometheus).
1. Chuyển đổi định dạng: node_frame/svc_frame/edge_frame cho cùng kết quả với file CSV collect_metrics.py ghi.
2. Feature online == feature huấn luyện (dataset/processed/gatgru/runs_raw.npz) trên nhiều cửa sổ.
3. Đầu-cuối: CSV run test -> feature online -> GAT-GRU -> khớp dự báo test đã lưu
   (artifacts/gatgru/v05_selected_features_final/gatgru_selected_predictions_test.npz).
   Kiểm bằng v05 seed 0 vì chỉ v05 có dự báo test đã lưu; bản fine-tune dùng CÙNG kiến trúc,
   feature, scaler và code suy luận, nên đường ống đã kiểm cũng là đường ống của bản fine-tune.
4. Gói GAT-GRU triển khai (bản fine-tune, khởi tạo từ v05 seed 4): nguồn gốc, checksum, self-test,
   phiên bản khớp hợp đồng nhánh e89-gatgru.
5. Hợp đồng E89, cả hai nhánh: observation 226 chiều và mặt nạ action của controller == hàm tham chiếu chạy
   NGUYÊN VĂN từ notebook E89 (cell reference_functions.py; matched_observation.observation_226 cho nhánh
   reactive; forecast_innovation.encode cho nhánh GAT-GRU), trên cửa sổ thật và trạng thái Deployment ngẫu nhiên.
6. Mặt nạ action (ổn định, cooldown, min/max; không có trần tổng như lúc huấn luyện), giải mã action,
   kiểm tra biên cuối.
7. Vòng lặp đầy đủ với Kubernetes giả và PPO giả đúng hợp đồng: gatgru-ppo thực thi một ±1, cooldown 90 s;
   reactive-ppo không gọi GAT-GRU, slot dự báo = 0; mode phải khớp nhánh của gói; shadow không thực thi;
   hold khi mất Jaeger, Prometheus, p95 Istio, hoặc CPU request khác hợp đồng; cooldown khôi phục từ Decision Log.
8. (Khi có sb3-contrib và checkpoint E89) đóng gói PPO E89 thật của hai nhánh, kiểm nhận dạng nhánh,
   self-test, chạy vòng lặp với PPO thật.

Chạy từ thư mục gốc repo (cần numpy, pandas, torch, prometheus_client, requests; phần 8 cần thêm
gymnasium, stable-baselines3, sb3-contrib; KHÔNG cần kubernetes hay cụm):
    python autoscaler/tests/test_controller_offline.py
"""
import json
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
for p in (ROOT / "autoscaler", ROOT / "autoscaler/rl", ROOT / "modeling-common", ROOT / "load-testing",
          ROOT / "autoscaler/scripts"):
    sys.path.insert(0, str(p))

import numpy as np            # noqa: E402
import pandas as pd           # noqa: E402

import collect_metrics as cm  # noqa: E402
import forecast_data as fd    # noqa: E402
import package_gatgru as pg   # noqa: E402
from controller import monitor as mon                                        # noqa: E402
from controller.analyze import Forecaster, verify_checksums                  # noqa: E402
from controller.config import Policy                                         # noqa: E402
from controller.env import ObservationBuilder, action_mask, decode_action, load_contract  # noqa: E402
from controller.main import check_mode                                       # noqa: E402
from controller.features import build_window, select                        # noqa: E402
from controller.main import Controller                                       # noqa: E402
from controller.plan import check_bounds                                     # noqa: E402
from controller.telemetry import DecisionLog                                 # noqa: E402

ART = ROOT / "artifacts/gatgru/v05_selected_features_final"
RAW = ROOT / "dataset/raw"
NPZ = ROOT / "dataset/processed/gatgru/runs_raw.npz"
CONTRACT = ROOT / "autoscaler/rl/observation_contract.json"
NOTEBOOK = ROOT / "notebooks/rl/KLTN_R57_2_E89_SINGLE_MODEL_SEED2027_KAGGLE.ipynb"
ARMS = ("e89-gatgru", "e89-reactive")
MODE_OF = {"e89-gatgru": "gatgru-ppo", "e89-reactive": "reactive-ppo"}
STEP = fd.STEP_SEC
N_WIN = 18 + fd.WARMUP_DROP
CLIENT_P95_MS = 180.0
PASS = []
SKIP = []


def ok(msg):
    PASS.append(msg)
    print(f"  [ OK ] {msg}")


def skip(msg):
    SKIP.append(msg)
    print(f"  [SKIP] {msg}")


class ReplaySource:
    """Đọc CSV của một run như fd.load_runs, trả Snapshot cho cửa sổ [start, end)."""

    def __init__(self, run_dir):
        d = Path(run_dir)
        self.meta = json.loads((d / "meta.json").read_text())
        self.S = self.meta["start"] - self.meta["start"] % STEP
        self.node = fd._read(d / "node_metrics.csv")
        self.svc = fd._read(d / "service_metrics.csv")
        self.edge = fd._read(d / "edge_metrics.csv")
        self.drop_jaeger = False
        self.drop_prom = False
        self.drop_istio = False

    def ts_of_index(self, i):            # chỉ số X (sau warm-up) -> đầu bước
        return self.S + (i + fd.WARMUP_DROP) * STEP

    def snapshot(self, end):
        start = end - N_WIN * STEP
        cut = lambda df: df[(df.timestamp >= start) & (df.timestamp < end)].reset_index(drop=True)  # noqa: E731
        node = cut(self.node).iloc[0:0] if self.drop_prom else cut(self.node)
        svc = cut(self.svc).iloc[0:0] if self.drop_jaeger else cut(self.svc)
        edge = cut(self.edge).iloc[0:0] if self.drop_jaeger else cut(self.edge)
        last = node[node.timestamp == end - STEP]
        q = {"prometheus_ok": last["service"].nunique() >= 10, "jaeger_ok": not self.drop_jaeger}
        if self.drop_istio:
            q.update(istio_ok=False, client_p95_ms=None, note="không có series istio_requests_total của frontend")
        else:
            q.update(istio_ok=True, client_p95_ms=CLIENT_P95_MS, note="")
        return mon.Snapshot(start, end, STEP, node, svc, edge, q)


class ReplayMonitor:
    def __init__(self, src, lag=0):
        self.src, self.lag = src, lag

    def fetch(self, now):
        end = int((now - self.lag) // STEP) * STEP
        return self.src.snapshot(end)


class FakeK8s:
    """Deployment giả: desired = ready = physical (đã ổn định), CPU request theo hợp đồng E89."""

    def __init__(self, contract, req_override=None):
        self.req = {s: float(v) for s, v in contract["app_cpu_request_per_pod"].items()}
        self.req.update(req_override or {})
        self.rep = {s: 1 for s in contract["all_services"]}
        self.calls = []

    def state(self, services):
        return {s: {"replicas": self.rep[s], "ready": self.rep[s], "physical": self.rep[s],
                    "cpu_request": self.req[s]} for s in services}

    def scale(self, s, n):
        self.calls.append((s, n))
        self.rep[s] = n


class StubPPO:
    """PPO giả đúng hợp đồng (không cần sb3-contrib): chọn UP frontend khi mặt nạ cho phép, ngược lại HOLD."""

    def __init__(self, arm="e89-gatgru"):
        self.contract = load_contract(CONTRACT, arm)
        self.uses_forecast = arm == "e89-gatgru"
        self.version = "stub"
        self.n_checked = 0
        self.n = self.contract["action_space"]["n"]
        self.up_frontend = 2 + 2 * self.contract["scaled_services"].index("frontend")
        self.seen = []

    def act(self, obs, mask):
        assert obs.shape == (self.contract["observation_dim"],) and np.isfinite(obs).all()
        assert mask.shape == (self.n,) and mask.dtype == bool and mask[0]
        self.seen.append(obs)
        a = self.up_frontend if mask[self.up_frontend] else 0
        p = np.zeros(self.n)
        p[a] = 1.0
        return a, p


def test_package(tmp):
    print("4. Gói GAT-GRU triển khai: fine-tune (khởi tạo từ v05 seed 4)")
    d = Path(tmp) / "gatgru" / "d1ft-v05s4"
    info = pg.build_package(d)                       # kiểm nguồn gốc seed 4 và khác dự báo seed 4
    assert info["files"] == sorted([pg.CHECKPOINT.name, "reference_input.npz", "reference_output.npz",
                                    "graph_metadata.json", "SHA256SUMS"]), info["files"]
    ok(f"đóng gói 5 file; khởi tạo từ v05 seed 4 (sha256 khớp); khác seed 4 trên cửa sổ mẫu "
       f"(max_abs_diff={info['max_abs_diff_vs_parent']:.2e})")
    n = verify_checksums(d)
    fc = Forecaster(str(d), str(d / pg.CHECKPOINT.name))
    st = fc.self_test()
    assert fc.model_version == load_contract(CONTRACT, "e89-gatgru")["gatgru_model_version"] == pg.MODEL_VERSION
    ok(f"checksum {n} file, self-test max_abs_diff={st['max_abs_diff']:.2e}, "
       f"model_version '{fc.model_version}' khớp hợp đồng nhánh e89-gatgru")
    return fc


def test_frames():
    print("1. Định dạng CSV online == collect_metrics.write_csv")
    inbound = {(100, "frontend"): {"n": 7, "err": 1, "lat": [12.0, 30.5, 8.25, 100.0]},
               (100, "cartservice"): {"n": 2, "err": 0, "lat": [5.0, 6.0]}}
    edges = {(100, "frontend", "cartservice"): {"n": 2, "err": 0, "lat": [4.0, 9.0]}}
    rows = {(100, "frontend"): {"cpu_cores": 0.1234567891, "replicas": 2.0, "cpu_throttle_ratio": 0.0}}
    with tempfile.TemporaryDirectory() as t:
        p = Path(t)
        cm.write_csv(p / "s.csv", mon.SVC_COLS, [[ts, s, a["n"], a["err"], cm._r(cm._pct(a["lat"], .5), 3),
                                                  cm._r(cm._pct(a["lat"], .95), 3)] for (ts, s), a in sorted(inbound.items())])
        cm.write_csv(p / "e.csv", mon.EDGE_COLS, [[ts, s, d, a["n"], a["err"], cm._r(cm._pct(a["lat"], .5), 3),
                                                   cm._r(cm._pct(a["lat"], .95), 3)] for (ts, s, d), a in sorted(edges.items())])
        cm.write_csv(p / "n.csv", mon.NODE_COLS, [[ts, s] + [cm._r(f.get(k)) for k in cm.NODE_FIELDS]
                                                  for (ts, s), f in sorted(rows.items())])
        pd.testing.assert_frame_equal(mon.svc_frame(inbound), fd._read(p / "s.csv"))
        pd.testing.assert_frame_equal(mon.edge_frame(edges), fd._read(p / "e.csv"))
        pd.testing.assert_frame_equal(mon.node_frame(rows), fd._read(p / "n.csv"))
    ok("svc/edge/node frame giống hệt file CSV của dataset")


def test_feature_parity():
    print("2. Feature online == feature huấn luyện (runs_raw.npz)")
    runs, meta = fd.load_runs_npz(NPZ)
    edges = [tuple(e) for e in meta["edges"]]
    checked = 0
    for key in ["math-load-testing/mmpp/run_01", "math-load-testing/nhpp/run_03", "math-load-testing/onoff/run_05"]:
        r = next(x for x in runs if x["key"] == key)
        src = ReplaySource(RAW / key.split("/", 1)[1])
        n = len(r["X"])
        for L in sorted({17, 18, 40, n // 2, n - 1}):
            end = src.ts_of_index(L) + STEP
            arr = build_window(src.snapshot(end), edges, 18)
            np.testing.assert_allclose(arr.X, r["X"][L - 17:L + 1], rtol=1e-6, atol=1e-6)
            np.testing.assert_allclose(arr.E, r["E"][L - 17:L + 1], rtol=1e-6, atol=1e-6)
            checked += 1
    ok(f"X/E khớp tuyệt đối trên {checked} cửa sổ của 3 run (mọi feature ứng viên)")


def test_golden_forecast():
    print("3. Đầu-cuối: CSV -> feature online -> GAT-GRU (v05 seed 0) == dự báo test đã lưu")
    fc = Forecaster(str(ROOT / "configs/gatgru"), str(ART / "gatgru_selected_model_seed_0.pt"))
    gold = np.load(ART / "gatgru_selected_predictions_test.npz", allow_pickle=True)
    seed_idx = json.loads((ART / "gatgru_selected_training_meta.json").read_text())["seeds"].index(0) \
        if (ART / "gatgru_selected_training_meta.json").exists() else 0
    info = gold["info"]
    picks = []
    for key in sorted({k for k, _, _ in info}):
        idx = [i for i, (k, _, _) in enumerate(info) if k == key]
        picks += [idx[0], idx[len(idx) // 2], idx[-1]]
    worst = 0.0
    for i in picks:
        key, _, t0 = info[i]
        src = ReplaySource(RAW / key.split("/", 1)[1])
        L = int(t0) - 1
        arr = build_window(src.snapshot(src.ts_of_index(L) + STEP), fc.edges, fc.window)
        y = fc.forecast(arr)
        exp = gold["Y_pred"][seed_idx][i]
        np.testing.assert_allclose(y, exp, rtol=1e-4, atol=1e-4)
        worst = max(worst, float(np.max(np.abs(y - exp))))
    ok(f"{len(picks)} cửa sổ của {len(picks) // 3} run test khớp dự báo đã lưu (max_abs_diff={worst:.2e})")


def notebook_cell(name):
    """Mã nguồn của cell %%writefile <name> trong notebook E89 (bỏ dòng %%writefile)."""
    nb = json.loads(NOTEBOOK.read_text(encoding="utf-8"))
    srcs = ["".join(c["source"]) for c in nb["cells"] if c["cell_type"] == "code"]
    cell = next(s for s in srcs if s.startswith("%%writefile") and s.splitlines()[0].endswith(name))
    return cell.split("\n", 1)[1]


def notebook_reference(contract, fc):
    """Chạy nguyên văn các cell của notebook E89 trong một namespace có đúng các hằng số notebook dùng
    (environment.scope), với FROZEN_PREDICTOR = GAT-GRU fine-tune đang triển khai:
      reference_functions.py  (build_raw_observation, policy_observation, ..., build_action_mask)
      forecast_innovation.py  (reference, encode; bỏ phần sau `from matched_observation import`, cần simulator)
      matched_observation.py  (observation_226; bỏ dòng import environment, thay bằng hằng số tương ứng)."""
    S, C = list(contract["all_services"]), list(contract["scaled_services"])
    SI = {s: i for i, s in enumerate(S)}
    CI = np.array([SI[s] for s in C])
    scale = np.array(contract["obs_scale_105"])
    cpu_s, rps_s = np.ones(11), np.ones(11)
    for j, i in enumerate(CI):                               # đúng environment.scope của notebook
        cpu_s[i], rps_s[i] = scale[65 + 4 * j], scale[66 + 4 * j]
    ns = {"np": np, "S": S, "C": C, "SI": SI, "CI": CI, "NODE": list(fc.node_features),
          "EDGE": list(fc.edge_features), "DT": 10.0, "K": 12, "_OBS_SCALE_105": scale, "_OBS_SCALE_65": scale[:65],
          "_CPU_SCALE": cpu_s, "_RPS_SCALE": rps_s, "FROZEN_PREDICTOR": fc.predictor}
    exec(compile(notebook_cell("reference_functions.py"), "reference_functions.py", "exec"), ns)
    fi = notebook_cell("forecast_innovation.py").split("from matched_observation import")[0]
    exec(compile(fi, "forecast_innovation.py", "exec"), ns)
    mo_code = "\n".join(line for line in notebook_cell("matched_observation.py").splitlines()
                        if not line.startswith("from environment import"))
    mo = {"OriginalEngine": object, "CI": CI, "NODE": list(fc.node_features),
          "CAL": {"deadline_ms": contract["client_qos"]["scale_ms"]}}
    exec(compile(mo_code, "matched_observation.py", "exec"), mo)
    ns["observation_226"] = mo["observation_226"]
    return ns


class _NotebookEngine:
    """Đủ thuộc tính để gọi matched_observation.observation_226 của notebook (engine.core, engine.ns)."""

    def __init__(self, ns, x, e, desired, ready, physical, cooldown, req, p95):
        self.ns = ns
        self.core = type("Core", (), {})()
        self.core.observe = lambda predictive: ns["build_raw_observation"](
            x, e, desired, ready, physical, cooldown, req, predictive=predictive)
        self.core.history = x
        self.core.last_stats = {"p95_proxy_ms": p95}


def test_contract_parity(fc):
    print("5. Observation 226 chiều (hai nhánh E89) và mặt nạ action == hàm tham chiếu của notebook E89")
    # Notebook kiểm: meta.node_features == NODE, targets == ['rps_in', 'cpu_cores'], window 18, horizon 6
    assert fc.targets == ["rps_in", "cpu_cores"] and fc.window == 18 and fc.horizon == 6, (fc.targets, fc.window)
    contracts = {arm: load_contract(CONTRACT, arm) for arm in ARMS}
    contract = contracts["e89-gatgru"]
    ns = notebook_reference(contract, fc)
    builders = {arm: ObservationBuilder(c, fc.node_features, fc.targets) for arm, c in contracts.items()}
    req = np.array([contract["app_cpu_request_per_pod"][s] for s in contract["all_services"]])
    cpu_i, rps_i = fc.node_features.index("cpu_cores"), fc.node_features.index("rps_in")
    fs = slice(65, 105)
    rng = np.random.default_rng(7)
    n_obs = n_mask = 0
    worst = {arm: 0.0 for arm in ARMS}
    neg = 0
    for run in ["mmpp/run_01", "nhpp/run_03", "onoff/run_05"]:
        src = ReplaySource(RAW / run)
        for L in (20, 60, 100, 140):
            arr = build_window(src.snapshot(src.ts_of_index(L) + STEP), fc.edges, fc.window)
            x, e = select(arr, fc.node_features, fc.edge_features)
            for _ in range(3):
                ready = rng.integers(1, 8, 11).astype(float)
                physical = ready + rng.integers(0, 2, 11)
                desired = np.maximum(1, ready + rng.integers(-1, 2, 11))
                cooldown = np.where(rng.random(11) < 0.5, 0.0, rng.random(11))
                p95 = float(rng.uniform(0, 3000))
                # Nhánh GAT-GRU: OriginalEngine._observe (predictive=True) rồi forecast_innovation.encode
                ref_raw = ns["build_raw_observation"](x, e, desired, ready, physical, cooldown, req, predictive=True)
                ref = ns["encode"](ns["append_client_qos"](
                    np.r_[ns["policy_observation"](ref_raw, True),
                          ns["causal_telemetry_history"](x, ns["CI"], cpu_i, rps_i, ns["_CPU_SCALE"], ns["_RPS_SCALE"])],
                    p95, contract["client_qos"]["scale_ms"]), "predictive")
                obs, raw = builders["e89-gatgru"].build(x, fc.forecast(arr), desired, ready, physical, cooldown, p95)
                np.testing.assert_allclose(raw, ref_raw, rtol=1e-6, atol=1e-6)
                np.testing.assert_allclose(obs, ref, rtol=1e-6, atol=1e-6)
                worst["e89-gatgru"] = max(worst["e89-gatgru"], float(np.max(np.abs(obs - ref))))
                neg += int(np.any(obs[fs] < 0))
                # Nhánh reactive: matched_observation.observation_226(engine, 'reactive') rồi encode (giữ nguyên)
                eng = _NotebookEngine(ns, x, e, desired, ready, physical, cooldown, req, p95)
                ref = ns["encode"](ns["observation_226"](eng, "reactive"), "reactive")
                obs, raw = builders["e89-reactive"].build(x, None, desired, ready, physical, cooldown, p95)
                np.testing.assert_allclose(obs, ref, rtol=1e-6, atol=1e-6)
                assert not np.any(obs[fs]) and not np.any(raw[65:])
                worst["e89-reactive"] = max(worst["e89-reactive"], float(np.max(np.abs(obs - ref))))
                n_obs += 1
                # Mặt nạ: không trần (giống lúc huấn luyện) và trần mỗi service 15
                for cap in (None, 15):
                    m_ref = ns["build_action_mask"](desired, ready, physical, cooldown, None, cap)
                    m = action_mask(contract, desired, ready, physical, cooldown, 1, cap or 10 ** 9)
                    assert np.array_equal(m, m_ref), (m, m_ref)
                    n_mask += 1
                stable = desired.copy()                  # trạng thái ổn định, hết cooldown: mặt nạ mở nhiều action
                m_ref = ns["build_action_mask"](stable, stable, stable, np.zeros(11), None, None)
                assert np.array_equal(action_mask(contract, stable, stable, stable, np.zeros(11), 1, 10 ** 9),
                                      m_ref) and m_ref[2::2].all()
                n_mask += 1
    assert obs.shape == (226,) and neg > 0, "slot innovation phải có giá trị âm ở ít nhất một trường hợp"
    try:
        builders["e89-reactive"].build(x, fc.forecast(arr), desired, ready, physical, cooldown, p95)
        raise AssertionError("nhánh reactive phải từ chối dự báo")
    except ValueError:
        pass
    ok(f"observation: {n_obs} trường hợp x 2 nhánh (12 cửa sổ thật x trạng thái ngẫu nhiên) khớp notebook E89 "
       f"(max_abs_diff gatgru={worst['e89-gatgru']:.2e}, reactive={worst['e89-reactive']:.2e}; "
       f"slot innovation âm ở {neg} trường hợp); mặt nạ: {n_mask} trường hợp khớp build_action_mask")


def test_mask_and_bounds():
    print("6. Mặt nạ action, giải mã action, kiểm tra biên cuối")
    c = load_contract(CONTRACT, "e89-gatgru")
    S, C = c["all_services"], c["scaled_services"]
    one = np.ones(11)
    m = action_mask(c, one, one, one, np.zeros(11), 1, 15)
    assert m[0] and not m[1::2].any() and m[2::2].all(), "1 replica: chỉ được UP"
    i = S.index("cartservice")
    j = C.index("cartservice")
    d = one.copy(); d[i] = 2                                         # noqa: E702
    m = action_mask(c, d, one, one, np.zeros(11), 1, 15)             # đang scale (desired != ready)
    assert not m[1 + 2 * j] and not m[2 + 2 * j] and m[2 + 2 * C.index("frontend")]
    cd = np.zeros(11); cd[i] = 0.4                                   # noqa: E702
    m = action_mask(c, d, d, d, cd, 1, 15)                           # còn cooldown
    assert not m[1 + 2 * j] and not m[2 + 2 * j]
    m = action_mask(c, d, d, d, np.zeros(11), 1, 15)
    assert m[1 + 2 * j] and m[2 + 2 * j]
    big = one * 15
    m = action_mask(c, big, big, big, np.zeros(11), 1, 15)          # trần mỗi service
    assert not m[2::2].any() and m[1::2].all()
    p = one.copy(); p[[S.index(s) for s in C]] = [3, 3, 3, 3, 3, 3, 2, 2, 2, 2]  # noqa: E702  tổng 26
    m = action_mask(c, p, p, p, np.zeros(11), 1, 15)                 # không có trần tổng (như lúc huấn luyện)
    assert m[2::2].all() and m[1::2].all()
    ok("mặt nạ: chặn khi desired/ready/physical lệch, còn cooldown, chạm min/max; không có trần tổng; HOLD luôn mở")

    assert decode_action(c, 0) == (None, 0)
    assert decode_action(c, 1) == (C[0], -1) and decode_action(c, 2) == (C[0], 1)
    assert decode_action(c, 20) == (C[9], 1) and decode_action(c, 19) == (C[9], -1)
    try:
        decode_action(c, 21)
        raise AssertionError("action 21 phải bị từ chối")
    except ValueError:
        pass
    pol = Policy.from_dict({})
    cur = {s: 1 for s in C}
    cur["frontend"] = 3
    assert check_bounds(cur, "cartservice", 1, pol) is None          # không có trần tổng
    assert check_bounds(cur, "cartservice", -1, pol)                 # 0 < min
    assert check_bounds(cur, "frontend", -1, pol) is None and check_bounds(cur, None, 0, pol) is None
    assert check_bounds(dict(cur, frontend=15), "frontend", 1, pol)  # 16 > max
    ok("giải mã 0=HOLD, 1+2j=DOWN, 2+2j=UP theo thứ tự hợp đồng; check_bounds chặn ngoài 1..15")


def run_loop(fc, src, mode, ppo, extra=None, decisions=4, k8s=None, log_dir=None):
    pol = Policy.from_dict({"mode": mode, "ingest_lag_sec": "0", **(extra or {})})
    k8s = k8s or FakeK8s(ppo.contract)
    with tempfile.TemporaryDirectory() as t:
        d = log_dir or t
        ctrl = Controller(pol, ReplayMonitor(src), k8s, fc, ppo, DecisionLog(d))
        now0 = src.ts_of_index(60) + STEP
        recs = []
        for k in range(decisions * 3):
            r = ctrl.cycle(now0 + k * STEP)
            if r:
                recs.append(r)
        lines = sum(1 for f in Path(d).iterdir() for _ in open(f, encoding="utf-8"))
    return ctrl, k8s, recs, lines


def test_loop(fc):
    print("7. Vòng lặp đầy đủ (GAT-GRU fine-tune) với Kubernetes giả và PPO giả đúng hợp đồng")
    src = ReplaySource(RAW / "mmpp/run_01")
    ppo = StubPPO()
    up = ppo.up_frontend
    ctrl, k8s, recs, lines = run_loop(fc, src, "gatgru-ppo", ppo)
    assert len(recs) == 4 and lines == 4 and all(r["policy_used"] == "gatgru-ppo" for r in recs)
    assert k8s.calls == [("frontend", 2), ("frontend", 3)], k8s.calls
    assert [r["action_label"] for r in recs] == ["UP frontend", "HOLD", "HOLD", "UP frontend"]
    assert recs[1]["action_mask"][up] == "0" and recs[3]["action_mask"][up] == "1"
    assert recs[1]["cooldown"]["frontend"] > 0 and recs[3]["cooldown"]["frontend"] == 0
    assert len(recs[0]["observation"]) == 226 and len(recs[0]["action_probs"]) == 21
    assert recs[0]["client_p95_ms"] == CLIENT_P95_MS and set(recs[0]["forecast"]["frontend"]) == \
        {"rps_in_t30s", "cpu_cores_t30s", "rps_in_t60s", "cpu_cores_t60s"}
    ok("gatgru-ppo: observation 226, mặt nạ 21; mỗi quyết định tối đa một PATCH ±1; frontend bị cooldown "
       "chặn ở t+30/t+60 s, mở lại ở t+90 s; decision log 4 dòng")

    _, k8s, recs, _ = run_loop(fc, src, "shadow", StubPPO())
    assert recs and not k8s.calls and all(not r["executed"] and r["policy_used"] == "gatgru-ppo" for r in recs)
    assert all(r["action_label"] == "UP frontend" for r in recs), "shadow không PATCH nên không có cooldown"
    ok("shadow: PPO chọn action nhưng không PATCH")

    cases = [("drop_jaeger", {"jaeger_fail_cycles_before_hold": "1"}, "mất Jaeger"),
             ("drop_prom", {}, "mất dữ liệu Prometheus"),
             ("drop_istio", {}, "không có p95 Istio")]
    for flag, extra, why in cases:
        setattr(src, flag, True)
        try:
            ppo = StubPPO()
            _, k8s, recs, _ = run_loop(fc, src, "gatgru-ppo", ppo, extra=extra)
        finally:
            setattr(src, flag, False)
        assert recs and all(r["policy_used"] == "hold" and r["action"] == 0 for r in recs), [r["hold_reason"] for r in recs]
        # Mất Prometheus/Jaeger có thể làm chính bước dựng cửa sổ lỗi; khi đó lý do là lỗi Monitor/Analyze.
        allowed = (why,) if flag == "drop_istio" else (why, "lỗi Monitor/Analyze")
        assert all(any(a in r["hold_reason"] for a in allowed) for r in recs), [r["hold_reason"] for r in recs]
        assert not k8s.calls and not ppo.seen
        ok(f"{why} -> hold (PPO không được gọi, không đổi replica)")

    ppo = StubPPO()
    k8s = FakeK8s(ppo.contract, req_override={"frontend": 0.1})
    _, k8s, recs, _ = run_loop(fc, src, "gatgru-ppo", ppo, k8s=k8s)
    assert all(r["policy_used"] == "hold" and "CPU request" in r["hold_reason"] for r in recs) and not k8s.calls
    ok("CPU request của container ứng dụng khác hợp đồng E89 -> hold")

    # Nhánh reactive: không gọi GAT-GRU; slot dự báo = 0; Decision Log không có dự báo
    class NoForecast:
        """Bọc Forecaster: giữ lược đồ feature/cạnh/cửa sổ, cấm gọi predictor."""

        def __init__(self, inner):
            self.inner = inner

        def __getattr__(self, name):
            return getattr(self.inner, name)

        def forecast(self, arrays):
            raise AssertionError("nhánh reactive không được gọi GAT-GRU")

    ppo = StubPPO("e89-reactive")
    ctrl, k8s, recs, lines = run_loop(NoForecast(fc), src, "reactive-ppo", ppo)
    assert len(recs) == 4 and lines == 4 and all(r["policy_used"] == "reactive-ppo" for r in recs)
    assert all(r["arm"] == "e89-reactive" and "forecast" not in r and r["forecast_mae"] is None for r in recs)
    assert k8s.calls == [("frontend", 2), ("frontend", 3)], k8s.calls
    assert all(not np.any(np.asarray(r["observation"][65:105])) for r in recs)
    assert all(not np.any(o[65:105]) for o in ppo.seen)
    ok("reactive-ppo: không gọi GAT-GRU, 40 slot dự báo = 0, Decision Log không có dự báo; "
       "cùng nhịp ±1 và cooldown như gatgru-ppo")

    for mode, arm in (("reactive-ppo", "e89-gatgru"), ("gatgru-ppo", "e89-reactive")):
        try:
            check_mode(mode, load_contract(CONTRACT, arm))
            raise AssertionError(f"mode {mode} với gói {arm} phải bị từ chối")
        except ValueError:
            pass
        try:
            Controller(Policy.from_dict({"mode": mode}), ReplayMonitor(src), FakeK8s(ppo.contract), fc,
                       StubPPO(arm), None)
            raise AssertionError(f"Controller mode {mode} với gói {arm} phải bị từ chối")
        except ValueError:
            pass
    ok("mode không khớp nhánh của gói PPO (gatgru-ppo + reactive, reactive-ppo + gatgru) -> từ chối khởi động")

    with tempfile.TemporaryDirectory() as t:
        now = time.time()
        DecisionLog(t).write({"ts": now - 30, "scaled": {"cartservice": 2}})
        DecisionLog(t).write({"ts": now - 500, "scaled": {"frontend": 2}})
        ctrl = Controller(Policy.from_dict({}), ReplayMonitor(src), FakeK8s(ppo.contract), fc, StubPPO(),
                          DecisionLog(t))
        assert set(ctrl.last_scale) == {"cartservice"} and abs(ctrl.last_scale["cartservice"] - (now - 30)) < 1
    ok("khởi động lại: cooldown 90 s khôi phục từ Decision Log (bỏ lần scale quá 90 s)")


def test_real_ppo(fc, tmp):
    print("8. PPO E89 thật (hai nhánh): đóng gói, nhận dạng nhánh, self-test, vòng lặp")
    try:
        import sb3_contrib  # noqa: F401
        import stable_baselines3  # noqa: F401
    except ImportError:
        skip("chưa cài sb3-contrib/stable-baselines3: bỏ qua (máy build PHẢI chạy được phần này)")
        return
    import package_ppo as pp
    from controller.env import arm_contract
    from controller.plan import PPOPolicy
    base = json.loads(CONTRACT.read_text(encoding="utf-8"))
    zips = {arm: ROOT / base["arms"][arm]["source_checkpoint"] for arm in ARMS}
    missing = [str(z.relative_to(ROOT)) for z in zips.values() if not z.exists()]
    if missing:
        skip(f"thiếu {', '.join(missing)}: bỏ qua")
        return

    # Chép nhầm checkpoint giữa hai nhánh phải bị phát hiện trước khi đóng gói
    for arm, other in (("e89-gatgru", "e89-reactive"), ("e89-reactive", "e89-gatgru")):
        try:
            pp.check_arm_identity(zips[other], pp.zip_data(zips[other]), arm_contract(base, arm))
            raise AssertionError(f"checkpoint {other} không được nhận là nhánh {arm}")
        except ValueError:
            pass
    ok("nhận dạng nhánh: checkpoint của nhánh này bị từ chối khi đóng gói cho nhánh kia")

    src = ReplaySource(RAW / "mmpp/run_01")
    for arm in ARMS:
        d = Path(tmp) / "ppo" / arm
        info = pp.build_package(arm, d)
        assert info["files"] == sorted(["policy.zip", "observation_contract.json", "training_meta.json",
                                        "reference_policy.npz", "SHA256SUMS"]), info["files"]
        ppo = PPOPolicy(str(d), str(d / "policy.zip"), fc.model_version)
        st = ppo.self_test()
        assert ppo.contract["arm"] == arm and info["meta"]["arm"] == arm
        ok(f"{arm}: gói 5 file, checksum {ppo.n_checked} file, self-test {st['n']} mẫu "
           f"(max_abs_diff={st['max_abs_diff']:.2e}), kiểm nhánh {info['meta']['arm_identity_check']}")

        rng = np.random.default_rng(3)
        for _ in range(32):
            obs = rng.uniform(0, 3, 226).astype(np.float32)
            if arm == "e89-reactive":
                obs[65:105] = 0
            mask = rng.random(21) < 0.3
            mask[0] = True
            a, prob = ppo.act(obs, mask)
            assert mask[a] and np.all(prob[~mask] < 1e-8) and abs(prob.sum() - 1) < 1e-5
        ok(f"{arm}: 32 mặt nạ ngẫu nhiên: action luôn được phép, xác suất action bị chặn = 0")

        mode = MODE_OF[arm]
        _, k8s, recs, _ = run_loop(fc, src, mode, ppo, decisions=6)
        assert recs and all(r["policy_used"] == mode and r["arm"] == arm for r in recs)
        for r in recs:
            assert r["action_mask"][r["action"]] == "1" and len(r["scaled"]) <= 1
            for s, n in r["scaled"].items():
                assert abs(n - r["desired"][s]) == 1 and 1 <= n <= 15
            assert ("forecast" in r) == (arm == "e89-gatgru")
        assert len(k8s.calls) == sum(len(r["scaled"]) for r in recs)
        ok(f"{mode}: {len(recs)} quyết định trên run mmpp/run_01: {[r['action_label'] for r in recs]}, PATCH {k8s.calls}")


def test_monitor_cache():
    print("0. Monitor: đệm Jaeger, cửa sổ, chất lượng dữ liệu, p95 Istio (giả lập Prometheus/Jaeger)")
    calls = {"jaeger": [], "prom": [], "istio": []}
    services = Policy.from_dict({}).scaled_services + ["redis-cart"]

    def fake_prom(base, ns, start, end, step, window, report):
        calls["prom"].append((start, end))
        report["prometheus_series"] = {"cpu_cores": 11}
        return {(ts, s): {"cpu_cores": 0.1, "replicas": 1.0, "cpu_throttle_ratio": 0.0}
                for ts in range(start, end + 1, step) for s in services}

    def fake_jaeger(base, ns, start, end, step, limit, report):
        calls["jaeger"].append(start)
        report["jaeger_services"] = {"frontend": "frontend.online-boutique"}
        return ({(start, "frontend", "cartservice"): {"n": 3, "err": 0, "lat": [5.0, 7.0, 9.0]}},
                {(start, "frontend"): {"n": 10, "err": 0, "lat": [10.0] * 10}})

    def fake_istio(base, ns, at, window):
        calls["istio"].append((ns, at, window))
        return {"istio_ok": True, "client_p95_ms": 210.0, "frontend_istio_rps": 4.0, "note": ""}

    orig = cm.collect_prometheus, cm.collect_jaeger
    cm.collect_prometheus, cm.collect_jaeger = fake_prom, fake_jaeger
    try:
        p = Policy.from_dict({"ingest_lag_sec": "20"})
        m = mon.Monitor(p)
        m.client_p95_fn = fake_istio
        now = 1_000_000.0
        s1 = m.fetch(now)
        assert s1.n_steps == N_WIN and s1.end == int((now - 20) // STEP) * STEP
        assert len(calls["jaeger"]) == N_WIN and s1.quality["jaeger_ok"] and s1.quality["prometheus_ok"]
        assert calls["prom"][-1] == (s1.start, s1.end - STEP)
        assert s1.quality["istio_ok"] and s1.quality["client_p95_ms"] == 210.0
        assert calls["istio"][-1] == (p.namespace, s1.end, p.client_p95_window)
        s2 = m.fetch(now + STEP)
        assert len(calls["jaeger"]) == N_WIN + 1, "chỉ được truy vấn thêm đúng 1 bước mới"
        assert min(m._jaeger) == s2.start, "bước ra khỏi cửa sổ phải bị xóa khỏi đệm"
        arr = build_window(s2, [tuple(e) for e in json.loads((ROOT / "configs/gatgru/graph_metadata.json").read_text())["edges"]], 18)
        assert arr.X.shape == (18, 11, len(fd.NF)) and float(arr.X[-1, 0, fd.NF.index("rps_in")]) == 1.0
        m2 = mon.Monitor(p)
        m2.client_p95_fn = fake_istio
        m2.min_bucket = s1.end - 2 * STEP                     # restore_history_on_start=false
        s3 = m2.fetch(now)
        assert not s3.quality["jaeger_ok"] and s3.quality["jaeger_buckets_cached"] == 2
    finally:
        cm.collect_prometheus, cm.collect_jaeger = orig
    ok("24 bước lúc khởi động, sau đó 1 bước/chu kỳ; xóa bước cũ; rps_in = request_count/10; "
       "chờ đủ cửa sổ khi không nạp lịch sử; p95 Istio lấy tại mốc cuối cửa sổ")

    q = mon.istio_queries("online-boutique", "30s")
    sel = 'reporter="destination",destination_workload_namespace="online-boutique",destination_workload="frontend"'
    assert sel in q["rps"] and sel in q["p95"] and "histogram_quantile(0.95" in q["p95"] and "[30s]" in q["p95"]
    orig_instant = mon._instant
    try:
        def answer(rps, p95):
            def f(base, query, at):
                if isinstance(rps, Exception):
                    raise rps
                return p95 if "histogram_quantile" in query else rps
            return f
        expect = [((None, None), (False, None)), ((0.0, None), (True, 0.0)), ((5.0, 321.5), (True, 321.5)),
                  ((5.0, None), (False, None)), ((RuntimeError("timeout"), None), (False, None))]
        for (rps, p95), (good, val) in expect:
            mon._instant = answer(rps, p95)
            r = mon.istio_client_p95("http://prom:9090", "online-boutique", 1000, "30s")
            assert (r["istio_ok"], r["client_p95_ms"]) == (good, val), (rps, p95, r)
    finally:
        mon._instant = orig_instant
    ok("istio_client_p95: không có series -> thiếu; 0 request -> p95 0; có request nhưng thiếu histogram "
       "hoặc lỗi truy vấn -> thiếu")


def main():
    test_monitor_cache()
    with tempfile.TemporaryDirectory() as tmp:
        test_frames()
        test_feature_parity()
        test_golden_forecast()
        fc = test_package(tmp)
        test_contract_parity(fc)
        test_mask_and_bounds()
        test_loop(fc)
        test_real_ppo(fc, tmp)
    print(f"\nĐẠT {len(PASS)} kiểm tra" + (f", BỎ QUA {len(SKIP)}." if SKIP else "."))


if __name__ == "__main__":
    main()
