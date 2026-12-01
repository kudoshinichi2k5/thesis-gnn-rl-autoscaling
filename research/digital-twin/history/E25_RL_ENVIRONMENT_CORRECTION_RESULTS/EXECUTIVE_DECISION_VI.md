# E25 — Quyết định

**NO-GO để promote observation mới hoặc chạy PPO fresh.** Giữ nguyên environment E20 trong giai đoạn hiện tại.

Fixture supervisor được tái lập PASS: hai trạng thái có toàn bộ input quan sát/mask giống nhau nhưng backlog 48.583 và 1770.729; HOLD có return -0.004407 và -5.358062. Đây là phản ví dụ cấu trúc đủ mạnh để bác bỏ giả định Markov/sufficient observation của 225D hiện tại, nhưng không cho biết tần suất trong workload native.

Inventory native có 160 dòng tóm tắt trên 4 họ workload, 9 capacity scenarios và 2 initial modes. Payload hiện có planned-count summaries/hash, không có replayable request-start/completion/inflight rows; vì vậy không được giả lập native counterfactual hay chọn feature theo return.

Candidate bảo thủ chỉ là identity 225D, không thêm latent backlog, future arrivals, scenario ID hoặc optimal labels. Candidate không được promote vì chưa có congestion signal nhân quả và nhất quán train/serve.
