# Provenance dữ liệu

Gói này chỉ đưa vào metadata, evidence và các bản sao cần thiết để kiểm tra claims. Raw D0/D1/D2/D3 gốc vẫn ở repository canonical và không bị thay đổi. D1 TEST sealed không được sao chép vào handoff.

Population phải được ghi rõ khi diễn giải: client requests, workload arrivals, sampled Jaeger spans, Redis CLIENT spans, Istio/Envoy metrics và simulator stage events là các population khác nhau.
