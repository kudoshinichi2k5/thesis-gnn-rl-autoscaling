# Next fresh PPO specification

Chưa được phép chạy PPO. Điều kiện mở lại: (1) native causal telemetry có timestamp/session semantics và train/serve availability; (2) matched alias/conflict/regret screening trên 4 workload × 9 capacity scenarios × 2 initial modes; (3) không dùng backlog thật, future arrivals, scenario ID hoặc optimal labels; (4) reward, stability gates, Discrete(21), masks và balanced reset giữ nguyên; (5) regression và provenance hashes PASS.

Nếu các điều kiện này không đạt, dùng nguyên observation 225D E20 và ghi rõ hypothesis unresolved.
