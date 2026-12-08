
from pydantic import BaseModel, Field
from datetime import datetime


class ReviewRequest(BaseModel):
    vocabulary_id: int
    quality: int = Field(ge=0, le=5)


class ReviewResponse(BaseModel):
    vocabulary_id: int
    quality: int
    repetitions: int
    interval: int
    ease_factor: float
    next_review_date: datetime
    message: str
