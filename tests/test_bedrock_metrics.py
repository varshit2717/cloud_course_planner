
import json

from backend.monitoring.bedrock_metrics import (
    record_bedrock_usage,
)


def test_bedrock_usage_emf(monkeypatch, capsys):
    monkeypatch.setenv(
        "CLOUDWATCH_LOGGING_ENABLED",
        "true"
    )

    record_bedrock_usage(
        model_id="test-model",
        usage={
            "inputTokens": 120,
            "outputTokens": 40
        }
    )

    output = capsys.readouterr().out
    event = json.loads(output)

    assert event["Version"] == "v2"
    assert event["ModelId"] == "test-model"
    assert event["BedrockCalls"] == 1
    assert event["InputTokens"] == 120
    assert event["OutputTokens"] == 40

    metric_definition = event["_aws"]["CloudWatchMetrics"][0]

    assert (
        metric_definition["Namespace"]
        == "CloudCoursePlanner/Bedrock"
    )

    assert metric_definition["Dimensions"] == [
        ["Version"]
    ]
