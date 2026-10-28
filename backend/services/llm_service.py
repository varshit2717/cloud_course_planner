import os
import json
from pathlib import Path

from dotenv import load_dotenv
from openai import OpenAI


BASE_DIR = Path(__file__).resolve().parents[2]

load_dotenv(
    BASE_DIR / ".env",
    override=False
)

OPENROUTER_API_KEY = os.getenv(
    "OPENROUTER_API_KEY"
)


def ask_academic_advisor(
    question: str,
    courses: list
) -> str:

    if not OPENROUTER_API_KEY:
        raise RuntimeError(
            "OPENROUTER_API_KEY is missing."
        )

    # Convert DynamoDB course records
    # into readable JSON for the LLM
    course_context = json.dumps(
        courses,
        indent=2,
        default=str
    )

    system_prompt = f"""
You are an AI Academic Advisor for a
Cloud Course Planner application.

Below is the current course information
retrieved directly from the application's
DynamoDB Courses table.

COURSE DATABASE:

{course_context}

INSTRUCTIONS:

1. Use the provided course database when
   answering questions about available courses.

2. Do not invent courses that are not present
   in the database.

3. If the student asks about a course that
   does not exist in the database, clearly say
   that it is not currently available in the
   course database.

4. You may recommend courses based on:
   - department
   - description
   - prerequisites
   - credits
   - student interests

5. If prerequisites are empty, explain that
   no prerequisites are currently listed.

6. Do not invent official university policies.

7. For questions requiring official academic
   regulations, tell the student to verify
   with the university or academic advisor.

8. Give concise and practical answers.
"""

    try:
        client = OpenAI(
            api_key=OPENROUTER_API_KEY,
            base_url="https://openrouter.ai/api/v1"
        )

        response = client.chat.completions.create(
            model="openai/gpt-4o-mini",
            messages=[
                {
                    "role": "system",
                    "content": system_prompt
                },
                {
                    "role": "user",
                    "content": question
                }
            ]
        )

        return response.choices[0].message.content

    except Exception as e:

        raise RuntimeError(
            f"LLM provider error: {str(e)}"
        )
