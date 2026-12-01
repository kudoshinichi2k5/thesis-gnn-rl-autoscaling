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