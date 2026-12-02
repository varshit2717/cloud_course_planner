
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
        "Service Error Rate (%)",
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

def test_availability_error_rate_metrics():
    dashboard = load_dashboard()

    error_widget = next(
        w for w in dashboard["widgets"]
        if w["properties"]["title"] == "Service Error Rate (%)"
    )

    metrics = error_widget["properties"]["metrics"]

    metric_names = [
        metric[1]
        for metric in metrics
        if len(metric) > 1 and isinstance(metric[1], str)
    ]

    assert metric_names.count("AvailabilityRequestCount") == 2
    assert metric_names.count("ErrorCount") == 2
    assert "RequestCount" not in metric_names


def test_availability_latency_metrics():
    dashboard = load_dashboard()

    latency_widget = next(
        w for w in dashboard["widgets"]
        if w["properties"]["title"] == "p95 Response Latency (ms)"
    )

    metrics = latency_widget["properties"]["metrics"]

    assert len(metrics) == 2

    for metric in metrics:
        assert metric[1] == "AvailabilityLatencyMs"

    assert latency_widget["properties"]["stat"] == "p95"