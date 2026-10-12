from pydantic import BaseModel, Field

class Course(BaseModel):
    course_id: str = Field(..., min_length=3)
    course_name: str = Field(..., min_length=2)
    department: str = Field(..., min_length=2, max_length=10)
    credits: int = Field(..., ge=1, le=6)
    description: str = Field(..., min_length=5)