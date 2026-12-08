from sqlalchemy import String, Text, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base
from app.models.vocabulary_topics import vocabulary_topics


class Vocabulary(Base):
    __tablename__ = "vocabulary"

    id: Mapped[int] = mapped_column(
        primary_key=True,
        index=True
    )

    word: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        index=True
    )

    phonetic: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True
    )

    part_of_speech: Mapped[str | None] = mapped_column(
        String(50),
        nullable=True
    )

    meaning: Mapped[str] = mapped_column(
        Text,
        nullable=False
    )

    example: Mapped[str | None] = mapped_column(
        Text,
        nullable=True
    )

    example_meaning: Mapped[str | None] = mapped_column(
        Text,
        nullable=True
    )

    audio_url: Mapped[str | None] = mapped_column(
        String(500),
        nullable=True
    )

    # GIỮ LẠI topic_id CŨ ĐỂ TƯƠNG THÍCH
    topic_id: Mapped[int | None] = mapped_column(
        ForeignKey("topics.id"),
        nullable=True
    )

    # QUAN HỆ MỘT TỪ VỰNG - NHIỀU CHỦ ĐỀ
    topics: Mapped[list["Topic"]] = relationship(
        "Topic",
        secondary=vocabulary_topics,
        lazy="selectin"
    )

    @property
    def topic_ids(self) -> list[int]:
        return [topic.id for topic in self.topics]