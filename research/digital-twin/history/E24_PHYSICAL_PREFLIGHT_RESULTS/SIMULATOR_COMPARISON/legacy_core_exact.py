class ReducedCore:
    """Single bottleneck fluid approximation; no Pod IDs, no simulated Jaeger infrastructure."""
    def __init__(self,family,events,seed,initial=None,offset=0.,bins=None):
        self.family=family; self.seed=int(seed); self.time=0.; self.bin=0
        self.ready=np.array([int(initial[s]) for s in S],dtype=int) if initial is not None else np.ones(11,dtype=int); self.desired=self.ready.copy(); self.physical=self.ready.copy()
        assert np.all(self.ready>=1) and self.ready.sum()<=POD_BUDGET and self.ready[SI['redis-cart']]==1
        self.transitions=[]; self.last=np.full(11,-np.inf); self.backlog=0.; self.total_arrived=0.; self.total_done=0.
        self.arrivals=planned_counts(events,family,bins if bins is not None else int((WARMUP_SECONDS+EPISODE_STEPS*CONTROL_SECONDS)/10)+1,offset=offset)
        self.lag=lag_matrix(self.arrivals)/10.; self.rate40=deque(maxlen=4); self.cpu40=deque(maxlen=4)
        self.history=deque(maxlen=18);self.edges=deque(maxlen=18);self.prev_rps=np.zeros(11);self.last_stats={}
    def mask(self):
        cooldown=np.clip(1.-(self.time-self.last)/SCALE_COOLDOWN_SECONDS,0.,1.)
        return build_action_mask(self.desired,self.ready,self.physical,cooldown,POD_BUDGET,SIM_MAX_PER_SERVICE)
    def apply(self,a):
        if not 0<=int(a)<21: raise ValueError('Action outside 0..20')
        if not self.mask()[int(a)]: return False
        if a==0:return True
        i=CI[(a-1)//2]; delta=1 if a%2==0 else -1; self.last[i]=self.time; self.desired[i]+=delta
        if delta==1:
            self.physical[i]+=1; self.transitions.append((self.time+START[i],i,1))
        else:
            self.ready[i]-=1;self.transitions.append((self.time+DRAIN_TIME[i],i,-1))
        self.finish_due();return True
    def finish_due(self):
        keep=[]
        for end,i,d in self.transitions:
            if end<=self.time+1e-8:
                if d==1:self.ready[i]+=1
                else:self.physical[i]-=1
            else:keep.append((end,i,d))
        self.transitions=keep
    def advance_bin(self):
        # Only exogenous events within the elapsed bin contribute. Lagged sessions
        # approximate operation demand; no historical future CPU/RPS/latency replay.
        rate=max(0.,float(self.lag[self.bin]@LAG[self.family])); end=self.time+DT
        done=0.; cpu_sec=np.zeros(11); cost=0.; p95_integral=0.; backlog_area=0.; qfeature_integral=np.zeros_like(QCOEF); wait_integral=0.
        while self.time<end-1e-8:
            self.finish_due(); boundary=min([end]+[x[0] for x in self.transitions]); dt=boundary-self.time
            cap=np.maximum((LIMIT-IDLE)*self.ready,0.); throughput=float(np.min(np.divide(cap,WORK,out=np.full(11,np.inf),where=WORK>1e-12)))
            if not np.isfinite(throughput):throughput=rate
            offered=self.backlog+rate*dt; completed=min(offered,throughput*dt); served=completed/max(dt,1e-9)
            # A separate fluid-queue delay term estimates backlog waiting; p95 is a proxy, not exact request quantile.
            wait_ms=1000.*self.backlog/max(throughput,1e-6)
            qfeat=qos_features(rate,self.ready); latency=float(qfeat@QCOEF)+QUEUE_GAIN*wait_ms
            qfeature_integral+=qfeat*dt;wait_integral+=wait_ms*dt
            q0=self.backlog; self.backlog=max(0.,offered-completed);done+=completed
            # Exact area for a linear queue, including empty-queue time when service drains it.
            if q0>0 and self.backlog==0 and throughput>rate:
                backlog_area+=.5*q0*min(dt,q0/(throughput-rate))
            else:backlog_area+=.5*(q0+self.backlog)*dt
            cpu_sec+=np.minimum(IDLE*self.ready+WORK*served,LIMIT*self.ready)*dt
            cost+=float(REQUEST@self.physical)*dt;p95_integral+=latency*dt;self.time=boundary
        self.finish_due(); self.bin+=1;self.total_arrived+=rate*DT;self.total_done+=done
        assert abs(self.total_arrived-self.total_done-self.backlog)<1e-5*max(1,self.total_arrived)
        assert np.all(self.ready<=self.desired) and np.all(self.desired<=self.physical) and self.physical.sum()<=POD_BUDGET
        assert self.ready[SI['redis-cart']]==self.desired[SI['redis-cart']]==self.physical[SI['redis-cart']]==1
        self.rate40.append(done/DT); self.cpu40.append(cpu_sec/DT)
        rate40=float(np.mean(self.rate40));cpu40=np.mean(self.cpu40,axis=0)
        # Modeled sampled rates reflect completed client-equivalent work, not a real trace stream.
        x,e,self.prev_rps=sensors(self.family,done/DT,self.ready,cpu40,rate40,self.prev_rps)
        self.history.append(x);self.edges.append(e)
        return {'rate':rate,'completed':done,'cpu':cpu_sec/DT,'cost':cost,'p95_proxy_ms':p95_integral/DT,'backlog':self.backlog,'backlog_area':backlog_area,'qfeatures':qfeature_integral/DT,'queue_wait_proxy_ms':wait_integral/DT}
    def interval(self,seconds):
        assert seconds%10==0
        rows=[self.advance_bin() for _ in range(int(seconds//10))]; self.last_stats={'rate':float(np.mean([r['rate'] for r in rows])),'completed':sum(r['completed'] for r in rows),'cpu':np.mean([r['cpu'] for r in rows],axis=0),'cost':sum(r['cost'] for r in rows),'p95_proxy_ms':float(np.mean([r['p95_proxy_ms'] for r in rows])),'backlog':self.backlog,
          'qos_loss':sum(r['rate']*DT*max(0.,r['p95_proxy_ms']/DEADLINE_MS-1.) for r in rows), 'mean_backlog':sum(r['backlog_area'] for r in rows)/seconds}
        return self.last_stats
    def observe(self,predictive):
        cooldown=np.clip(1.-(self.time-self.last)/SCALE_COOLDOWN_SECONDS,0.,1.)
        return build_raw_observation(np.asarray(self.history),np.asarray(self.edges),self.desired,self.ready,self.physical,cooldown,REQUEST,predictive)