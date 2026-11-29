
from pydantic import BaseModel, Field


class RecommendationRequest(BaseModel):
    completed_courses: list[str] = Field(default_factory=list)


class RecommendedCourse(BaseModel):
    course_id: str
    course_name: str
    department: str | None = None
    credits: int | None = None
    prerequisites: list[str] = Field(default_factory=list)


class RecommendationResponse(BaseModel):
    completed_courses: list[str]
    recommendation_count: int
    recommended_courses: list[RecommendedCourse]
