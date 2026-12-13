"""
Test offline của evaluation/ (không cần cụm, không cần Locust, không cần Jupyter):
  1. trace gộp: đúng pha, cửa sổ đánh giá, tất định (cùng cấu hình -> cùng sha256), pha nối liền;
  2. evaluate.ipynb (chạy các cell code bằng python) trên ba phiên giả hpa/gatgru/reactive có đáp án biết
     trước: instance trung bình, chênh lệch % của hai cặp (gatgru so với hpa, reactive so với gatgru), p95,
     số giây vi phạm SLO, tỉ lệ thành công, thời gian phản hồi; P0 và request censored bị loại;
     evidence có mode sai nhánh thì notebook dừng.

    python evaluation/test_evaluation.py
"""
import csv
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import session_trace as st   # noqa: E402

SERVICES = json.loads((HERE.parent / 'autoscaler/rl/observation_contract.json').read_text(encoding='utf-8'))['scaled_services']


def check(cond, msg):
    if not cond:
        raise AssertionError(msg)
    print('[OK]', msg)


def test_trace():
    spec = st.load_spec(HERE / 'session-v1.json')
    a, b = st.build_session_trace(spec), st.build_session_trace(spec)
    check(st.trace_sha256(a) == st.trace_sha256(b), 'trace tất định: hai lần dựng cùng sha256')
    check([p[0] for p in a['phases']] == ['P0', 'NHPP', 'MMPP', 'P4'], 'thứ tự pha P0 -> NHPP -> MMPP -> P4')
    check(a['evaluation_window'] == (600, 3000), 'cửa sổ đánh giá từ cuối P0 (600 s) tới hết phiên (3000 s)')
    check(len(a['rate']) == a['duration'] and [r['t'] for r in a['rate']] == list(range(a['duration'])),
          'tải thiết kế có đủ mỗi giây, không hở giữa các pha')
    check(all(x['t'] <= y['t'] for x, y in zip(a['events'], a['events'][1:])), 'arrival sắp theo thời gian')
    check([e['source'] for e in a['events']] == list(range(len(a['events']))), 'source duy nhất trong cả phiên')
    for name, s, e, _ in a['phases']:
        check(all(s <= ev['t'] < e for ev in a['events'] if ev['phase'] == name), f'arrival của {name} nằm trong pha')


def write_mode(root: Path, ctrl: str, mode: str):
    """evidence/<ctrl>/policy-configmap.yaml giả như collect-evidence.sh ghi."""
    d = root / 'evidence' / ctrl
    d.mkdir(parents=True, exist_ok=True)
    (d / 'policy-configmap.yaml').write_text(f'apiVersion: v1\ndata:\n  mode: "{mode}"\n  namespace: x\n',
                                             encoding='utf-8')


def run_notebook(tmp: Path):
    nb = json.loads((HERE / 'evaluate.ipynb').read_text(encoding='utf-8'))
    script = tmp / 'notebook_code.py'
    script.write_text('\n\n'.join(''.join(c['source']) for c in nb['cells'] if c['cell_type'] == 'code'),
                      encoding='utf-8')
    env = dict(os.environ, EVAL_RESULTS=str(tmp), MPLBACKEND='Agg', PYTHONIOENCODING='utf-8')
    return subprocess.run([sys.executable, str(script)], cwd=HERE, env=env, capture_output=True, text=True,
                          encoding='utf-8')


def write_fake(d: Path, spec_path: Path, ready_measured: int, slow_seconds: int):
    """Phiên giả: t0 = 1000. Mỗi giây 10 request 100 ms; trong `slow_seconds` giây đầu cửa sổ,
    request chậm 900 ms. Mỗi cửa sổ 30 s có đúng 1 request lỗi. P0 có request rất chậm và
    instance 99 (phải bị loại). Một request censored (phải bị loại)."""
    d.mkdir(parents=True)
    shutil.copy(spec_path, d / 'session.json')
    t0 = 1000.0
    st.write_trace(st.build_session_trace(st.load_spec(spec_path)), d)
    (d / 'driver_report.json').write_text(json.dumps({'trace_start_epoch': t0, 'trace_sha256': 'x',
                                                      'dropped': 0, 'requests_censored': 1}))
    rid = 0
    with open(d / 'requests.csv', 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(['request_id', 'session_source', 'phase', 'endpoint', 't_start', 't_end',
                    'latency_ms', 'status', 'ok', 'error'])
        for sec in range(0, 3000):
            for k in range(10):
                rid += 1
                lat = 5000.0 if sec < 600 else (900.0 if sec < 600 + slow_seconds else 100.0)
                fail = sec >= 600 and (sec - 600) % 30 == 0 and k == 0
                w.writerow([rid, 0, 'x', 'GET /', t0 + sec + k / 10, '', lat,
                            500 if fail else 200, 0 if fail else 1, 'HTTP_500' if fail else ''])
        w.writerow([rid + 1, 0, 'x', 'GET /', t0 + 700, '', '', '', '', 'censored'])
    with open(d / 'instances.csv', 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(['timestamp', 'deployment', 'ready', 'desired'])
        for ts in range(int(t0), int(t0) + 3000, 10):
            per = 99 if ts - t0 < 600 else ready_measured
            for svc in SERVICES:
                w.writerow([ts, svc, per / len(SERVICES), per / len(SERVICES)])
            w.writerow([ts, 'redis-cart', 1, 1])          # không được tính


def test_evaluate():
    tmp = Path(tempfile.mkdtemp())
    try:
        spec = HERE / 'session-v1.json'
        write_fake(tmp / 'hpa', spec, ready_measured=20, slow_seconds=40)
        write_fake(tmp / 'gatgru', spec, ready_measured=15, slow_seconds=10)
        write_fake(tmp / 'reactive', spec, ready_measured=18, slow_seconds=25)
        write_mode(tmp, 'gatgru', 'gatgru-ppo')
        write_mode(tmp, 'reactive', 'reactive-ppo')
        r = run_notebook(tmp)
        if r.returncode:
            print(r.stdout, r.stderr)
        check(r.returncode == 0, 'các cell code của evaluate.ipynb chạy được trên dữ liệu giả (3 phiên)')
        s = json.loads((tmp / 'report/summary.json').read_text(encoding='utf-8'))
        m = s['metrics']
        check(abs(m['hpa']['instances_mean'] - 20) < 1e-9 and abs(m['gatgru']['instances_mean'] - 15) < 1e-9
              and abs(m['reactive']['instances_mean'] - 18) < 1e-9,
              'instance trung bình chỉ tính 10 service, chỉ trong cửa sổ (bỏ P0, bỏ redis-cart)')
        d = s['instances_diff_pct']
        check(abs(d['gatgru_vs_hpa'] - (-25.0)) < 1e-9 and abs(d['reactive_vs_gatgru'] - 20.0) < 1e-9,
              'chênh lệch instance: gatgru so với hpa (15 - 20) / 20 = -25 %, reactive so với gatgru (18 - 15) / 15 = +20 %')
        check(m['hpa']['slo_violation_sec'] == 40 and m['gatgru']['slo_violation_sec'] == 10
              and m['reactive']['slo_violation_sec'] == 25,
              'số giây p95 > 500 ms đếm theo bin 1 s, không tính P0')
        check(s['sessions']['gatgru']['mode'] == 'gatgru-ppo' and s['sessions']['reactive']['mode'] == 'reactive-ppo',
              'summary.json ghi mode của controller lấy từ evidence/')
        check(abs(m['hpa']['success_ratio_mean'] - 299 / 300) < 1e-9,
              'tỉ lệ thành công trung bình mỗi cửa sổ 30 s = 299/300 (request censored bị loại)')
        n_fail = 2400 // 30
        # request lỗi là request k=0 của giây đầu mỗi cửa sổ; giây đó chậm nếu < 40 s đầu
        slow_fail = sum(1 for i in range(n_fail) if i * 30 < 40)
        ok_lat = [900.0] * (400 - slow_fail) + [100.0] * (23600 - (n_fail - slow_fail))
        mean = sum(ok_lat) / len(ok_lat)
        check(abs(m['hpa']['response_time_mean_ms'] - mean) < 1e-6, 'thời gian phản hồi TB chỉ tính request thành công')
        check(abs(m['hpa']['p95_ms'] - 100.0) < 1e-9, 'p95 cả cửa sổ của request thành công')
        check((tmp / 'report/timeline.png').stat().st_size > 10_000, 'đã vẽ timeline.png')
        check(len(list(csv.reader(open(tmp / 'report/windows.csv')))) == 1 + 3 * 80, 'windows.csv: 80 cửa sổ 30 s mỗi phiên')
        write_mode(tmp, 'reactive', 'gatgru-ppo')                    # phiên reactive chạy nhầm nhánh
        r = run_notebook(tmp)
        check(r.returncode != 0 and 'sai nhánh controller' in r.stderr,
              'evidence ghi mode sai nhánh (reactive chạy gatgru-ppo) -> notebook dừng')
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == '__main__':
    test_trace()
    test_evaluate()
    print('ĐẠT')
