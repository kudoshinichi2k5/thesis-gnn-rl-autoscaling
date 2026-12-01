def planned_counts(events, family, T, offset=0.0):
    a = np.zeros(T)
    for ev in events:
        t = int((float(ev['t']) + offset) // DT)
        if 0 <= t < T:
            a[t] += 1 if ev['kind'] == 'request' else int(ev['size']) + (3 if family == 'pareto' else 1)
    return a

def lag_matrix(a):
    return np.column_stack([np.r_[np.zeros(k), a][:len(a)] for k in range(K)])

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
            q_start = self.backlog
            q_end = max(0.0, q_start + (rate - throughput) * dt)
            if q_start > 0 and q_end == 0 and throughput > rate:
                q_area = 0.5 * q_start * min(dt, q_start / (throughput - rate))
            else:
                q_area = 0.5 * (q_start + q_end) * dt
            wait_ms = 1000.0 * q_area / (dt * max(throughput, 1e-06))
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