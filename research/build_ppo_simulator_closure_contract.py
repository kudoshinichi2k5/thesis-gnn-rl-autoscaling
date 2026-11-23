#!/usr/bin/env python3
"""Generate a field-level closure map from the live PPO observation contract."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "modeling-common"))

from control_oriented_simulator import (  # noqa: E402
    CONTROLLED_SERVICES,
    SERVICE_EDGES,
)
from twin_observation import policy_observation_contract  # noqa: E402


EDGE_FEATURES = ("call_rate", "call_ratio", "edge_latency_p95_ms")


def build_contract() -> dict:
    observation = policy_observation_contract(
        CONTROLLED_SERVICES, SERVICE_EDGES, EDGE_FEATURES
    )
    if observation["dimension"] != 100:
        raise ValueError("the existing PPO observation is no longer 100 dimensions")

    fields = []
    for source_field in observation["fields"]:
        name = source_field["name"]
        if name.startswith("current."):
            field_name = name.rsplit(".", 1)[-1]
            if field_name in ("ready", "pending"):
                status = "SIMULATED_LIFECYCLE"
                source = (
                    "ControlOrientedSimulator.state: READY; pending chỉ ánh xạ "
                    "replica đang khởi động, chưa mô phỏng đầy đủ Kubernetes Pending"
                )
            elif field_name == "rps":
                status = "CONDITIONAL_EXOGENOUS_INPUT"
                source = (
                    "workload.service_rates_rps[service] chỉ dùng khi rate_unit "
                    "tương thích; simulator không suy ra service traffic từ frontend operation"
                )
            elif field_name == "cooldown":
                status = "SIMULATED_CONFIGURED_COOLDOWN"
                source = (
                    "action_history.cooldown_ticks; 10 giây/tick; phải cấu hình "
                    "cooldown_ticks=6 để khớp PPO, mặc định 0 giữ hành vi cũ"
                )
            else:
                status = "UNSUPPORTED_COUNTERFACTUAL"
                source = (
                    "ControlOrientedSimulator không tạo field này; có thể phát lại "
                    "telemetry factual nhưng đó không phải outcome theo action"
                )
        elif name.startswith("forecast."):
            target = name.split(".")[-1]
            status = (
                "EXTERNAL_MODEL_INFERENCE_ONLY"
                if target == "rps_in"
                else "EXTERNAL_INFERENCE_POPULATION_MAPPING_UNVERIFIED"
            )
            source = (
                "Output GAT-GRU đóng băng qua serving bridge; simulator không tạo "
                "field này và không dùng forecast để chuyển trạng thái"
            )
        else:
            status = "UNSUPPORTED_DYNAMIC_GRAPH_TELEMETRY"
            source = (
                "Chỉ có định danh cạnh tĩnh; simulator không tạo edge call rate, "
                "ratio hoặc latency biến thiên theo thời gian"
            )
        localized = dict(source_field)
        if name.startswith("current."):
            field_name = name.rsplit(".", 1)[-1]
            localized["source"] = {
                "rps": "Rate service được cung cấp từ workload; không suy ra từ frontend operation",
                "cpu": "CPU service theo định nghĩa observation PPO hiện có",
                "mem_mib": "Bộ nhớ service theo định nghĩa observation PPO hiện có",
                "p95": "P95 span theo định nghĩa observation PPO hiện có",
                "ready": "Số replica READY",
                "pending": "Số replica đang chờ khởi động",
                "cooldown": "Số tick cooldown còn lại",
            }[field_name]
        elif name.startswith("forecast."):
            localized["source"] = (
                "Forecast " + name.split(".")[-1] + " từ checkpoint GAT-GRU đóng băng"
            )
        else:
            localized["source"] = "Telemetry động trên cạnh dịch vụ theo feature order của checkpoint"
        localized["runtime_parity"] = (
            "Cần adapter runtime tường minh, khớp đơn vị, thứ tự, sampling và freshness"
        )
        fields.append({
            **localized,
            "simulator_status": status,
            "simulator_source": source,
            "future_measured_telemetry_required": status.startswith("EXTERNAL_"),
        })

    reward_fields = [
        {
            "name": "frontend_p95_ms",
            "status": "UNSUPPORTED_COUNTERFACTUAL",
            "source": "simulator.performance.client_operation_p95_ms hiện là None",
        },
        {
            "name": "frontend_error_rate",
            "status": "UNSUPPORTED_COUNTERFACTUAL",
            "source": "simulator.performance.error_rate hiện là None",
        },
        {
            "name": "ready_replicas",
            "status": "SIMULATED_LIFECYCLE",
            "source": "state.ready theo service tại từng bước simulator",
        },
        {
            "name": "action_result.changes",
            "status": "SIMULATED_ACTION_ACCOUNTING",
            "source": "action_result.changes đếm số service đã áp dụng",
        },
        {
            "name": "action_result.reversals",
            "status": "SIMULATED_APPLIED_ACTION_HISTORY",
            "source": "action_result.reversals đếm đảo chiều action được áp dụng; downscale hiện bị block do thiếu drain",
        },
        {
            "name": "action_result.blocked",
            "status": "SIMULATED_ATOMIC_BLOCK_ACCOUNTING",
            "source": "action_result.blocked đếm mọi chiều nonzero bị từ chối trong action atomic",
        },
        {
            "name": "anomaly_score",
            "status": "UNSUPPORTED_RUNTIME_SIGNAL",
            "source": "Không được simulator lifecycle/resource tạo",
        },
        {
            "name": "slo_ms",
            "status": "CONFIGURATION_ONLY",
            "source": "Cấu hình môi trường tường minh; phải khớp client SLO contract",
        },
        {
            "name": "reward_sla",
            "status": "CONFIGURATION_ONLY",
            "source": "Cấu hình reward tường minh",
        },
        {
            "name": "reward_error",
            "status": "CONFIGURATION_ONLY",
            "source": "Cấu hình reward tường minh; error outcome chưa được hỗ trợ",
        },
        {
            "name": "reward_pods",
            "status": "CONFIGURATION_ONLY",
            "source": "Cấu hình reward tường minh",
        },
        {
            "name": "reward_scale",
            "status": "CONFIGURATION_ONLY",
            "source": "Cấu hình reward tường minh; số lần thay đổi cần adapter",
        },
        {
            "name": "reward_reversal",
            "status": "CONFIGURATION_ONLY",
            "source": "Trọng số reversal; action_result chỉ đếm action được áp dụng",
        },
        {
            "name": "reward_blocked",
            "status": "CONFIGURATION_ONLY",
            "source": "Trọng số block; số block theo action atomic phải được đánh giá tương thích PPO",
        },
        {
            "name": "total_replicas",
            "status": "SIMULATED_READY_COUNT",
            "source": "Tổng replica READY; khác số Pod vật lý khi đang chuyển trạng thái",
        },
        {
            "name": "max_total_app_pods",
            "status": "CONFIGURATION_ONLY_BUDGET_BASIS_UNVERIFIED",
            "source": "Cấu hình reward; cần xác minh Redis có được tính trước khi diễn giải saturation",
        },
        {
            "name": "saturation_limit_pct",
            "status": "CONFIGURATION_ONLY",
            "source": "Cấu hình reward tường minh",
        },
        {
            "name": "lambda_uncertainty",
            "status": "CONFIGURATION_ONLY_BUT_SIGNAL_UNSUPPORTED",
            "source": "Đã cấu hình trọng số; anomaly_score chưa có trong phản thực",
        },
        {
            "name": "lof_anomaly_threshold",
            "status": "CONFIGURATION_ONLY_BUT_SIGNAL_UNSUPPORTED",
            "source": "Đã cấu hình threshold; simulator không tạo LOF score tương ứng",
        },
    ]
    return {
        "schema": "ppo-simulator-closure-contract-v1",
        "status": "DESIGN_ONLY_NOT_AUTHORIZED_FOR_POLICY_TRAINING",
        "observation": {
            "schema": observation["schema"],
            "dimension": observation["dimension"],
            "block_dimensions": observation["block_dimensions"],
            "normalization": "Observation thô; chỉ áp dụng thống kê VecNormalize PPO đã đóng băng",
            "fields": fields,
            "field_count": len(fields),
        },
        "reward": {
            "function": "compute_twin_reward",
            "fields": reward_fields,
            "derived_terms": [
                {
                    "name": "SLA quadratic penalty",
                    "status": "UNSUPPORTED_COUNTERFACTUAL",
                    "source": "Cần frontend client/server p95 khớp estimand dự kiến",
                },
                {
                    "name": "error penalty",
                    "status": "UNSUPPORTED_COUNTERFACTUAL",
                    "source": "Cần error outcome có điều kiện theo action",
                },
                {
                    "name": "Pod and action penalties",
                    "status": "PARTIAL",
                    "source": "Có READY count và action bounded; semantics physical transition/reversal chưa khớp đầy đủ",
                },
                {
                    "name": "thrashing penalty",
                    "status": "PARTIAL",
                    "source": "Dùng tổng READY, không phải tổng Pod vật lý READY+starting+terminating",
                },
                {
                    "name": "epistemic penalty",
                    "status": "UNSUPPORTED_COUNTERFACTUAL",
                    "source": "Cần anomaly/uncertainty signal tương đương runtime",
                },
            ],
        },
        "available_without_future_measurements": [
            "Định danh graph service tĩnh",
            "Giá trị workload ngoại sinh được cung cấp",
            "Inventory desired/ready/starting/terminating được mô phỏng",
            "Số Pod vật lý và resource ledger request/limit",
            "Trạng thái accept/block action xác định",
        ],
        "not_available_from_current_simulator": [
            "Client p95, server p95 hoặc error có điều kiện theo action",
            "CPU consumption hoặc throttling phản thực",
            "Memory động và telemetry từng cạnh",
            "Drain traffic và hoàn tất request khi scale-down",
            "LOF/anomaly score tương đương online",
            "Downscale và reversal được áp dụng khi thiếu bằng chứng drain",
            "Rollout action tự trị đã được xác thực",
        ],
        "use_boundaries": {
            "factual_replay": "Chỉ hỗ trợ phát lại observation đã ghi nhận",
            "conditional_rollout": "Chỉ hạch toán lifecycle/resource; không có performance response",
            "autonomous_action_rollout": "Chưa hỗ trợ hoặc cấp quyền",
            "physical_budget": 17,
            "historical_budget_violations": "Giữ làm bằng chứng lịch sử; từ chối như trạng thái/action khả thi trong simulator",
            "PPO_training": False,
            "sealed_TEST_opened": False,
        },
        "required_before_policy_training_or_live_evaluation": [
            "Xác thực phản hồi client latency/error phản thực theo population factual ghép cặp",
            "Xác minh ánh xạ CPU forecast/container population theo HPA ContainerResource server",
            "Ánh xạ nguồn và freshness runtime cho từng observation field",
            "Cung cấp reward term không dùng telemetry tương lai hoặc outcome tổng hợp không được hỗ trợ",
            "Artifact policy đã huấn luyện và VecNormalize đóng băng cho reactive/predictive arm",
            "Dùng chung admission ledger cứng 17 Pod vật lý, gồm Pod starting và terminating",
        ],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT / "research" / "ppo_simulator_closure_contract_v1.json",
    )
    args = parser.parse_args(argv)
    contract = build_contract()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(contract, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(json.dumps({
        "output": str(args.output.resolve()),
        "schema": contract["schema"],
        "observation_dimension": contract["observation"]["dimension"],
        "field_count": contract["observation"]["field_count"],
        "PPO_training": False,
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
