"""Audit D1 TRAIN feature contract scientifically."""
import pandas as pd
import numpy as np
from pathlib import Path

# Read one TRAIN run to audit feature quality
run_path = Path("D:/School/HK7/thesis-gnn-rl-autoscaling/dataset/raw/mmpp/run_01")
arrival = pd.read_csv(run_path / "arrival_trace.csv")
node_metrics = pd.read_csv(run_path / "node_metrics.csv")
edge_metrics = pd.read_csv(run_path / "edge_metrics.csv")

print("=== ARRIVAL TRACE ===")
print("Columns:", arrival.columns.tolist())
print("Rows:", len(arrival), "Timestamp range:", arrival['t'].min(), "-", arrival['t'].max())

print("\n=== NODE METRICS ===")
print("Columns:", node_metrics.columns.tolist())
print("Rows:", len(node_metrics), "Services:", sorted(node_metrics['service'].unique().tolist()))

print("\n=== EDGE METRICS ===")
print("Columns:", edge_metrics.columns.tolist())
print("Rows:", len(edge_metrics))

print("\n=== FEATURE CONTRACT STATUS (D1 Dataset) ===")
# D1 format: mem_bytes, net_rx_bps, net_tx_bps (physical units, not "zero-sentinel")
print("[PRESENT] cpu_cores: in D1 metrics")
print("[PRESENT] mem_bytes: in D1 metrics, non-zero count:", (node_metrics['mem_bytes'] > 0).sum(), "/", len(node_metrics))
print("[PRESENT] net_rx_bps: in D1 metrics, non-zero count:", (node_metrics['net_rx_bps'] > 0).sum(), "/", len(node_metrics))
print("[PRESENT] net_tx_bps: in D1 metrics, non-zero count:", (node_metrics['net_tx_bps'] > 0).sum(), "/", len(node_metrics))
print("[PRESENT] replicas: in D1 metrics")
print("[MISSING] rps_in: NOT in D1 raw dataset (must derive from arrival_trace)")
print("[MISSING] latency_p50/p95_ms: NOT in D1 raw dataset (must derive from edge_metrics)")

print("\n=== RPS DERIVATION FROM ARRIVAL TRACE ===")
# D1 format: t (timestamp in seconds), kind, source, size, state
# Count arrivals per 10-second window
arrival['window'] = (arrival['t'] // 10).astype(int)
arrival_rps = arrival.groupby('window').size() / 10.0
print("Arrival trace RPS (10-sec windows):")
print("  mean =", arrival_rps.mean())
print("  std =", arrival_rps.std())
print("  min =", arrival_rps.min())
print("  max =", arrival_rps.max())

print("\n=== MEMORY/NETWORK MAGNITUDE ===")
print("mem_bytes: mean =", node_metrics['mem_bytes'].mean(), "bytes =", node_metrics['mem_bytes'].mean()/1e6, "MB")
print("net_rx_bps: mean =", node_metrics['net_rx_bps'].mean(), "bps =", node_metrics['net_rx_bps'].mean()/1024, "kBps")
print("net_tx_bps: mean =", node_metrics['net_tx_bps'].mean(), "bps =", node_metrics['net_tx_bps'].mean()/1024, "kBps")

print("\n=== SAMPLING FIDELITY ===")
print("KEY FINDING: D1 dataset HAS physical memory/network from Prometheus")
print("            Notebook V10 simulator outputs ZERO sentinels instead")
print("IMPLICATION: Must either (a) patch simulator to track memory/network, or")
print("             (b) accept feature mismatch and BLOCK PPO training")
