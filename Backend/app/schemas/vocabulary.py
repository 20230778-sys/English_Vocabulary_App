
from pydantic import BaseModel, ConfigDict, Field


class VocabularyCreate(BaseModel):
    word: str = Field(min_length=1, max_length=100)
    phonetic: str | None = None
    part_of_speech: str | None = None
    meaning: str
    example: str | None = None
    example_meaning: str | None = None
    audio_url: str | None = None

    # Hỗ trợ nhiều chủ đề
    topic_ids: list[int] = Field(default_factory=list)

    # Giữ tương thích với code cũ
    topic_id: int | None = None


class VocabularyUpdate(BaseModel):
    word: str | None = None
    phonetic: str | None = None
    part_of_speech: str | None = None
    meaning: str | None = None
    example: str | None = None
    example_meaning: str | None = None
    audio_url: str | None = None

    # Hỗ trợ cập nhật nhiều chủ đề
    topic_ids: list[int] | None = None

    # Giữ tương thích với code cũ
    topic_id: int | None = None


class VocabularyResponse(BaseModel):
    id: int
    word: str
    phonetic: str | None
    part_of_speech: str | None
    meaning: str
    example: str | None
    example_meaning: str | None
    audio_url: str | None
    topic_id: int | None

    # Trả về danh sách chủ đề của từ vựng
    topic_ids: list[int] = Field(default_factory=list)

    model_config = ConfigDict(from_attributes=True)
