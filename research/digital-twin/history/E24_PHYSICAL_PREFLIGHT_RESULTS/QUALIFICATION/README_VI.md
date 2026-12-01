# Qualification Q01 — chuẩn bị, chưa chạy

Arm duy nhất được phép xem xét sau preflight: NHPP, seed `220100`, multiplier `0.5`, frontend=1, currencyservice=1, duration 900 s, measurement `[start+300,start+900)`, arrival-stop `start+900`, drain 120 s. Trace phải được bind bằng file SHA256 sau finalize; planned event hash giữ riêng.

Manifest đăng ký gốc có 32 arm, nhưng E24 không authorize các arm còn lại. Authorization template phải có `permitted_arm_ids` chỉ chứa Q01, `approved=false`, `allow_workload=false`, `allow_rollback=false` cho đến khi supervisor/operator review. Không có finalized manifest vì snapshot thesis chưa thu được.

Acceptance trước mutation: đúng context/server/namespace UID; HPA/controller cạnh tranh không có; all eleven deployments/Pod UIDs/resources/selectors/probes/placement ổn định; node allocatable và physical admission PASS; workload host/POSIX/endpoint/Prometheus clocks/metrics freshness PASS; baseline restore journal sẵn sàng. Bất kỳ thiếu hoặc stale nào đều STOP.
