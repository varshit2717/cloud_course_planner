
import pytest
from fastapi.testclient import TestClient

from backend import v1_app
from backend.services import recommendation_v1
from backend.services import recommendation_v2


# Fake DynamoDB catalog used by all tests.
# No AWS request will be made.
COURSES = [
    {
        "course_id": "COMP-6481",
        "course_name": "Programming and Problem Solving",
        "department": "COMP",
        "credits": 4,
        "prerequisites": [],
    },
    {
        "course_id": "COMP-6321",
        "course_name": "Machine Learning",
        "department": "COMP",
        "credits": 4,
        "prerequisites": [],
    },
    {
        "course_id": "COEN-6313",
        "course_name": "Programming on Cloud",
        "department": "COEN",
        "credits": 4,
        "prerequisites": ["COMP-6481"],
    },
    {
        "course_id": "COEN-6861",
        "course_name": "Higher Layer Telecommunications Protocols",
        "department": "COEN",
        "credits": 4,
        "prerequisites": [],
    },
    {
        "course_id": "COEN-7000",
        "course_name": "Advanced Cloud Systems",
        "department": "COEN",
        "credits": 4,
        "prerequisites": ["COMP-6481", "COMP-6321"],
    },
]


@pytest.fixture
def mock_catalog(monkeypatch):
    # Patch the function actually used by v1.
    monkeypatch.setattr(
        recommendation_v1,
        "get_all_courses",
        lambda: COURSES,
    )

    # Patch the function imported directly by v2.
    monkeypatch.setattr(
        recommendation_v2,
        "get_all_courses",
        lambda: COURSES,
    )


def test_course_code_normalization():
    assert (
        recommendation_v1.normalize_course_code("coen6313")
        == "COEN-6313"
    )

    assert (
        recommendation_v1.normalize_course_code("COEN 6313")
        == "COEN-6313"
    )


def test_v1_missing_prerequisite(mock_catalog):
    result = recommendation_v1.recommend_courses_v1([])

    ids = {
        course["course_id"]
        for course in result["recommended_courses"]
    }

    assert "COEN-6313" not in ids
    assert "COEN-7000" not in ids
    assert "COEN-6861" in ids


def test_v1_multiple_prerequisites(mock_catalog):
    result = recommendation_v1.recommend_courses_v1(
        ["COMP-6481", "COMP-6321"]
    )

    ids = {
        course["course_id"]
        for course in result["recommended_courses"]
    }

    assert "COEN-6313" in ids
    assert "COEN-7000" in ids


def test_v1_excludes_completed_courses(mock_catalog):
    result = recommendation_v1.recommend_courses_v1(
        ["COMP-6481", "COEN-6313"]
    )

    ids = {
        course["course_id"]
        for course in result["recommended_courses"]
    }

    assert "COEN-6313" not in ids


def test_v1_rejects_unknown_completed_course(mock_catalog):
    with pytest.raises(
        recommendation_v1.UnknownCompletedCoursesError,
        match=r"Unknown completed course\(s\): COMP-6482",
    ):
        recommendation_v1.recommend_courses_v1(["comp-6482"])


def test_v1_api_reports_unknown_completed_course(mock_catalog):
    with TestClient(v1_app.app) as client:
        response = client.post(
            "/courses/recommendations",
            json={"completed_courses": ["comp-6482"]},
        )

    assert response.status_code == 422
    assert response.json() == {
        "detail": "Unknown completed course(s): COMP-6482"
    }


def test_v2_rejects_unknown_course_before_bedrock(
    mock_catalog,
    monkeypatch,
):
    def unexpected_converse(**kwargs):
        pytest.fail("Bedrock must not run for an unknown course")

    monkeypatch.setattr(
        recommendation_v2.bedrock,
        "converse",
        unexpected_converse,
    )

    with pytest.raises(
        recommendation_v1.UnknownCompletedCoursesError,
        match=r"Unknown completed course\(s\): COMP-6482",
    ):
        recommendation_v2.recommend_courses_v2(["COMP-6482"])


def test_bedrock_v2_tool_calling(mock_catalog, monkeypatch):
    # First response asks Python to run the eligibility tool.
    tool_response = {
        "stopReason": "tool_use",
        "output": {
            "message": {
                "role": "assistant",
                "content": [
                    {
                        "toolUse": {
                            "toolUseId": "test-tool-1",
                            "name": "find_eligible_courses",
                            "input": {
                                "completed_courses": []
                            },
                        }
                    }
                ],
            }
        },
        "usage": {
            "inputTokens": 10,
            "outputTokens": 5,
        },
    }

    final_response = {
        "stopReason": "end_turn",
        "output": {
            "message": {
                "role": "assistant",
                "content": [{"text": "Completed."}],
            }
        },
        "usage": {
            "inputTokens": 15,
            "outputTokens": 5,
        },
    }

    responses = iter([
        tool_response,
        final_response,
    ])

    calls = []

    def fake_converse(**kwargs):
        calls.append(kwargs)
        return next(responses)

    monkeypatch.setattr(
        recommendation_v2.bedrock,
        "converse",
        fake_converse,
    )

    completed = ["COMP-6481"]

    v1_result = recommendation_v1.recommend_courses_v1(
        completed
    )

    v2_result = recommendation_v2.recommend_courses_v2(
        completed
    )

    assert v2_result == v1_result
    assert len(calls) == 2

    # Verify the tool received the authoritative student input.
    tool_result = calls[1]["messages"][-1]["content"][0][
        "toolResult"
    ]["content"][0]["json"]

    assert tool_result == v1_result


def test_bedrock_catalog_list_wrapping(
    mock_catalog, monkeypatch
):
    responses = iter([
        {
            "stopReason": "tool_use",
            "output": {
                "message": {
                    "role": "assistant",
                    "content": [{
                        "toolUse": {
                            "toolUseId": "catalog-1",
                            "name": "get_course_catalog",
                            "input": {},
                        }
                    }],
                }
            },
            "usage": {},
        },
        {
            "stopReason": "tool_use",
            "output": {
                "message": {
                    "role": "assistant",
                    "content": [{
                        "toolUse": {
                            "toolUseId": "eligibility-1",
                            "name": "find_eligible_courses",
                            "input": {
                                "completed_courses": ["COMP-6481"]
                            },
                        }
                    }],
                }
            },
            "usage": {},
        },
        {
            "stopReason": "end_turn",
            "output": {
                "message": {
                    "role": "assistant",
                    "content": [{"text": "Done"}],
                }
            },
            "usage": {},
        },
    ])



    import copy

    calls = []

    def fake_converse(**kwargs):

        calls.append(copy.deepcopy(kwargs))
        return next(responses)


    monkeypatch.setattr(
        recommendation_v2.bedrock,
        "converse",
        fake_converse,
    )

    recommendation_v2.recommend_courses_v2(["COMP-6481"])


    catalog_result = calls[1]["messages"][-1]["content"][0][
        "toolResult"
    ]["content"][0]["json"]

    assert isinstance(catalog_result, dict)
    assert catalog_result["courses"] == COURSES


def test_v2_records_cost_after_bedrock_failure(
    mock_catalog, monkeypatch
):
    from botocore.exceptions import ClientError

    costs = []
    calls = []

    def fake_converse(**kwargs):
        calls.append(kwargs)

        if len(calls) == 1:
            return {
                "stopReason": "tool_use",
                "output": {
                    "message": {
                        "role": "assistant",
                        "content": [{
                            "toolUse": {
                                "toolUseId": "test-1",
                                "name": "find_eligible_courses",
                                "input": {
                                    "completed_courses": []
                                },
                            }
                        }],
                    }
                },
                "usage": {
                    "inputTokens": 1000,
                    "outputTokens": 50,
                },
            }

        raise ClientError(
            {
                "Error": {
                    "Code": "ThrottlingException",
                    "Message": "Simulated Bedrock failure",
                }
            },
            "Converse",
        )

    monkeypatch.setattr(
        recommendation_v2.bedrock,
        "converse",
        fake_converse,
    )

    monkeypatch.setattr(
        recommendation_v2,
        "record_bedrock_request_cost",
        lambda **kwargs: costs.append(kwargs),
    )

    with pytest.raises(
        RuntimeError,
        match="Bedrock AI agent request failed",
    ):
        recommendation_v2.recommend_courses_v2([])

    assert len(calls) == 2
    assert len(costs) == 1
    assert costs[0]["input_tokens"] == 1000
    assert costs[0]["output_tokens"] == 50
    assert costs[0]["completed"] is False


def test_v2_records_successful_cost_once(
    mock_catalog, monkeypatch
):
    costs = []

    responses = iter([
        {
            "stopReason": "tool_use",
            "output": {
                "message": {
                    "role": "assistant",
                    "content": [{
                        "toolUse": {
                            "toolUseId": "test-2",
                            "name": "find_eligible_courses",
                            "input": {
                                "completed_courses": []
                            },
                        }
                    }],
                }
            },
            "usage": {
                "inputTokens": 100,
                "outputTokens": 20,
            },
        },
        {
            "stopReason": "end_turn",
            "output": {
                "message": {
                    "role": "assistant",
                    "content": [{"text": "Done"}],
                }
            },
            "usage": {
                "inputTokens": 200,
                "outputTokens": 30,
            },
        },
    ])

    monkeypatch.setattr(
        recommendation_v2.bedrock,
        "converse",
        lambda **kwargs: next(responses),
    )

    monkeypatch.setattr(
        recommendation_v2,
        "record_bedrock_request_cost",
        lambda **kwargs: costs.append(kwargs),
    )

    result = recommendation_v2.recommend_courses_v2([])

    assert result == recommendation_v1.recommend_courses_v1([])
    assert len(costs) == 1
    assert costs[0]["input_tokens"] == 300
    assert costs[0]["output_tokens"] == 50
    assert costs[0]["completed"] is True


def test_v2_invalid_input_does_not_record_cost(
    mock_catalog, monkeypatch
):
    costs = []

    def unexpected_converse(**kwargs):
        pytest.fail("Bedrock must not run for invalid input")

    monkeypatch.setattr(
        recommendation_v2.bedrock,
        "converse",
        unexpected_converse,
    )

    monkeypatch.setattr(
        recommendation_v2,
        "record_bedrock_request_cost",
        lambda **kwargs: costs.append(kwargs),
    )

    with pytest.raises(
        recommendation_v1.UnknownCompletedCoursesError
    ):
        recommendation_v2.recommend_courses_v2(
            ["COEN-9999"]
        )

    assert costs == []
