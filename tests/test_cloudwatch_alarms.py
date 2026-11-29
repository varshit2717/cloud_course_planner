
import json
from pathlib import Path

ALARMS_PATH = Path("monitoring/cloudwatch-alarms.json")


def load_alarms():
    return json.loads(ALARMS_PATH.read_text(
        encoding="utf-8"
    ))


def test_three_alarms_exist():
    alarms = load_alarms()
    assert len(alarms) == 3


def test_alarm_names():
    names = {a["AlarmName"] for a in load_alarms()}

    assert names == {
        "CCP-v2-HighErrorRate",
        "CCP-v2-HighP95Latency",
        "CCP-v2-CorrectnessFailure",
    }


def test_alarms_are_safe_for_local_preparation():
    for alarm in load_alarms():
        assert alarm["ActionsEnabled"] is False
        assert alarm["TreatMissingData"] == "notBreaching"
        assert alarm["EvaluationPeriods"] == 1


def test_alarm_thresholds():
    alarms = {
        a["AlarmName"]: a for a in load_alarms()
    }

    error_alarm = alarms["CCP-v2-HighErrorRate"]
    assert error_alarm["Threshold"] == 5.0
    assert "requests>=10" in (
        error_alarm["Metrics"][-1]["Expression"]
    )

    latency = alarms["CCP-v2-HighP95Latency"]
    assert latency["Threshold"] == 30000
    assert latency["ExtendedStatistic"] == "p95"

    correctness = alarms["CCP-v2-CorrectnessFailure"]
    assert correctness["Threshold"] == 0
    assert correctness["MetricName"] == "CorrectnessFailed"
