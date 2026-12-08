from pydantic import BaseModel, ConfigDict, Field


class TopicCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    description: str | None = None


class TopicUpdate(BaseModel):
    name: str | None = Field(default=None, max_length=100)
    description: str | None = None


class TopicResponse(BaseModel):
    id: int
    name: str
    description: str | None

    model_config = ConfigDict(from_attributes=True)
