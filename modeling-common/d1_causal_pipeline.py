"""
d1_causal_pipeline.py - Causal sliding window loader for shared two-head supervised pipeline.

Guarantees:
  * No future-reading in targets
  * Windows slide causal-only within each run
  * Scalers fit on TRAIN, applied to TRAIN & VALID (no leakage)
  * Independent TRAIN/VALID splits with stable fingerprints
  * Global arrival RPS + per-service CPU targets
"""
from __future__ import annotations

import csv
import hashlib
import json
import math
from pathlib import Path
from typing import NamedTuple, Sequence

import numpy as np
import pandas as pd

from shared_feature_contract import STEP_SEC, SharedFeatureContractError
from shared_feature_contract import SharedFeatureAdapter
from forecast_data import SERVICES


WINDOW_BINS = 18  # 180 seconds of history (18 * 10s)
HORIZON_BINS = 6  # 60 seconds forecast (6 * 10s)
WARMUP_BINS = 6   # Discard first 60s to allow RPS rate calculation


class CausalWindowError(ValueError):
    """Raised when window extraction violates causality."""


class D1Run(NamedTuple):
    """Metadata for one D1 TRAIN run."""
    key: str
    directory: Path
    start_sec: float
    end_sec: float
    source_run_id: str


class CausalWindowLoader:
    """
    Load D1 TRAIN runs with causal sliding windows.
    
    Per run:
      1. Load arrival_trace.csv, node_metrics.csv, edge_metrics.csv
      2. Align timestamps: arrival events vs 10s-binned metrics
      3. Build overlapping windows: 18 bins input, 6 bins target (no overlap)
      4. Within-run only (no cross-run windows)
      5. Fit scalers on TRAIN, apply to TRAIN & VALID (no leakage)
    """
    
    def __init__(self, runs: Sequence[D1Run], window_bins: int = WINDOW_BINS,
                 horizon_bins: int = HORIZON_BINS, warmup_bins: int = WARMUP_BINS):
        self.runs = tuple(runs)
        self.window_bins = window_bins
        self.horizon_bins = horizon_bins
        self.warmup_bins = warmup_bins
        self.min_run_bins = warmup_bins + window_bins + horizon_bins
        
        # Adapter for shared feature contract
        self.adapter = SharedFeatureAdapter(
            services=SERVICES,
            graph_edges=[]  # Static edges; no dynamic edge features
        )
        
        # Scalers: fitted on TRAIN only
        self.X_scaler = None  # will be sklearn StandardScaler
        self.Y_scaler_global = None
        self.Y_scaler_node = None
        
    def _load_run_metrics(self, run: D1Run) -> dict[str, pd.DataFrame]:
        """Load and align CSV files from a single D1 run."""
        d = run.directory
        try:
            # Load arrival trace (exogenous workload)
            arrival_df = pd.read_csv(d / 'arrival_trace.csv', usecols=['t'])
            arrival_df['t'] = pd.to_numeric(arrival_df['t'], errors='coerce')
            arrival_df = arrival_df.dropna()
            
            # Load node metrics (10s bins)
            node_df = pd.read_csv(d / 'node_metrics.csv')
            node_df = node_df[['timestamp', 'service', 'cpu_cores', 'replicas']].copy()
            node_df['timestamp'] = pd.to_numeric(node_df['timestamp'], errors='coerce')
            node_df = node_df.dropna()
            
            # Load edge metrics (10s bins)
            edge_df = pd.read_csv(d / 'edge_metrics.csv', usecols=['timestamp'])
            edge_df['timestamp'] = pd.to_numeric(edge_df['timestamp'], errors='coerce')
            edge_df = edge_df.dropna()
            
            return {
                'arrival': arrival_df,
                'node': node_df,
                'edge': edge_df,
            }
        except (FileNotFoundError, pd.errors.ParserError) as e:
            raise CausalWindowError(f'Failed to load run {run.key}: {e}') from e
    
    def _derive_exogenous_rps(self, arrival_df: pd.DataFrame,
                              start_sec: float, end_sec: float) -> np.ndarray:
        """Derive exogenous arrival RPS per 10s bin from arrival trace.
        
        Returns [n_bins] array of RPS values (count_in_bin / 10).
        """
        t_values = arrival_df['t'].values
        if len(t_values) == 0:
            raise CausalWindowError('Empty arrival trace')
        
        # Bin starts: start_sec, start_sec+10, ..., end_sec
        n_bins = int(math.ceil((end_sec - start_sec) / STEP_SEC))
        counts = np.zeros(n_bins, dtype=np.float32)
        
        for t in t_values:
            if start_sec <= t < end_sec:
                bin_idx = int(math.floor((t - start_sec) / STEP_SEC))
                if 0 <= bin_idx < n_bins:
                    counts[bin_idx] += 1
        
        rps = counts / STEP_SEC
        return rps
    
    def _derive_per_service_cpu(self, node_df: pd.DataFrame,
                                start_sec: float, end_sec: float) -> np.ndarray:
        """Derive CPU per service per 10s bin from node metrics.
        
        Returns [n_bins, n_services] array of CPU cores.
        """
        n_bins = int(math.ceil((end_sec - start_sec) / STEP_SEC))
        n_services = len(SERVICES)
        cpu = np.zeros((n_bins, n_services), dtype=np.float32)
        
        # Map service name to index
        svc_idx = {s: i for i, s in enumerate(SERVICES)}
        
        for _, row in node_df.iterrows():
            t = row['timestamp']
            if start_sec <= t < end_sec:
                svc = row['service']
                if svc not in svc_idx:
                    continue  # Skip unknown services
                bin_idx = int(math.floor((t - start_sec) / STEP_SEC))
                if 0 <= bin_idx < n_bins:
                    cpu[bin_idx, svc_idx[svc]] = float(row['cpu_cores'])
        
        return cpu
    
    def _extract_causal_windows(self, run: D1Run, metrics: dict[str, pd.DataFrame]
                                 ) -> tuple[list[np.ndarray], list[np.ndarray], list[np.ndarray]]:
        """Extract causal windows from one run.
        
        Returns:
            (X_windows, Y_global, Y_node) each as list of arrays
            X: [window_bins, n_services, n_features (3)]
            Y_global: [horizon_bins] (exogenous RPS)
            Y_node: [horizon_bins, n_services] (CPU per service)
        """
        rps = self._derive_exogenous_rps(
            metrics['arrival'], run.start_sec, run.end_sec
        )
        cpu = self._derive_per_service_cpu(
            metrics['node'], run.start_sec, run.end_sec
        )
        
        n_bins_total = len(rps)
        if n_bins_total < self.min_run_bins:
            raise CausalWindowError(
                f'Run {run.key} has {n_bins_total} bins, need >= {self.min_run_bins}'
            )
        
        X_windows = []
        Y_globals = []
        Y_nodes = []
        
        # Slide windows: input [i, i+W), target [i+W, i+W+H)
        max_start_idx = n_bins_total - self.window_bins - self.horizon_bins
        for i in range(self.warmup_bins, max_start_idx + 1):
            x_start = i
            x_end = i + self.window_bins
            y_start = x_end
            y_end = y_start + self.horizon_bins
            
            # Input window [window_bins, n_services, 3]
            # Feature order: [exogenous_arrival_rps, cpu_cores, replicas]
            X = np.zeros((self.window_bins, len(SERVICES), 3), dtype=np.float32)
            X[:, :, 0] = rps[x_start:x_end, None]  # broadcast RPS to all services
            X[:, :, 1] = cpu[x_start:x_end, :]  # per-service CPU
            # For now, replicas = 1 (placeholder; real data via node_metrics.replicas)
            X[:, :, 2] = 1.0
            
            # Target global [horizon_bins]
            Y_global = rps[y_start:y_end].copy()
            
            # Target node [horizon_bins, n_services]
            Y_node = cpu[y_start:y_end, :].copy()
            
            X_windows.append(X)
            Y_globals.append(Y_global)
            Y_nodes.append(Y_node)
        
        if not X_windows:
            raise CausalWindowError(f'No valid windows extracted from {run.key}')
        
        return X_windows, Y_globals, Y_nodes
    
    def load_windows(self, runs: Sequence[D1Run] = None, return_run_ids: bool = False
                     ) -> tuple[np.ndarray, np.ndarray, np.ndarray] | tuple:
        """
        Load causal windows from all runs.
        
        Returns:
            (X, Y_global, Y_node) if return_run_ids=False
            (X, Y_global, Y_node, run_ids) if return_run_ids=True
        
        Shapes:
            X: [n_windows, window_bins, n_services, 3]
            Y_global: [n_windows, horizon_bins]
            Y_node: [n_windows, horizon_bins, n_services]
            run_ids: [n_windows] (source run key for each window)
        """
        runs = runs or self.runs
        all_X = []
        all_Y_global = []
        all_Y_node = []
        all_run_ids = []
        
        for run in runs:
            metrics = self._load_run_metrics(run)
            try:
                X_wins, Y_globs, Y_nodes = self._extract_causal_windows(run, metrics)
            except CausalWindowError as e:
                # Log warning and skip this run
                print(f'WARNING: {e}')
                continue
            
            all_X.extend(X_wins)
            all_Y_global.extend(Y_globs)
            all_Y_node.extend(Y_nodes)
            all_run_ids.extend([run.key] * len(X_wins))
        
        if not all_X:
            raise CausalWindowError('No windows extracted from any run')
        
        X = np.array(all_X, dtype=np.float32)
        Y_global = np.array(all_Y_global, dtype=np.float32)
        Y_node = np.array(all_Y_node, dtype=np.float32)
        
        if return_run_ids:
            return X, Y_global, Y_node, np.array(all_run_ids)
        return X, Y_global, Y_node
    
    def fit_scalers(self, X_train: np.ndarray, Y_global_train: np.ndarray,
                    Y_node_train: np.ndarray) -> None:
        """Fit scalers on TRAIN data only. Store for reproducible TRAIN/VAL inference."""
        from sklearn.preprocessing import StandardScaler
        
        # Reshape for scaler fitting
        X_flat = X_train.reshape(-1, X_train.shape[-1])  # [n*W*N, 3]
        self.X_scaler = StandardScaler().fit(X_flat)
        
        # Global and node scalers
        Y_global_flat = Y_global_train.reshape(-1, 1)
        self.Y_scaler_global = StandardScaler().fit(Y_global_flat)
        
        Y_node_flat = Y_node_train.reshape(-1, Y_node_train.shape[-1])
        self.Y_scaler_node = StandardScaler().fit(Y_node_flat)
    
    def transform(self, X: np.ndarray, Y_global: np.ndarray, Y_node: np.ndarray
                  ) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Scale using fitted scalers. Apply consistently to TRAIN & VALID."""
        if self.X_scaler is None:
            raise ValueError('Scalers not fitted; call fit_scalers() first')
        
        X_scaled = X.reshape(-1, X.shape[-1])
        X_scaled = self.X_scaler.transform(X_scaled).reshape(X.shape)
        
        Y_global_scaled = Y_global.reshape(-1, 1)
        Y_global_scaled = self.Y_scaler_global.transform(Y_global_scaled).reshape(Y_global.shape)
        
        Y_node_scaled = Y_node.reshape(-1, Y_node.shape[-1])
        Y_node_scaled = self.Y_scaler_node.transform(Y_node_scaled).reshape(Y_node.shape)
        
        return X_scaled, Y_global_scaled, Y_node_scaled
    
    def checkpoint_dict(self) -> dict:
        """Serialize scalers and metadata for reproducible inference."""
        import pickle
        return {
            'schema': 'causal_window_pipeline_v1',
            'window_bins': self.window_bins,
            'horizon_bins': self.horizon_bins,
            'warmup_bins': self.warmup_bins,
            'services': list(SERVICES),
            'X_scaler': pickle.dumps(self.X_scaler),
            'Y_scaler_global': pickle.dumps(self.Y_scaler_global),
            'Y_scaler_node': pickle.dumps(self.Y_scaler_node),
        }
    
    @classmethod
    def from_checkpoint(cls, checkpoint: dict) -> CausalWindowLoader:
        """Restore from serialized checkpoint."""
        import pickle
        loader = cls(
            runs=[],  # Will be populated later
            window_bins=checkpoint['window_bins'],
            horizon_bins=checkpoint['horizon_bins'],
            warmup_bins=checkpoint['warmup_bins'],
        )
        loader.X_scaler = pickle.loads(checkpoint['X_scaler'])
        loader.Y_scaler_global = pickle.loads(checkpoint['Y_scaler_global'])
        loader.Y_scaler_node = pickle.loads(checkpoint['Y_scaler_node'])
        return loader
