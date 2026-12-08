
from sqlalchemy import (
    String,
    Text,
    Integer,
    ForeignKey,
    UniqueConstraint,
    Table,
    Column
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


# Chủ đề riêng của từng người dùng
class UserTopic(Base):
    __tablename__ = "user_topics"

    __table_args__ = (
        UniqueConstraint(
            "user_id",
            "name",
            name="uq_user_topic_name"
        ),
    )

    id: Mapped[int] = mapped_column(
        primary_key=True,
        index=True
    )

    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )

    name: Mapped[str] = mapped_column(
        String(100),
        nullable=False
    )

    description: Mapped[str | None] = mapped_column(
        Text,
        nullable=True
    )


# Liên kết từ vựng có sẵn với chủ đề riêng
user_topic_vocabulary = Table(
    "user_topic_vocabulary",
    Base.metadata,

    Column(
        "topic_id",
        Integer,
        ForeignKey("user_topics.id", ondelete="CASCADE"),
        primary_key=True
    ),

    Column(
        "vocabulary_id",
        Integer,
        ForeignKey("vocabulary.id", ondelete="CASCADE"),
        primary_key=True
    )
)


# Từ vựng do người dùng tự tạo
class UserCustomVocabulary(Base):
    __tablename__ = "user_custom_vocabulary"

    id: Mapped[int] = mapped_column(
        primary_key=True,
        index=True
    )

    topic_id: Mapped[int] = mapped_column(
        ForeignKey("user_topics.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )

    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )

    word: Mapped[str] = mapped_column(
        String(100),
        nullable=False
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
