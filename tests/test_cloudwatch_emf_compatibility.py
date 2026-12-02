
import json

from backend.monitoring.gateway_metrics import (
    record_gateway_request,
    record_correctness,
    record_canary_state,
)
from backend.monitoring.bedrock_metrics import (
    record_bedrock_usage,
)
from backend.monitoring.bedrock_cost import (
    record_bedrock_request_cost,
)


def read_emf(capsys):
    output = capsys.readouterr().out.strip()
    return json.loads(output.splitlines()[-1])


def check_emf(event, namespace, metrics, dimensions):
    directive = event["_aws"]["CloudWatchMetrics"][0]

    assert directive["Namespace"] == namespace
    assert directive["Dimensions"] == dimensions

    names = {m["Name"] for m in directive["Metrics"]}
    assert set(metrics).issubset(names)

    for metric in metrics:
        assert metric in event


def test_gateway_request_emf(monkeypatch, capsys):
    monkeypatch.setenv("CLOUDWATCH_LOGGING_ENABLED", "true")
    monkeypatch.setenv("CLOUDWATCH_LOG_OUTPUT", "stdout")

    record_gateway_request("v2", 200, 0.125)
    event = read_emf(capsys)

    check_emf(
        event,
        "CloudCoursePlanner/Gateway",
        ["RequestCount", "ErrorCount", "LatencyMs"],
        [["Version"]],
    )

    assert event["Version"] == "v2"
    assert event["LatencyMs"] == 125.0


def test_correctness_emf(monkeypatch, capsys):
    monkeypatch.setenv("CLOUDWATCH_LOGGING_ENABLED", "true")
    monkeypatch.setenv("CLOUDWATCH_LOG_OUTPUT", "stdout")

    record_correctness(False)
    event = read_emf(capsys)

    check_emf(
        event,
        "CloudCoursePlanner/Gateway",
        ["CorrectnessChecks", "CorrectnessPassed",
         "CorrectnessFailed"],
        [["Version"]],
    )

    assert event["CorrectnessFailed"] == 1


def test_canary_emf(monkeypatch, capsys):
    monkeypatch.setenv("CLOUDWATCH_LOGGING_ENABLED", "true")
    monkeypatch.setenv("CLOUDWATCH_LOG_OUTPUT", "stdout")

    record_canary_state(25, rollback=False)
    event = read_emf(capsys)

    check_emf(
        event,
        "CloudCoursePlanner/Gateway",
        ["CanaryWeight", "RollbackCount"],
        [[]],
    )

    assert event["CanaryWeight"] == 25


def test_bedrock_usage_emf(monkeypatch, capsys):
    monkeypatch.setenv("CLOUDWATCH_LOGGING_ENABLED", "true")
    monkeypatch.setenv("CLOUDWATCH_LOG_OUTPUT", "stdout")

    record_bedrock_usage(
        "test-model",
        {"inputTokens": 100, "outputTokens": 50},
    )

    event = read_emf(capsys)

    check_emf(
        event,
        "CloudCoursePlanner/Bedrock",
        ["BedrockCalls", "InputTokens", "OutputTokens"],
        [["Version"]],
    )


def test_bedrock_cost_emf(monkeypatch, capsys):
    monkeypatch.setenv("CLOUDWATCH_LOGGING_ENABLED", "true")
    monkeypatch.setenv("CLOUDWATCH_LOG_OUTPUT", "stdout")
    monkeypatch.setenv("BEDROCK_INPUT_PRICE_PER_MILLION", "0.064")
    monkeypatch.setenv("BEDROCK_OUTPUT_PRICE_PER_MILLION", "0.256")

    record_bedrock_request_cost("test-model", 1000, 500)

    event = read_emf(capsys)

    check_emf(
        event,
        "CloudCoursePlanner/Bedrock",
        ["ModelCostUSD", "RecommendationCount"],
        [["Version"]],
    )

    assert event["ModelCostUSD"] > 0
