
import pytest

from backend.services import prerequisite_advisor as advisor


@pytest.mark.parametrize(
    "question,target,completed",
    [
        (
            "Can I take COEN-6313 if I have completed COMP-6481?",
            "COEN-6313",
            ["COMP-6481"],
        ),
        (
            "I have completed COEN-6311 and ELEC-6851. "
            "Can I take COEN-6731?",
            "COEN-6731",
            ["COEN-6311", "ELEC-6851"],
        ),
        (
            "Can I take COEN-6731 if I have completed "
            "COEN-6311 and ELEC-6851?",
            "COEN-6731",
            ["COEN-6311", "ELEC-6851"],
        ),
        (
            "Can I take coen6313 if I have completed comp6481?",
            "COEN-6313",
            ["COMP-6481"],
        ),
        (
            "Can I take COEN 6313 if I have completed COMP 6481?",
            "COEN-6313",
            ["COMP-6481"],
        ),
        (
            "Can I take COEN-6731 if I have completed "
            "COEN-6311, ELEC-6851, and COMP-6481?",
            "COEN-6731",
            ["COEN-6311", "ELEC-6851", "COMP-6481"],
        ),
        (
            "Can I take COEN-6313 if I have completed "
            "COMP-6481 and COMP-6481?",
            "COEN-6313",
            ["COMP-6481"],
        ),
        (
            "Can I take COMP-6481 if I have completed no courses?",
            "COMP-6481",
            [],
        ),
    ]
)
def test_eligibility_course_extraction(
    monkeypatch, question, target, completed
):
    calls = []

    def fake_check(course_id, completed_courses):
        calls.append((course_id, completed_courses))

        return {
            "course_name": "Test Course",
            "eligible": True,
            "missing_prerequisites": [],
        }

    monkeypatch.setattr(
        advisor,
        "check_course_eligibility",
        fake_check
    )

    answer = advisor.answer_prerequisite_question(question)

    assert calls == [(target, completed)]
    assert target in answer
    assert "you are eligible" in answer.lower()


def test_missing_prerequisite(monkeypatch):

    def fake_check(course_id, completed_courses):
        return {
            "course_name": "Distributed Software Systems",
            "eligible": False,
            "missing_prerequisites": ["COEN-6311"],
        }

    monkeypatch.setattr(
        advisor,
        "check_course_eligibility",
        fake_check
    )

    answer = advisor.answer_prerequisite_question(
        "Can I take COEN-6731 if I have completed ELEC-6851?"
    )

    assert "not yet eligible" in answer.lower()
    assert "COEN-6311" in answer


def test_non_eligibility_question():

    result = advisor.answer_prerequisite_question(
        "How many credits is COEN-6313?"
    )

    assert result is None


def test_missing_completed_courses():

    answer = advisor.answer_prerequisite_question(
        "Can I take COEN-6313?"
    )

    assert "please tell me" in answer.lower()


def test_unknown_target_course(monkeypatch):

    monkeypatch.setattr(
        advisor,
        "check_course_eligibility",
        lambda *args: None
    )

    answer = advisor.answer_prerequisite_question(
        "Can I take COEN-9999 if I have completed COMP-6481?"
    )

    assert "not found" in answer.lower()


def test_negated_completion(monkeypatch):

    def unexpected_call(*args):
        pytest.fail("Eligibility should not be evaluated")

    monkeypatch.setattr(
        advisor,
        "check_course_eligibility",
        unexpected_call
    )

    answer = advisor.answer_prerequisite_question(
        "Can I take COEN-6313 if I have not completed COMP-6481?"
    )

    assert "successfully completed" in answer.lower()


def test_empty_question_validation():

    from backend.routes.advisor import AdvisorQuestion
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        AdvisorQuestion(question="")


def test_whitespace_question_validation():

    from backend.routes.advisor import AdvisorQuestion
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        AdvisorQuestion(question="   ")
