"""Publish the checked-in CloudWatch dashboard and metric alarms.

Run from the repository root with AWS credentials that can call
cloudwatch:PutDashboard and cloudwatch:PutMetricAlarm.
"""

import argparse
import json
import os
from pathlib import Path

import boto3

ROOT = Path(__file__).resolve().parents[1]
ALARMS = ROOT / "monitoring" / "cloudwatch-alarms.json"
DASHBOARD = ROOT / "monitoring" / "cloudwatch-dashboard.json"
DASHBOARD_NAME = "CloudCoursePlanner-Monitoring"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="Publish to AWS")
    parser.add_argument("--region", default=os.getenv("AWS_REGION", "ca-central-1"))
    args = parser.parse_args()

    alarms = json.loads(ALARMS.read_text(encoding="utf-8"))
    dashboard = json.loads(DASHBOARD.read_text(encoding="utf-8"))
    if not isinstance(alarms, list) or len(alarms) != 3:
        raise ValueError("Expected exactly three canary alarms")
    if not dashboard.get("widgets"):
        raise ValueError("Dashboard has no widgets")

    print(f"Region: {args.region}")
    print(f"Dashboard: {DASHBOARD_NAME}")
    print("Alarms: " + ", ".join(alarm["AlarmName"] for alarm in alarms))
    if not args.apply:
        print("Preview only. Pass --apply to publish.")
        return

    cloudwatch = boto3.client("cloudwatch", region_name=args.region)
    result = cloudwatch.put_dashboard(
        DashboardName=DASHBOARD_NAME,
        DashboardBody=json.dumps(dashboard),
    )
    if result.get("DashboardValidationMessages"):
        raise RuntimeError(result["DashboardValidationMessages"])

    for alarm in alarms:
        cloudwatch.put_metric_alarm(**alarm)
        print("Published alarm: " + alarm["AlarmName"])

    print("Published dashboard: " + DASHBOARD_NAME)


if __name__ == "__main__":
    main()
