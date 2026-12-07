import json
from decimal import Decimal

from scripts.report_canary_costs import report


def write_run(path, reconciled=True):
    stage = {
        "weight": 25, "start_ms": 1, "end_ms": 3_600_001,
        "sent": 4, "bedrock_calls": 2, "cost_records": 1,
        "gates": {"log_and_token_reconciliation": reconciled},
    }
    records = {
        "gateway": [
            {"Version": "v1", "RequestCount": 1, "StatusCode": 200},
            {"Version": "v1", "RequestCount": 1, "StatusCode": 422},
            {"Version": "v2", "RequestCount": 1, "StatusCode": 200},
            {"Version": "v2", "RequestCount": 1, "StatusCode": 503},
        ],
        "tokens": [
            {"Version": "v2", "BedrockCalls": 1, "InputTokens": 10, "OutputTokens": 2},
            {"Version": "v2", "BedrockCalls": 1, "InputTokens": 20, "OutputTokens": 5},
        ],
        "costs": [{"Version": "v2", "ModelCostUSD": .004}],
    }
    (path / "summary.json").write_text(json.dumps({"stages": [stage]}), encoding="utf-8")
    (path / "stage-25-metrics.json").write_text(json.dumps(records), encoding="utf-8")


def test_allocates_compute_shared_infrastructure_and_controller(tmp_path):
    write_run(tmp_path)
    data = report(tmp_path, Decimal(".04"), Decimal(".005"), Decimal(".01"), Decimal(3600))
    v1, v2 = data["versions"]["v1"], data["versions"]["v2"]
    assert data["estimated_app_compute_usd"] == Decimal(".030")
    assert data["estimated_controller_compute_usd"] == Decimal(".0125")
    assert data["records_reconciled"]
    assert v1["estimated_compute_allocation_usd"] == Decimal(".0075")
    assert v2["estimated_compute_allocation_usd"] == Decimal(".015")
    assert v1["estimated_gateway_allocation_usd"] == v2["estimated_gateway_allocation_usd"] == Decimal(".00375")
    assert v1["allocated_other_shared_infrastructure_usd"] == Decimal(".005")
    assert v2["estimated_controller_allocation_usd"] == Decimal(".00625")
    assert v1["total_attributable_estimate_usd"] == Decimal(".0225")
    assert v2["total_attributable_estimate_usd"] == Decimal(".034")
    assert v2["known_subtotal_per_routed_usd"] == Decimal(".017")
    assert v2["known_subtotal_per_successful_usd"] == Decimal(".034")
    assert (v2["routed"], v2["successful"], v2["bedrock_calls"]) == (2, 1, 2)
    assert (v2["input_tokens"], v2["output_tokens"]) == (30, 7)
    assert v1["estimated_inference_usd"] == Decimal(0)
    assert v2["independently_billed_compute_usd"] is None


def test_unknown_shared_charges_leave_full_total_unknown(tmp_path):
    write_run(tmp_path)
    data = report(tmp_path, Decimal(".04"), Decimal(".005"), controller_seconds=0)
    v1 = data["versions"]["v1"]
    assert v1["total_attributable_estimate_usd"] is None
    assert v1["known_estimated_subtotal_usd"] == Decimal(".01125")
    assert data["estimated_controller_compute_usd"] == 0


def test_incomplete_logs_leave_full_cost_unknown(tmp_path):
    write_run(tmp_path, reconciled=False)
    data = report(tmp_path, Decimal(".04"), Decimal(".005"), shared_usd=0, controller_seconds=0)
    assert not data["records_reconciled"]
    assert all(version["total_attributable_estimate_usd"] is None for version in data["versions"].values())
