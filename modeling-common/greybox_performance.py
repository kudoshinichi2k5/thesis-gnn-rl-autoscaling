"""Inference for an observational, action-stratified 30-second performance model."""
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np


SERVICES = ("frontend", "cartservice", "currencyservice", "productcatalogservice", "recommendationservice")
SCHEMA = "greybox-performance-development-v1"


def action_key(action):
    changed = [(name, delta) for name, delta in action.items() if delta]
    if not changed:
        return "hold"
    if len(changed) != 1 or changed[0][0] not in SERVICES or changed[0][1] not in (-1, 1):
        raise ValueError("model supports hold or one single-step service action")
    return f"{changed[0][0]}:{changed[0][1]:+d}"


def features(rate, p95, state, cpu, exposure):
    if any(isinstance(v, bool) or not isinstance(v, (int, float)) for v in (rate, p95, exposure)):
        raise ValueError("workload, latency and exposure must be numeric")
    values = [float(rate), float(p95), float(exposure)]
    if any(not math.isfinite(x) or x < 0 for x in values) or exposure > 1:
        raise ValueError("invalid workload, previous latency or action exposure")
    ready = [state[s]["ready"] for s in SERVICES]
    pending = [state[s]["pending"] for s in SERVICES]
    cpus = [cpu[s] for s in SERVICES]
    if any(isinstance(v, bool) or not isinstance(v, (int, float))
           or not math.isfinite(v) or v < 0 for v in ready + pending + cpus):
        raise ValueError("replicas and CPU must be finite and nonnegative")
    if any(int(v) != v for v in ready + pending):
        raise ValueError("replica counts must be integers")
    return np.asarray([math.log1p(rate), math.log1p(p95), *ready, *pending,
                       *cpus, exposure], dtype=float)


class GreyboxPerformance:
    """Loads fitted parameters; predictions are development diagnostics, not causal."""

    autonomous_training_eligible = False

    def __init__(self, artifact):
        if artifact.get("schema") != SCHEMA or artifact.get("training_population") != "D1_TRAIN":
            raise ValueError("invalid model artifact or training population")
        if artifact.get("autonomous_training_eligible") is not False:
            raise ValueError("development artifact cannot authorize autonomous training")
        self.artifact = artifact

    @classmethod
    def load(cls, path):
        with Path(path).open(encoding="utf-8") as stream:
            return cls(json.load(stream))

    def _context(self, context):
        if context["elapsed_sec"] != 30:
            raise ValueError("backend is defined only for 30-second steps")
        state = context["state"]["lifecycle"]
        previous = context["previous_performance"]
        rate = context["workload"]["designed_rate_asof"]
        scenario = context["workload"]["scenario"]
        action = action_key(context["action"])
        if "action_exposure" not in context:
            raise ValueError("action exposure must be explicitly supplied")
        exposure = context["action_exposure"]
        timing = context.get("action_timing_source")
        if action == "hold":
            if exposure != 0 or timing != "no_action":
                raise ValueError("hold requires zero exposure and no_action timing")
        elif timing not in {"retrospective_logged_command_epoch", "assumed_boundary_acceptance"}:
            raise ValueError("non-hold exposure requires an explicit timing source")
        p95 = previous["client_p95_ms"]
        if p95 is None:
            raise ValueError("previous completion-cohort p95 is unavailable")
        cpu = previous["service_cpu_cores"]
        x = features(rate, p95["point"], state, cpu, exposure)
        vector = tuple(int(state[s]["ready"]) for s in SERVICES)
        if not isinstance(scenario, str) or not scenario:
            raise ValueError("workload scenario is required")
        return action, scenario, x, vector

    def support(self, context):
        try:
            key, scenario, x, vector = self._context(context)
        except (KeyError, TypeError, ValueError) as exc:
            return False, f"invalid model context: {exc}"
        group = self.artifact["strata"].get(key)
        if group is None:
            return False, "action stratum not observed in D1 TRAIN"
        sparse = key != "hold" and group.get("support_status") != "OBSERVATIONAL_ONLY"
        if sparse and context.get("allow_sparse_diagnostic") is not True:
            return False, "sparse action stratum is diagnostic only"
        unseen_scenario = scenario not in group["scenarios"]
        if unseen_scenario and context.get("allow_scenario_extrapolation") is not True:
            return False, "scenario unobserved in action stratum"
        if list(vector) not in group["ready_vectors"]:
            return False, "ready vector outside observed stratum"
        low, high = np.asarray(group["feature_min"]), np.asarray(group["feature_max"])
        if low.shape != x.shape or high.shape != x.shape or np.any(x < low - 1e-9) or np.any(x > high + 1e-9):
            return False, "feature outside observed marginal support"
        if "completion_p95_ms" not in group["models"]:
            return False, "completion p95 model or uncertainty unavailable in stratum"
        if unseen_scenario:
            return True, ("SPARSE_DIAGNOSTIC; " if sparse else "") + "DEVELOPMENT_EXTRAPOLATION: scenario unobserved; marginal bounds only"
        if sparse:
            return True, "SPARSE_DIAGNOSTIC: action stratum unsupported; marginal bounds only"
        return True, "within observed marginal bounds; joint support and causal validity not established"

    @staticmethod
    def _predict_one(model, x):
        mean = np.asarray(model["feature_mean"], dtype=float)
        scale = np.asarray(model["feature_scale"], dtype=float)
        coef = np.asarray(model["coefficients"], dtype=float)
        cov = np.asarray(model["parameter_covariance"], dtype=float)
        if (mean.shape != x.shape or scale.shape != x.shape or np.any(scale <= 0)
                or coef.shape != (len(x) + 1,) or cov.shape != (len(x) + 1, len(x) + 1)
                or not all(np.isfinite(v).all() for v in (mean, scale, coef, cov))):
            raise ValueError("malformed fitted parameters")
        z = np.r_[1.0, (x - mean) / scale]
        linear = float(z @ coef)
        if not math.isfinite(linear):
            raise ValueError("numerically unstable model prediction")
        param_var = float(z @ cov @ z)
        if param_var < -1e-8 or not math.isfinite(param_var):
            raise ValueError("invalid parameter uncertainty")
        parameter_std = math.sqrt(max(0.0, param_var))
        noise_std = float(model["observation_noise_std"])
        if not math.isfinite(noise_std) or noise_std < 0:
            raise ValueError("invalid observation noise")
        spread = 1.645 * math.hypot(parameter_std, noise_std)
        if model["transform"] == "log1p":
            def inverse(v):
                if v > 700:
                    raise ValueError("numerically unstable model prediction")
                return max(0.0, math.expm1(v))
        elif model["transform"] == "logit":
            def inverse(v):
                return 1.0 / (1.0 + math.exp(-v)) if v >= 0 else math.exp(v) / (1.0 + math.exp(v))
        else:
            raise ValueError("unknown target transform")
        return ({"lower": inverse(linear - spread), "point": inverse(linear),
                 "upper": inverse(linear + spread)},
                {"parameter_std_transformed": parameter_std,
                 "observation_noise_std_transformed": noise_std})

    def predict(self, context):
        ok, reason = self.support(context)
        if not ok:
            raise ValueError(f"unsupported prediction: {reason}")
        key, _, x, _ = self._context(context)
        models = self.artifact["strata"][key]["models"]
        p95, p95_unc = self._predict_one(models["completion_p95_ms"], x)
        uncertainty = {"client_p95_ms": p95_unc}
        error = None
        if "error_fraction" in models:
            error, uncertainty["client_error_fraction"] = self._predict_one(models["error_fraction"], x)
        slo = None
        if "slo_500ms_start_fraction" in models:
            slo, uncertainty["slo_violation_fraction"] = self._predict_one(models["slo_500ms_start_fraction"], x)
        cpu = {}
        for service in SERVICES:
            name = "cpu_" + service
            if name in models:
                interval, uncertainty[name] = self._predict_one(models[name], x)
                cpu[service] = interval["point"]
        return {
            "client_p95_ms": p95, "client_error_fraction": error,
            "slo_violation_fraction": slo, "service_cpu_cores": cpu,
            "measurement_population": "completion-cohort client p95; start-cohort errors and 500ms SLO",
            "uncertainty": uncertainty, "support": reason,
        }
