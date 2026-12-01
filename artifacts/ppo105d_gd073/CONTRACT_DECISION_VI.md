# GD073 — Quyết định contract

## Option A: giữ contract Jaeger cũ

Không chọn. D1 TRAIN cho thấy service/edge coverage không đầy đủ; `redis-cart` và edge `cartservice -> redis-cart` không có server-span rows. Existing stage simulator không cung cấp dynamic caller/callee identity, sampler/RPC model, hay action-conditioned memory/network/latency model. Không có cơ sở để nhân tỷ lệ sampling hoặc suy edge từ static topology.

## Option B: contract observable/modeled mới

Chọn Option B ở mức software contract: giữ đúng 11 node, 10 scalable services, 15 graph edges và 10+3 tensor order; thêm provenance, masks, source identity, causal 10-second bins và trạng thái out-of-support. Contract không tuyên bố rằng mọi channel đã scientific-ready. Checkpoint v2 phải là checkpoint mới sau khi tensor TRAIN/VALID được xác minh; checkpoint cũ không được reuse.

## Giới hạn còn lại

Tên contract mới không tự giải quyết scientific parity. Các blocker vẫn là dynamic edge identity, redis unobservability, simulator memory/network response và VALID action evidence. Vì vậy quyết định cuối vẫn `NO_GO_FOR_PPO_105D` cho đến khi các acceptance criteria trong Feature Contract v2 đạt.
