def event_records(run_id):
    with (CAMPAIGN / run_id / 'capacity_events.jsonl').open() as f:
        return [json.loads(line) for line in f if line.strip()]

def ready_intervals(run_id):
    rec = event_records(run_id)
    snap = sorted([r for r in rec if r['kind'] == 'snapshot'], key=lambda r: r['epoch'])
    before = {r['index']: r['before'] for r in rec if r['kind'] == 'action_start'}
    out = []
    for r in rec:
        if r['kind'] != 'command':
            continue
        service = r['service']
        target = int(r['desired'])
        prior = int(before[r['index']][service]['desired'])
        if target <= prior:
            continue
        ack = float(r['completed_epoch'])
        lower = ack
        for q in snap:
            t = float(q['epoch'])
            if t < ack:
                continue
            if int(q['state'][service]['ready']) >= target:
                out.append({'run': run_id, 'service': service, 'lower_s': max(0.0, lower - ack), 'upper_s': max(0.0, t - ack), 'mid_s': max(0.0, (lower + t) / 2 - ack)})
                break
            lower = t
    return out

def fit_nn(X, y):
    X = np.asarray(X, float)
    y = np.asarray(y, float)
    mask = np.isfinite(X).all(axis=1) & np.isfinite(y) & (y >= 0)
    X = X[mask]
    y = y[mask]
    if not len(y):
        return np.zeros(X.shape[1])
    scale = np.maximum(np.sqrt(np.mean(X * X, axis=0)), 1e-09)
    coef = nnls(np.vstack([X / scale, 0.1 * np.eye(X.shape[1])]), np.r_[y, np.zeros(X.shape[1])], maxiter=10000)[0] / scale
    return coef

def planned_counts(events, family, T, offset=0.0):
    a = np.zeros(T)
    for ev in events:
        t = int((float(ev['t']) + offset) // DT)
        if 0 <= t < T:
            a[t] += 1 if ev['kind'] == 'request' else int(ev['size']) + (3 if family == 'pareto' else 1)
    return a

def lag_matrix(a):
    return np.column_stack([np.r_[np.zeros(k), a][:len(a)] for k in range(K)])

def trailing(a, n=4):
    a = np.asarray(a)
    return np.array([a[max(0, i - n + 1):i + 1].mean(axis=0) for i in range(len(a))])

def read_run(item, family):
    p = CAMPAIGN / item['id']
    m = json.loads((p / 'meta.json').read_text())
    start = m['start'] - m['start'] % 10
    r = {'key': item['id'], 'scenario': family, 'meta': m, 'node': pd.read_csv(p / 'node_metrics.csv'), 'svc': pd.read_csv(p / 'service_metrics.csv'), 'edge': pd.read_csv(p / 'edge_metrics.csv'), 'locust': pd.DataFrame(), 'report': {}}
    fd.prepare_runs([r])
    x, e, _, _ = fd.build_run_arrays(r, list(SERVICE_EDGES), correct_coverage=False)
    T = r['T']
    cl = pd.read_csv(p / 'client_requests.csv', low_memory=False)
    ts = pd.to_numeric(cl.t_start, errors='coerce')
    te = pd.to_numeric(cl.t_end, errors='coerce')
    lat = pd.to_numeric(cl.latency_ms, errors='coerce')
    status = pd.to_numeric(cl.status, errors='coerce')
    good = te.notna() & lat.notna() & (status >= 200) & (status < 400) & cl.error.fillna('').eq('')
    starts = np.bincount(((ts.dropna() - start) // 10).astype(int).clip(lower=0), minlength=T)[:T].astype(float) / 10
    endbin = (te - start) // 10
    p95 = lat[good].groupby(endbin[good]).quantile(0.95).reindex(range(T)).to_numpy()
    completed = np.bincount(endbin[good].astype(int).clip(lower=0), minlength=T)[:T].astype(float)
    bad = te.notna() & ~good
    failures = np.bincount(endbin[bad].astype(int).clip(lower=0), minlength=T)[:T].astype(float)
    events = planned_counts(item['events'], family, T, m['start'] - start)
    a = lag_matrix(events) / 10
    return {'id': item['id'], 'family': family, 'x': x[:, :, [fd.NF.index(n) for n in NODE]], 'e': e[:, :, [fd.EF.index(n) for n in EDGE]], 'lag': a[fd.WARMUP_DROP:], 'rate': starts[fd.WARMUP_DROP:], 'p95': p95[fd.WARMUP_DROP:], 'completed': completed[fd.WARMUP_DROP:], 'failures': failures[fd.WARMUP_DROP:], 'trace_sha': hashlib.sha256(json.dumps(item['events'], sort_keys=True).encode()).hexdigest()}

def pressure(rate, ready):
    return (IDLE * ready + WORK * rate) / np.maximum(LIMIT * ready, 1e-09)

def qos_features(rate, ready):
    p = pressure(rate, ready)
    return np.r_[1.0, rate, p, np.maximum(p - 0.7, 0.0) ** 2]

def sensors(f, rate, ready, cpu, rate40, prev):
    r = RATE[f] * rate
    e = EDGE_RATE[f] * rate
    x = np.zeros((11, 10))
    z = np.zeros((15, 3))
    values = {'rps_in': r, 'rps_in_delta': r - prev, 'rps_per_replica': r / np.maximum(ready, 1), 'cpu_cores': cpu, 'replicas': ready}
    for n, coef in RESOURCE.items():
        values[n] = coef[:, 0] * ready + coef[:, 1] * rate40
    for n, coef in LAT_COEF.items():
        values[n] = np.where(r > 0, coef[:, 0] + coef[:, 1] * r / np.maximum(ready, 1), 0.0)
    values['latency_p95_ms'] = np.maximum(values['latency_p95_ms'], values['latency_p50_ms'])
    for n, v in values.items():
        x[:, NODE.index(n)] = v
    for n, v in {'call_rate': e, 'call_ratio': np.divide(e, r[EI[:, 0]], out=np.zeros_like(e), where=r[EI[:, 0]] > 0), 'edge_latency_p95_ms': np.where(e > 0, EDGE_LAT[:, 0] + EDGE_LAT[:, 1] * e / np.maximum(ready[EI[:, 1]], 1), 0.0)}.items():
        z[:, EDGE.index(n)] = v
    return (x.astype(np.float32), z.astype(np.float32), r)

class ReducedCore:
    """Single bottleneck fluid approximation; no Pod IDs, no simulated Jaeger infrastructure."""

    def __init__(self, family, events, seed, initial=None, offset=0.0, bins=None):
        self.family = family
        self.seed = int(seed)
        self.time = 0.0
        self.bin = 0
        self.ready = np.array([int(initial[s]) for s in S], dtype=int) if initial is not None else np.ones(11, dtype=int)
        self.desired = self.ready.copy()
        self.physical = self.ready.copy()
        assert np.all(self.ready >= 1) and self.ready.sum() <= POD_BUDGET and (self.ready[SI['redis-cart']] == 1)
        self.transitions = []
        self.last = np.full(11, -np.inf)
        self.backlog = 0.0
        self.total_arrived = 0.0
        self.total_done = 0.0
        self.arrivals = planned_counts(events, family, bins if bins is not None else int((WARMUP_SECONDS + EPISODE_STEPS * CONTROL_SECONDS) / 10) + 1, offset=offset)
        self.lag = lag_matrix(self.arrivals) / 10.0
        self.rate40 = deque(maxlen=4)
        self.cpu40 = deque(maxlen=4)
        self.history = deque(maxlen=18)
        self.edges = deque(maxlen=18)
        self.prev_rps = np.zeros(11)
        self.last_stats = {}

    def mask(self):
        cooldown = np.clip(1.0 - (self.time - self.last) / SCALE_COOLDOWN_SECONDS, 0.0, 1.0)
        return build_action_mask(self.desired, self.ready, self.physical, cooldown, POD_BUDGET, SIM_MAX_PER_SERVICE)

    def apply(self, a):
        if not 0 <= int(a) < 21:
            raise ValueError('Action outside 0..20')
        if not self.mask()[int(a)]:
            return False
        if a == 0:
            return True
        i = CI[(a - 1) // 2]
        delta = 1 if a % 2 == 0 else -1
        self.last[i] = self.time
        self.desired[i] += delta
        if delta == 1:
            self.physical[i] += 1
            self.transitions.append((self.time + START[i], i, 1))
        else:
            self.ready[i] -= 1
            self.transitions.append((self.time + DRAIN_TIME[i], i, -1))
        self.finish_due()
        return True

    def finish_due(self):
        keep = []
        for end, i, d in self.transitions:
            if end <= self.time + 1e-08:
                if d == 1:
                    self.ready[i] += 1
                else:
                    self.physical[i] -= 1
            else:
                keep.append((end, i, d))
        self.transitions = keep

    def advance_bin(self):
        rate = max(0.0, float(self.lag[self.bin] @ LAG[self.family]))
        end = self.time + DT
        done = 0.0
        cpu_sec = np.zeros(11)
        cost = 0.0
        p95_integral = 0.0
        backlog_area = 0.0
        qfeature_integral = np.zeros_like(QCOEF)
        wait_integral = 0.0
        while self.time < end - 1e-08:
            self.finish_due()
            boundary = min([end] + [x[0] for x in self.transitions])
            dt = boundary - self.time
            cap = np.maximum((LIMIT - IDLE) * self.ready, 0.0)
            throughput = float(np.min(np.divide(cap, WORK, out=np.full(11, np.inf), where=WORK > 1e-12)))
            if not np.isfinite(throughput):
                throughput = rate
            offered = self.backlog + rate * dt
            completed = min(offered, throughput * dt)
            served = completed / max(dt, 1e-09)
            wait_ms = 1000.0 * self.backlog / max(throughput, 1e-06)
            qfeat = qos_features(rate, self.ready)
            latency = float(qfeat @ QCOEF) + QUEUE_GAIN * wait_ms
            qfeature_integral += qfeat * dt
            wait_integral += wait_ms * dt
            q0 = self.backlog
            self.backlog = max(0.0, offered - completed)
            done += completed
            if q0 > 0 and self.backlog == 0 and (throughput > rate):
                backlog_area += 0.5 * q0 * min(dt, q0 / (throughput - rate))
            else:
                backlog_area += 0.5 * (q0 + self.backlog) * dt
            cpu_sec += np.minimum(IDLE * self.ready + WORK * served, LIMIT * self.ready) * dt
            cost += float(REQUEST @ self.physical) * dt
            p95_integral += latency * dt
            self.time = boundary
        self.finish_due()
        self.bin += 1
        self.total_arrived += rate * DT
        self.total_done += done
        assert abs(self.total_arrived - self.total_done - self.backlog) < 1e-05 * max(1, self.total_arrived)
        assert np.all(self.ready <= self.desired) and np.all(self.desired <= self.physical) and (self.physical.sum() <= POD_BUDGET)
        assert self.ready[SI['redis-cart']] == self.desired[SI['redis-cart']] == self.physical[SI['redis-cart']] == 1
        self.rate40.append(done / DT)
        self.cpu40.append(cpu_sec / DT)
        rate40 = float(np.mean(self.rate40))
        cpu40 = np.mean(self.cpu40, axis=0)
        x, e, self.prev_rps = sensors(self.family, done / DT, self.ready, cpu40, rate40, self.prev_rps)
        self.history.append(x)
        self.edges.append(e)
        return {'rate': rate, 'completed': done, 'cpu': cpu_sec / DT, 'cost': cost, 'p95_proxy_ms': p95_integral / DT, 'backlog': self.backlog, 'backlog_area': backlog_area, 'qfeatures': qfeature_integral / DT, 'queue_wait_proxy_ms': wait_integral / DT}

    def interval(self, seconds):
        assert seconds % 10 == 0
        rows = [self.advance_bin() for _ in range(int(seconds // 10))]
        self.last_stats = {'rate': float(np.mean([r['rate'] for r in rows])), 'completed': sum((r['completed'] for r in rows)), 'cpu': np.mean([r['cpu'] for r in rows], axis=0), 'cost': sum((r['cost'] for r in rows)), 'p95_proxy_ms': float(np.mean([r['p95_proxy_ms'] for r in rows])), 'backlog': self.backlog, 'qos_loss': sum((r['rate'] * DT * max(0.0, r['p95_proxy_ms'] / DEADLINE_MS - 1.0) for r in rows)), 'mean_backlog': sum((r['backlog_area'] for r in rows)) / seconds}
        return self.last_stats

    def observe(self, predictive):
        cooldown = np.clip(1.0 - (self.time - self.last) / SCALE_COOLDOWN_SECONDS, 0.0, 1.0)
        return build_raw_observation(np.asarray(self.history), np.asarray(self.edges), self.desired, self.ready, self.physical, cooldown, REQUEST, predictive)

def build_action_mask(desired, ready, physical, cooldown, pod_budget, max_per_service=None):
    desired, ready, physical, cooldown = map(np.asarray, (desired, ready, physical, cooldown))
    assert all((a.shape == (11,) and np.isfinite(a).all() for a in (desired, ready, physical, cooldown)))
    m = np.zeros(21, dtype=bool)
    m[0] = True
    for j, i in enumerate(CI):
        stable = desired[i] == ready[i] == physical[i] and cooldown[i] <= 1e-09
        m[1 + 2 * j] = stable and desired[i] > 1
        m[2 + 2 * j] = stable and physical.sum() < pod_budget and (max_per_service is None or desired[i] < max_per_service)
    return m

def build_raw_observation(node_history, edge_history, desired, ready, physical, cooldown, request_per_pod, predictive=True):
    x = np.asarray(node_history, dtype=np.float32)
    e = np.asarray(edge_history, dtype=np.float32)
    desired, ready, physical, cooldown, request_per_pod = [np.asarray(a, dtype=float) for a in (desired, ready, physical, cooldown, request_per_pod)]
    assert x.shape == (18, 11, 10) and e.shape == (18, 15, 3) and np.isfinite(x).all() and np.isfinite(e).all()
    assert all((a.shape == (11,) and np.isfinite(a).all() for a in (desired, ready, physical, cooldown, request_per_pod)))
    assert np.all(request_per_pod > 0) and np.all(physical >= ready) and np.all((cooldown >= 0) & (cooldown <= 1))
    cpu = np.maximum(x[-1, :, NODE.index('cpu_cores')], 0.0)
    util = cpu / np.maximum(request_per_pod * physical, 1e-09)
    rates = np.maximum(x[:, :, NODE.index('rps_in')], 0.0)
    current = rates[-3:].mean(axis=0)
    previous = rates[-6:-3].mean(axis=0)
    fe = SI['frontend']
    span_present = bool(rates[-1, fe] > 0)
    span_p95 = max(0.0, float(x[-1, fe, NODE.index('latency_p95_ms')])) if span_present else 0.0
    base = np.column_stack([util[CI], current[CI], desired[CI], ready[CI], physical[CI], cooldown[CI]]).ravel()
    base = np.r_[base, current[fe], span_p95, current[fe] - previous[fe], util[SI['redis-cart']], float(span_present)].astype(np.float32)
    if predictive:
        pred = FROZEN_PREDICTOR.predict(x[None], e[None])[0]
        assert pred.shape == (6, 11, 2) and np.isfinite(pred).all()
        out = np.array([pred[h, i, k] for i in CI for h in (2, 5) for k in (1, 0)], dtype=np.float32)
        base = np.r_[base, np.maximum(out, 0.0)].astype(np.float32)
    assert base.shape == ((105,) if predictive else (65,)) and np.isfinite(base).all()
    return base

def policy_observation(raw, predictive):
    scale = _OBS_SCALE_105 if predictive else _OBS_SCALE_65
    raw = np.asarray(raw, dtype=np.float64)
    assert raw.shape == scale.shape and np.isfinite(raw).all() and np.all(np.delete(raw, 62) >= 0)
    out = (np.sign(raw) * np.log1p(np.abs(raw) / scale)).astype(np.float32)
    assert np.isfinite(out).all()
    return out

class ReducedPPOEnv(gym.Env):
    metadata = {'render_modes': []}

    def __init__(self, predictive=True, training=True, family=None, seed=0, evaluation_item=None):
        super().__init__()
        self.predictive = predictive
        self.training = training
        self.family = family
        self.seed0 = int(seed)
        self.episode = 0
        self.evaluation_item = evaluation_item
        assert evaluation_item is None or (not training and family is not None)
        if evaluation_item is not None:
            assert any((evaluation_item is it for it in TRAIN_BANK[family] + DEV_BANK[family])), 'Evaluation item must match workload family.'
        self.action_space = spaces.Discrete(21)
        self.observation_space = spaces.Box(low=np.where(np.arange(105 if predictive else 65) == 62, -np.inf, 0.0).astype(np.float32), high=np.full(105 if predictive else 65, np.inf, dtype=np.float32), dtype=np.float32)

    def reset(self, *, seed=None, options=None):
        super().reset(seed=seed)
        if seed is not None:
            self.seed0 = int(seed)
            self.episode = 0
        chosen = self.seed0 + self.episode
        self.episode += 1
        rng = np.random.default_rng(chosen)
        f = self.family or FAMS[int(rng.integers(len(FAMS)))]
        bank = TRAIN_BANK if self.training else DEV_BANK
        item = self.evaluation_item if self.evaluation_item is not None else bank[f][int(rng.integers(len(bank[f])))]
        events = item['events']
        if self.training and AUGMENT_TRAIN_ARRIVALS:
            factor = float(rng.uniform(0.8, 1.2))
            tmp = []
            for ev in events:
                if factor >= 1 or rng.random() < factor:
                    tmp.append(ev)
                if factor > 1 and rng.random() < factor - 1:
                    tmp.append(ev)
            events = tmp
        self.core = ReducedCore(f, events, chosen, initial=item['initial'])
        self.steps = 0
        self.trace_id = item['id']
        self.core.interval(WARMUP_SECONDS - CONTROL_SECONDS)
        self.core.interval(CONTROL_SECONDS)
        return (policy_observation(self.core.observe(self.predictive), self.predictive), {'family': f, 'trace_id': self.trace_id, 'research_only': True})

    def action_masks(self):
        return self.core.mask()

    def step(self, action):
        if not self.action_space.contains(action):
            raise ValueError('Action outside Discrete(21)')
        a = int(action)
        ok = self.core.apply(a)
        applied = a if ok else 0
        x = self.core.interval(CONTROL_SECONDS)
        self.steps += 1
        truncated = self.steps >= EPISODE_STEPS
        slo = (x['qos_loss'] + x['mean_backlog']) / BASE_OPS
        cost = max(0.0, (x['cost'] / CONTROL_SECONDS - REQUEST.sum()) / REQUEST.sum())
        churn = float(applied != 0) / 10.0
        reward = -(SLO_WEIGHT * slo + COST_WEIGHT * cost + CHURN_WEIGHT * churn)
        info = {'family': self.core.family, 'trace_id': self.trace_id, 'time_sec': self.core.time, 'applied_action': applied, 'proposed_action': a, 'invalid_action': int(not ok), 'qos_proxy_loss': slo, 'mean_backlog': x['mean_backlog'], 'offered_weighted_latency_excess': x['qos_loss'], 'cost_loss': cost, 'churn': churn, 'completed_client_equivalents': x['completed'], 'backlog_client_equivalents': x['backlog'], 'p95_proxy_ms': x['p95_proxy_ms'], 'cpu_request_core_seconds': x['cost'], 'ready': self.core.ready.tolist(), 'desired': self.core.desired.tolist(), 'physical': self.core.physical.tolist(), 'http_error_rate': None, 'research_only': True, 'reward_raw': float(reward), 'reward_scaled': float(reward / REWARD_SCALE), 'offered_client_equivalents_per_sec': float(x['rate']), 'modeled_bottleneck_service': S[int(np.argmin(np.divide((LIMIT - IDLE) * self.core.ready, WORK, out=np.full(11, np.inf), where=WORK > 1e-12)))], 'capacity_at_interval_end_ops_per_sec': float(np.min(np.divide((LIMIT - IDLE) * self.core.ready, WORK, out=np.full(11, np.inf), where=WORK > 1e-12)))}
        assert np.isfinite(reward)
        return (policy_observation(self.core.observe(self.predictive), self.predictive), float(reward / REWARD_SCALE), False, truncated, info)

def core_checks():
    f = FAMS[0]
    events = TRAIN_BANK[f][0]['events']
    h = ReducedCore(f, events, 7)
    u = ReducedCore(f, events, 7)
    h.interval(WARMUP_SECONDS)
    u.interval(WARMUP_SECONDS)
    assert np.allclose(h.ready, u.ready) and np.allclose(h.history, u.history)
    i = SI['recommendationservice']
    a = 2 + 2 * C.index('recommendationservice')
    assert u.apply(a)
    assert u.ready[i] == 1 and u.desired[i] == 2 and (u.physical[i] == 2)
    assert not u.mask()[a]
    timeline = []
    for _ in range(max(4, int(math.ceil(START[i] / CONTROL_SECONDS)) + 1)):
        h.interval(CONTROL_SECONDS)
        u.interval(CONTROL_SECONDS)
        timeline.append({'time_sec': u.time, 'ready': int(u.ready[i]), 'desired': int(u.desired[i]), 'hold_p95_proxy_ms': h.last_stats['p95_proxy_ms'], 'up_p95_proxy_ms': u.last_stats['p95_proxy_ms'], 'hold_backlog': h.backlog, 'up_backlog': u.backlog})
    assert timeline[0]['ready'] == 1 and timeline[-1]['ready'] == 2
    assert u.apply(a - 1)
    assert u.ready[i] == 1 and u.physical[i] == 2
    u.interval(CONTROL_SECONDS)
    assert u.physical[i] == 1
    assert h.observe(False).shape == (65,) and u.observe(True).shape == (105,)
    stress = ReducedCore(f, events, 9)
    stress.interval(WARMUP_SECONDS)
    for _ in range(POD_BUDGET - 11):
        candidates = np.flatnonzero(stress.mask())
        ups = [int(a) for a in candidates if a > 0 and a % 2 == 0]
        if not ups:
            break
        assert stress.apply(ups[0])
        stress.interval(CONTROL_SECONDS)
    assert stress.physical.sum() <= POD_BUDGET
    if stress.physical.sum() == POD_BUDGET:
        assert not stress.mask()[2::2].any()
    assert stress.mask()[0]
    a = ReducedCore(f, events, 3)
    b = ReducedCore(f, events, 3)
    a.interval(WARMUP_SECONDS)
    b.interval(WARMUP_SECONDS)
    bottleneck = int(np.argmin(np.divide((LIMIT - IDLE) * a.ready, WORK, out=np.full(11, np.inf), where=WORK > 1e-12)))
    if bottleneck in CI:
        action = 2 + 2 * list(CI).index(bottleneck)
        assert b.apply(action)
        for _ in range(3):
            a.lag[a.bin:a.bin + 3] *= 5.0
            b.lag[b.bin:b.bin + 3] *= 5.0
            a.interval(CONTROL_SECONDS)
            b.interval(CONTROL_SECONDS)
        assert b.total_done + 1e-06 >= a.total_done
    return {'software_checks_passed': True, 'research_only': True, 'scientific_go': False, 'matched_simulation_timeline': timeline}

def replay_recorded(run, item, with_forecast=True):
    m = json.loads((CAMPAIGN / run['id'] / 'meta.json').read_text())
    origin = float(m['start'] - m['start'] % 10)
    total = len(run['x']) + fd.WARMUP_DROP
    core = ReducedCore(run['family'], item['events'], 0, initial=item['initial'], offset=float(m['start']) - origin, bins=total + 1)
    commands = defaultdict(list)
    for ev in event_records(run['id']):
        if ev['kind'] == 'command':
            commands[max(0, int(math.ceil((float(ev['completed_epoch']) - origin) / DT)))].append(ev)
    rows = []
    nx = []
    ee = []
    for b in range(total):
        for ev in commands[b]:
            i = SI[ev['service']]
            target = int(ev['desired'])
            delta = target - int(core.desired[i])
            assert not any((x[1] == i for x in core.transitions))
            core.desired[i] = target
            core.last[i] = core.time
            if delta > 0:
                core.physical[i] += delta
                core.transitions.extend([(core.time + START[i], i, 1)] * delta)
            elif delta < 0:
                core.ready[i] += delta
                core.transitions.extend([(core.time + DRAIN_TIME[i], i, -1)] * -delta)
        a = core.advance_bin()
        if b < fd.WARMUP_DROP:
            continue
        j = b - fd.WARMUP_DROP
        real = run['x'][j]
        sim = core.history[-1]
        nx.append(sim.copy())
        ee.append(core.edges[-1].copy())
        rows.append({'run': run['id'], 'family': run['family'], 'bin': b, 'cpu_mae_cores': float(np.mean(abs(sim[:, NODE.index('cpu_cores')] - real[:, NODE.index('cpu_cores')]))), 'rps_mae': float(np.mean(abs(sim[:, NODE.index('rps_in')] - real[:, NODE.index('rps_in')]))), 'available_proxy_mae': float(np.mean(abs(core.ready - real[:, NODE.index('replicas')]))), 'sim_p95_proxy_ms': a['p95_proxy_ms'], 'real_client_p95_ms': float(run['p95'][j]), 'sim_completed': a['completed'], 'real_successful_completed': float(run['completed'][j]), 'sim_backlog': a['backlog'], 'queue_wait_proxy_ms': a['queue_wait_proxy_ms'], 'qfeatures': a['qfeatures'].tolist()})
    if not with_forecast:
        return (rows, [])
    X = np.array(nx)
    E = np.array(ee)
    actual = run['x']
    realedge = run['e']
    ends = np.arange(17, len(X) - 6, 3)
    pf = lambda x, e: FROZEN_PREDICTOR.predict(np.stack([x[t - 17:t + 1] for t in ends]), np.stack([e[t - 17:t + 1] for t in ends]))
    ps = pf(X, E)
    pr = pf(actual, realedge)
    forecast = []
    for h in (2, 5):
        for k, target in enumerate(meta['targets']):
            gap = float(np.mean(abs(ps[:, h, CI, k] - pr[:, h, CI, k])))
            ref = float(np.mean(abs(pr[:, h, CI, k] - actual[ends + h + 1][:, CI, NODE.index(target)])))
            forecast.append({'run': run['id'], 'family': run['family'], 'horizon_s': (h + 1) * 10, 'target': target, 'forecast_gap_mae': gap, 'reference_mae': ref, 'windows': len(ends)})
    return (rows, forecast)