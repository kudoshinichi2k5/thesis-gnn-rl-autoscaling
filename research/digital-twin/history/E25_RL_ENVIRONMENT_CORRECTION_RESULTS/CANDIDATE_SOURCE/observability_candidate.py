"""Conservative E25 candidate: preserves the E20 225-D observation contract.

No latent backlog, future arrivals, capacity scenario ID, or action labels are
added. The explicit no-op makes train/serve provenance auditable until causal
request-start/completion telemetry exists.
"""
OBSERVATION_DIM=225
def transform(base_observation):
    if len(base_observation)!=OBSERVATION_DIM:
        raise ValueError('expected frozen 225D observation')
    return base_observation
