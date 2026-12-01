# Phân tích Digital Twin

Kiến trúc được giữ tách thành physical dynamics, measurement/observation adapter, forecasting bridge và policy/action admission. `RequestQueueSimulator` là nguồn simulator được đóng gói; không giả định rằng tên version hoặc report lịch sử tự chứng minh fidelity.

Các invariant cần kiểm tra gồm reset/determinism, causal arrivals, lifecycle Ready/Available, shared capacity, rejected/projected/applied action và reward khi action bị reject. Dữ liệu D3 cho thấy API ACK và readiness là các mốc khác nhau; simulator không được thay thế chúng bằng một timestamp duy nhất.
