"""Build a USD cost report from saved canary stage evidence."""

import argparse
import json
from decimal import Decimal
from pathlib import Path


VERSIONS = ("v1", "v2")


def load_json(path):
    with path.open(encoding="utf-8-sig") as file:
        return json.load(file, parse_float=Decimal)


def report(directory, vcpu_hour, gib_hour, shared_usd=None, controller_seconds=None):
    summary = load_json(directory / "summary.json")
    stages = summary["stages"] if isinstance(summary, dict) else summary
    if not stages:
        raise ValueError("The run has no stage evidence")
    versions = {
        name: dict(routed=0, successful=0, bedrock_calls=0, input_tokens=0, output_tokens=0,
                   estimated_inference_usd=Decimal(0)) for name in VERSIONS
    }
    complete = True
    for stage in stages:
        records = load_json(directory / f'stage-{stage["weight"]}-metrics.json')
        for event in records["gateway"]:
            version = versions[event["Version"]]
            version["routed"] += event["RequestCount"]
            version["successful"] += int(event["StatusCode"] == 200)
        for event in records["tokens"]:
            version = versions[event["Version"]]
            version["bedrock_calls"] += event["BedrockCalls"]
            version["input_tokens"] += event["InputTokens"]
            version["output_tokens"] += event["OutputTokens"]
        for event in records["costs"]:
            versions[event["Version"]]["estimated_inference_usd"] += event["ModelCostUSD"]
        # Archived runs reported reconciliation under token_totals_match.
        reconciled = stage.get("gates", {}).get(
            "log_and_token_reconciliation", stage.get("token_totals_match", False),
        )
        complete &= (
            reconciled
            and len(records["gateway"]) == stage["sent"]
            and len(records["tokens"]) == stage.get("bedrock_calls")
            and len(records["costs"]) == stage.get("cost_records")
        )

    # The saved timestamps bound the experiment window, not the ECS task lifetime.
    span = max(stage["end_ms"] for stage in stages) - min(stage["start_ms"] for stage in stages)
    if span <= 0:
        raise ValueError("The run has an invalid observation window")
    app_compute = (vcpu_hour * Decimal(".5") + gib_hour * 2) * span / 3_600_000
    controller_compute = (
        (vcpu_hour * Decimal(".25") + gib_hour * Decimal(".5")) * controller_seconds / 3600
        if controller_seconds is not None else None
    )
    routed = sum(data["routed"] for data in versions.values())
    for name, cpu_share in zip(VERSIONS, (Decimal(".25"), Decimal(".50"))):
        data = versions[name]
        fraction = Decimal(data["routed"]) / routed if routed else Decimal(0)
        compute = app_compute * cpu_share
        gateway = app_compute * Decimal(".25") * fraction
        infrastructure = shared_usd * fraction if shared_usd is not None else None
        controller = controller_compute * fraction if controller_compute is not None else None
        subtotal = compute + gateway + data["estimated_inference_usd"] + (infrastructure or 0) + (controller or 0)
        data.update(
            independently_billed_compute_usd=None,
            estimated_compute_allocation_usd=compute,
            estimated_gateway_allocation_usd=gateway,
            allocated_other_shared_infrastructure_usd=infrastructure,
            estimated_controller_allocation_usd=controller,
            known_estimated_subtotal_usd=subtotal,
            total_attributable_estimate_usd=(
                subtotal if complete and infrastructure is not None and controller is not None else None
            ),
            known_subtotal_per_routed_usd=subtotal / data["routed"] if data["routed"] else None,
            known_subtotal_per_successful_usd=subtotal / data["successful"] if data["successful"] else None,
        )
    return {
        "evidence": directory.name,
        "records_reconciled": bool(complete),
        "observation_seconds": Decimal(span) / 1000,
        "estimated_app_compute_usd": app_compute,
        "estimated_controller_compute_usd": controller_compute,
        "other_shared_infrastructure_input_usd": shared_usd,
        "assumptions": {
            "application_vcpu_and_gib": [0.5, 2],
            "controller_vcpu_and_gib": [0.25, 0.5],
            "compute_cpu_shares_v1_v2_gateway": [128, 256, 128],
            "gateway_controller_and_other_shared_allocation": "proportional to routed requests",
            "vcpu_hour_usd": vcpu_hour,
            "gib_hour_usd": gib_hour,
        },
        "versions": versions,
    }


def nonnegative(value):
    try:
        number = Decimal(value)
    except ArithmeticError as error:
        raise argparse.ArgumentTypeError("Enter a finite nonnegative number") from error
    if not number.is_finite() or number < 0:
        raise argparse.ArgumentTypeError("Enter a finite nonnegative number")
    return number


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("evidence", type=Path)
    parser.add_argument("--vcpu-hour", type=nonnegative, required=True, help="USD per vCPU-hour")
    parser.add_argument("--gib-hour", type=nonnegative, required=True, help="USD per GiB-hour")
    parser.add_argument("--shared-usd", type=nonnegative, help="Other scoped shared infrastructure charges, excluding app and controller")
    parser.add_argument("--controller-seconds", type=nonnegative, help="Fargate controller billed duration. Use 0 for a local runner.")
    args = parser.parse_args()
    print(json.dumps(
        report(args.evidence, args.vcpu_hour, args.gib_hour, args.shared_usd, args.controller_seconds),
        indent=2, default=str,
    ))


if __name__ == "__main__":
    main()
