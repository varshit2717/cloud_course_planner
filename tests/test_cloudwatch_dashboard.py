
import json
from pathlib import Path

DASHBOARD = Path("monitoring/cloudwatch-dashboard.json")


def load_dashboard():
    return json.loads(DASHBOARD.read_text(encoding="utf-8"))


def test_dashboard_has_eight_widgets():
    dashboard = load_dashboard()

    assert len(dashboard["widgets"]) == 8
    assert all(w["type"] == "metric" for w in dashboard["widgets"])


def test_dashboard_metrics_configuration():
    dashboard = load_dashboard()

    titles = {
        w["properties"]["title"]
        for w in dashboard["widgets"]
    }

    expected = {
        "Request Count: v1 vs v2",
        "HTTP Error Rate (%)",
        "p95 Response Latency (ms)",
        "Canary Traffic Weight (%)",
        "Rollback Events",
        "Bedrock Token Consumption",
        "Estimated Bedrock Model Cost (USD)",
        "Correctness Checks",
    }

    assert titles == expected

    latency = next(
        w for w in dashboard["widgets"]
        if w["properties"]["title"]
        == "p95 Response Latency (ms)"
    )

    assert latency["properties"]["stat"] == "p95"
    assert latency["properties"]["region"] == "ca-central-1"
