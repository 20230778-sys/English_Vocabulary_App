
from pydantic import BaseModel


class StatisticsResponse(BaseModel):
    total_words: int
    learned_words: int
    new_words: int
    due_words: int
    total_reviews: int
