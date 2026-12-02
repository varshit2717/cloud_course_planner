
import json

from backend.monitoring.bedrock_cost import (
    estimate_cost_usd,
    record_bedrock_request_cost,
)


def test_estimated_model_cost():
    cost = estimate_cost_usd(
        input_tokens=1000,
        output_tokens=500,
        input_price_per_million="0.064",
        output_price_per_million="0.256",
    )

    assert abs(cost - 0.000192) < 1e-12


def test_cost_cloudwatch_emf(monkeypatch, capsys):
    monkeypatch.setenv(
        "CLOUDWATCH_LOGGING_ENABLED", "true"
    )
    monkeypatch.setenv(
        "BEDROCK_INPUT_PRICE_PER_MILLION", "0.064"
    )
    monkeypatch.setenv(
        "BEDROCK_OUTPUT_PRICE_PER_MILLION", "0.256"
    )

    record_bedrock_request_cost(
        model_id="test-model",
        input_tokens=1000,
        output_tokens=500,
    )

    event = json.loads(capsys.readouterr().out)

    assert event["Version"] == "v2"
    assert event["RecommendationCount"] == 1
    assert event["TotalInputTokens"] == 1000
    assert event["TotalOutputTokens"] == 500
    assert abs(event["ModelCostUSD"] - 0.000192) < 1e-12
    assert (
        event["_aws"]["CloudWatchMetrics"][0]["Namespace"]
        == "CloudCoursePlanner/Bedrock"
    )


def test_missing_prices_do_not_emit_cost(monkeypatch, capsys):
    monkeypatch.setenv(
        "CLOUDWATCH_LOGGING_ENABLED", "true"
    )
    monkeypatch.delenv(
        "BEDROCK_INPUT_PRICE_PER_MILLION",
        raising=False
    )
    monkeypatch.delenv(
        "BEDROCK_OUTPUT_PRICE_PER_MILLION",
        raising=False
    )

    record_bedrock_request_cost(
        model_id="test-model",
        input_tokens=100,
        output_tokens=50,
    )

    assert capsys.readouterr().out == ""

def test_failed_request_cost_emf(monkeypatch, capsys):

    monkeypatch.setenv(
        "CLOUDWATCH_LOGGING_ENABLED", "true"
    )
    monkeypatch.setenv(
        "BEDROCK_INPUT_PRICE_PER_MILLION", "0.064"
    )
    monkeypatch.setenv(
        "BEDROCK_OUTPUT_PRICE_PER_MILLION", "0.256"
    )

    record_bedrock_request_cost(
        model_id="test-model",
        input_tokens=1000,
        output_tokens=500,
        completed=False,
    )

    event = json.loads(capsys.readouterr().out)

    assert event["RecommendationCount"] == 0
    assert event["InferenceRequestCount"] == 1
    assert event["FailedInferenceRequestCount"] == 1

    assert event["TotalInputTokens"] == 1000
    assert event["TotalOutputTokens"] == 500

    assert abs(event["ModelCostUSD"] - 0.000192) < 1e-12