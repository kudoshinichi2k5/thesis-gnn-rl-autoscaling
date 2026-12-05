"""
evaluate.py - tính chỉ số đối chứng HPA và autoscaler MAPE-K trên một phiên, vẽ hình chuỗi thời gian.
Chạy trên máy build (venv có numpy, pandas, matplotlib), sau khi đã chuyển kết quả về repo:

    python evaluation/evaluate.py evaluation/results/<tag> [--out <dir>]   # mặc định <tag>/report

Đầu vào: <tag>/hpa/ và <tag>/autoscaler/ (run-session.sh): session.json, driver_report.json,
requests.csv, instances.csv, designed_rate.csv.

Cửa sổ đánh giá: từ cuối P0 tới hết phiên (session.json), tính từ trace_start_epoch của mỗi phiên.
Chỉ số (chỉ các chỉ số có trong GRAF, ToN 2024 và Agarwal et al., TSC 2024):
  instance        Instance(t) = tổng pod Ready của 10 service được scale (không gồm redis-cart);
                  instances_mean = trung bình trong cửa sổ; instances_diff_pct = (autoscaler - hpa) / hpa x 100
  p95_ms          p95 độ trễ phía client của request thành công trong cửa sổ
  slo_violation_sec  số giây (bin 1 s theo thời điểm gửi) có p95 > SLO (session.json: slo_p95_ms)
  success_ratio_mean  trung bình qua các cửa sổ 30 s của (request thành công / request đã kết thúc)
  response_time_mean_ms  thời gian phản hồi trung bình của request thành công
Request thành công: không lỗi kết nối và mã HTTP 1..399 sau redirect. Request còn dang dở khi phiên
dừng (censored) không tính.

Kết quả: summary.csv, summary.json, windows.csv (từng cửa sổ 30 s), timeline.png.
"""
import argparse
import json
import os
from pathlib import Path

import numpy as np
import pandas as pd

REPO = Path(__file__).resolve().parents[1]
CONTROLLERS = ('hpa', 'autoscaler')
LABELS = {'hpa': 'HPA (CPU 70%)', 'autoscaler': 'MAPE-K (GAT-GRU + PPO E80)'}
COLORS = {'hpa': '#257de0', 'autoscaler': '#f47230'}     # categorical slot 1, 2 (dataviz palette)
TEXT, TEXT2, GRID = '#191919', '#666666', '#e6e6e6'


def scaled_services():
    contract = json.loads((REPO / 'autoscaler/rl/observation_contract.json').read_text(encoding='utf-8'))
    return list(contract['scaled_services'])


def load_session(d: Path, services):
    spec = json.loads((d / 'session.json').read_text(encoding='utf-8'))
    report = json.loads((d / 'driver_report.json').read_text(encoding='utf-8'))
    t0 = float(report['trace_start_epoch'])
    bounds, t = [], 0
    for p in spec['phases']:
        bounds.append((p['name'], t, t + int(p['duration_sec']), bool(p.get('measured', True))))
        t += int(p['duration_sec'])
    ws = next(a for _, a, _, m in bounds if m)
    we = bounds[-1][2]

    req = pd.read_csv(d / 'requests.csv')
    req = req[req['error'].fillna('') != 'censored'].copy()
    req['t'] = req['t_start'] - t0
    req['ok'] = req['ok'].astype(int)

    inst = pd.read_csv(d / 'instances.csv')
    inst = inst[inst['deployment'].isin(services)]
    inst = inst.groupby('timestamp')[['ready', 'desired']].sum().reset_index()
    inst['t'] = inst['timestamp'] - t0

    rate = pd.read_csv(d / 'designed_rate.csv')
    return dict(spec=spec, report=report, bounds=bounds, window=(ws, we), req=req, inst=inst, rate=rate)


def metrics(s):
    ws, we = s['window']
    slo = float(s['spec']['slo_p95_ms'])
    step = int(s['spec'].get('window_sec', 30))
    req = s['req'][(s['req']['t'] >= ws) & (s['req']['t'] < we)]
    ok = req[req['ok'] == 1]
    inst = s['inst'][(s['inst']['t'] >= ws) & (s['inst']['t'] < we)]

    per_sec = ok.assign(sec=np.floor(ok['t']).astype(int)).groupby('sec')['latency_ms'].quantile(.95)

    rows = []
    for a in range(ws, we, step):
        r = req[(req['t'] >= a) & (req['t'] < a + step)]
        o = r[r['ok'] == 1]
        i = inst[(inst['t'] >= a) & (inst['t'] < a + step)]
        rows.append(dict(window_start_sec=a, requests=len(r), ok=len(o),
                         success_ratio=len(o) / len(r) if len(r) else np.nan,
                         p95_ms=o['latency_ms'].quantile(.95) if len(o) else np.nan,
                         response_time_mean_ms=o['latency_ms'].mean() if len(o) else np.nan,
                         instances_mean=i['ready'].mean() if len(i) else np.nan))
    win = pd.DataFrame(rows)
    return dict(
        instances_mean=float(inst['ready'].mean()),
        p95_ms=float(ok['latency_ms'].quantile(.95)),
        slo_violation_sec=int((per_sec > slo).sum()),
        success_ratio_mean=float(win['success_ratio'].mean()),
        response_time_mean_ms=float(ok['latency_ms'].mean()),
    ), win


def plot(sessions, wins, out: Path):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt

    first = sessions[CONTROLLERS[0]]
    ws, we = first['window']
    slo = float(first['spec']['slo_p95_ms'])
    step = int(first['spec'].get('window_sec', 30))
    plt.rcParams.update({'font.size': 9, 'axes.edgecolor': TEXT2, 'axes.labelcolor': TEXT,
                         'xtick.color': TEXT2, 'ytick.color': TEXT2, 'axes.spines.top': False,
                         'axes.spines.right': False})
    fig, ax = plt.subplots(4, 1, figsize=(10, 9.5), sharex=True,
                           gridspec_kw={'height_ratios': [1, 1.6, 1.3, 1]})
    rate = first['rate']
    ax[0].plot(rate['t'] / 60, rate['expected_rps'], color=TEXT2, lw=1.5)
    ax[0].set_ylabel('Tải thiết kế\n(request/s)')

    for c in CONTROLLERS:
        s, w = sessions[c], wins[c]
        mid = (w['window_start_sec'] + step / 2) / 60
        ax[1].plot(s['inst']['t'] / 60, s['inst']['ready'], color=COLORS[c], lw=2)
        ax[1].plot(s['inst']['t'] / 60, s['inst']['desired'], color=COLORS[c], lw=1, ls='--', alpha=.8)
        ax[2].plot(mid, w['p95_ms'], color=COLORS[c], lw=2, marker='o', ms=3)
        ax[3].plot(mid, w['success_ratio'] * 100, color=COLORS[c], lw=2, marker='o', ms=3)
    ax[1].set_ylabel('Instance\n(10 service)')
    ax[2].axhline(slo, color=TEXT2, lw=1, ls=':')
    ax[2].text(we / 60, slo, f' SLO {slo:.0f} ms', va='bottom', ha='right', color=TEXT2, fontsize=8)
    ax[2].set_ylabel(f'p95 client (ms)\ncửa sổ {step} s')
    from matplotlib.lines import Line2D
    handles = [Line2D([], [], color=COLORS[c], lw=2, label=LABELS[c]) for c in CONTROLLERS] + [
        Line2D([], [], color=TEXT2, lw=2, label='Instance: pod Ready'),
        Line2D([], [], color=TEXT2, lw=1, ls='--', label='Instance: desired (desired > Ready kéo dài = pod Pending)')]
    fig.legend(handles=handles, loc='lower center', ncol=2, frameon=False, fontsize=8)
    ax[3].set_ylabel(f'Request thành công\n(%, cửa sổ {step} s)')
    ax[3].set_xlabel('Thời gian từ đầu phiên (phút)')
    for a in ax:
        a.grid(axis='y', color=GRID, lw=.8)
        a.axvspan(0, ws / 60, color='#f2f2f2', zorder=0)
        for name, start, end, _ in first['bounds']:
            if start:
                a.axvline(start / 60, color=TEXT2, lw=.8, ls='--')
    for name, start, end, measured in first['bounds']:
        ax[0].text((start + end) / 120, 1.02, name + ('' if measured else ' (không đo)'), transform=ax[0].get_xaxis_transform(),
                   ha='center', va='bottom', color=TEXT, fontsize=8)
    ax[3].set_xlim(0, we / 60)
    fig.tight_layout(rect=(0, 0.05, 1, 1))
    fig.savefig(out / 'timeline.png', dpi=160)
    plt.close(fig)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('results', help='thư mục phiên, có hpa/ và autoscaler/')
    ap.add_argument('--out', help='mặc định <results>/report')
    a = ap.parse_args()
    root = Path(a.results)
    out = Path(a.out) if a.out else root / 'report'
    out.mkdir(parents=True, exist_ok=True)

    services = scaled_services()
    sessions, mets, wins = {}, {}, {}
    for c in CONTROLLERS:
        sessions[c] = load_session(root / c, services)
        mets[c], wins[c] = metrics(sessions[c])

    names = ['instances_mean', 'p95_ms', 'slo_violation_sec', 'success_ratio_mean', 'response_time_mean_ms']
    summary = pd.DataFrame({'metric': names, 'hpa': [mets['hpa'][n] for n in names],
                            'autoscaler': [mets['autoscaler'][n] for n in names]})
    diff = (mets['autoscaler']['instances_mean'] - mets['hpa']['instances_mean']) / mets['hpa']['instances_mean'] * 100
    summary.to_csv(out / 'summary.csv', index=False)
    pd.concat([w.assign(controller=c) for c, w in wins.items()]).to_csv(out / 'windows.csv', index=False)
    info = {c: dict(trace_sha256=sessions[c]['report'].get('trace_sha256'),
                    trace_start_epoch=sessions[c]['report']['trace_start_epoch'],
                    dropped=sessions[c]['report'].get('dropped'),
                    requests_censored=sessions[c]['report'].get('requests_censored')) for c in CONTROLLERS}
    (out / 'summary.json').write_text(json.dumps(dict(
        evaluation_window_sec=sessions['hpa']['window'], slo_p95_ms=sessions['hpa']['spec']['slo_p95_ms'],
        metrics=mets, instances_diff_pct=diff, sessions=info), indent=1, ensure_ascii=False), encoding='utf-8')
    plot(sessions, wins, out)

    pd.set_option('display.float_format', lambda v: f'{v:,.3f}')
    print(summary.to_string(index=False))
    print(f'instances_diff_pct (autoscaler so với hpa): {diff:+.1f} %')
    print(f'-> {out}')


if __name__ == '__main__':
    main()
