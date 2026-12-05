"""
session_trace.py - dựng TRACE của một phiên đối chứng từ file cấu hình (session-v1.json).

Phiên gồm các pha nối tiếp nhau (cách A: nối liền):
    P0 (tải nền, không đo) -> NHPP -> MMPP -> P4 (đuôi tải thấp)
- Pha "constant": session đến theo Poisson đồng nhất với lambda_sessions (session/s).
- Pha "scenario": mô hình nhpp/mmpp chép từ bộ sinh tải dataset (arrival_models.build_trace),
  dựng với seed riêng của pha rồi dời thời gian về đầu pha.
Mỗi session: trang chủ + K ~ Geometric(mean_actions) hành động, think time ~ Exp(think_mean_sec),
giống dataset. Trace chỉ phụ thuộc file cấu hình, nên phiên HPA và phiên MAPE-K nhận CÙNG một trace.

Python >= 3.8, không cần thư viện ngoài (chạy trong venv Locust trên node-loadgen).
    python session_trace.py session-v1.json [OUT_DIR]   # in tóm tắt, ghi trace nếu có OUT_DIR
"""
import csv
import hashlib
import importlib
import json
import os
import random
import sys

import arrival_models as am


def load_spec(path):
    with open(path, encoding='utf-8') as f:
        spec = json.load(f)
    phases = spec['phases']
    if not phases:
        raise ValueError('phiên không có pha nào')
    measured = [bool(p.get('measured', True)) for p in phases]
    # Cửa sổ đánh giá là MỘT khoảng liền: các pha không đo chỉ được nằm ở đầu phiên.
    first = measured.index(True) if True in measured else None
    if first is None or not all(measured[first:]):
        raise ValueError('các pha measured=true phải liền nhau và kéo tới hết phiên')
    for p in phases:
        if int(p['duration_sec']) <= 0:
            raise ValueError(f"pha {p['name']}: duration_sec phải > 0")
        if p['kind'] == 'scenario':
            cfg = importlib.import_module(f"scenarios.{p['scenario']}").CONFIG
            for key in ('mean_actions', 'think_mean_sec'):
                if cfg[key] != spec['session'][key]:
                    raise ValueError(f"pha {p['name']}: {key}={cfg[key]} khác session.{key}")
        elif p['kind'] != 'constant':
            raise ValueError(f"pha {p['name']}: kind phải là constant hoặc scenario")
    return spec


def phase_bounds(spec):
    """[(name, start_sec, end_sec, measured)] theo thời gian tương đối từ đầu phiên."""
    out, t = [], 0
    for p in spec['phases']:
        d = int(p['duration_sec'])
        out.append((p['name'], t, t + d, bool(p.get('measured', True))))
        t += d
    return out


def evaluation_window(spec):
    """(start, end) giây tương đối: từ đầu pha đo đầu tiên (cuối P0) tới hết phiên."""
    bounds = phase_bounds(spec)
    start = next(a for _, a, _, m in bounds if m)
    return start, bounds[-1][2]


def build_session_trace(spec):
    """events: dict(t, source, size, phase, state) sắp theo t; rate: dict(t, phase, state,
    lambda_sessions, expected_rps) mỗi giây."""
    rps_per_session = 1.0 + spec['session']['mean_actions']
    events, rate = [], []
    for idx, ((name, start, end, _), p) in enumerate(zip(phase_bounds(spec), spec['phases'])):
        duration = end - start
        if p['kind'] == 'constant':
            rng = random.Random(int(spec['seed']) * 1000 + idx)
            lam = float(p['lambda_sessions'])
            for t in am.poisson_times(rng, lam, 0.0, float(duration)):
                events.append({'t': start + t, 'size': am.geometric(rng, spec['session']['mean_actions']),
                               'phase': name, 'state': 'constant'})
            rate += [{'t': start + s, 'phase': name, 'state': 'constant', 'lambda_sessions': lam}
                     for s in range(duration)]
        else:
            cfg = importlib.import_module(f"scenarios.{p['scenario']}").CONFIG
            tr = am.build_trace(cfg, duration, int(p['seed']))
            events += [{'t': start + e['t'], 'size': e['size'], 'phase': name, 'state': e['state']}
                       for e in tr['events']]
            rate += [{'t': start + r['t'], 'phase': name, 'state': r['state'],
                      'lambda_sessions': r['lambda_sessions']} for r in tr['rate']]
    events.sort(key=lambda e: e['t'])
    for i, e in enumerate(events):          # source: định danh toàn phiên, seed RNG của từng client
        e['source'] = i
    for r in rate:
        r['expected_rps'] = r['lambda_sessions'] * rps_per_session
    duration = phase_bounds(spec)[-1][2]
    return {'session_id': spec['session_id'], 'seed': int(spec['seed']), 'duration': duration,
            'phases': phase_bounds(spec), 'evaluation_window': evaluation_window(spec),
            'events': events, 'rate': rate}


def trace_sha256(trace):
    payload = {k: trace[k] for k in ('session_id', 'seed', 'duration', 'phases', 'events', 'rate')}
    return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def write_trace(trace, out_dir):
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, 'arrival_trace.csv'), 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(['t', 'source', 'size', 'phase', 'state'])
        for e in trace['events']:
            w.writerow([round(e['t'], 4), e['source'], e['size'], e['phase'], e['state']])
    with open(os.path.join(out_dir, 'designed_rate.csv'), 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(['t', 'phase', 'state', 'lambda_sessions', 'expected_rps'])
        for r in trace['rate']:
            w.writerow([r['t'], r['phase'], r['state'], round(r['lambda_sessions'], 5), round(r['expected_rps'], 5)])
    meta = {k: trace[k] for k in ('session_id', 'seed', 'duration', 'phases', 'evaluation_window')}
    meta.update(n_events=len(trace['events']), trace_sha256=trace_sha256(trace),
                designed_mean_rps=sum(r['expected_rps'] for r in trace['rate']) / len(trace['rate']))
    with open(os.path.join(out_dir, 'trace_meta.json'), 'w') as f:
        json.dump(meta, f, indent=1)
    return meta


if __name__ == '__main__':
    if len(sys.argv) not in (2, 3):
        sys.exit('Usage: python session_trace.py <session.json> [OUT_DIR]')
    tr = build_session_trace(load_spec(sys.argv[1]))
    for name, a, b, m in tr['phases']:
        r = [x['expected_rps'] for x in tr['rate'] if a <= x['t'] < b]
        n = sum(1 for e in tr['events'] if a <= e['t'] < b)
        print(f"{name:5s} {a:5d}-{b:5d}s {'đo' if m else 'không đo':8s} {n:6d} session, "
              f"tải thiết kế {min(r):5.1f}..{max(r):5.1f} rps (TB {sum(r) / len(r):5.1f})")
    print(f"tổng {tr['duration']}s, {len(tr['events'])} session, cửa sổ đánh giá {tr['evaluation_window']}, "
          f"sha256 {trace_sha256(tr)[:16]}")
    if len(sys.argv) == 3:
        write_trace(tr, sys.argv[2])
