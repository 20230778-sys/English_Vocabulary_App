
from sqlalchemy import (
    String,
    Text,
    ForeignKey,
    UniqueConstraint,
    DateTime,
    func
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class Project(Base):
    __tablename__ = "projects"

    __table_args__ = (
        UniqueConstraint(
            "user_id",
            "name",
            name="uq_user_project_name"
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

    created_at: Mapped[DateTime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False
    )


class ProjectTopic(Base):
    __tablename__ = "project_topics"

    __table_args__ = (
        UniqueConstraint(
            "project_id",
            "name",
            name="uq_project_topic_name"
        ),
    )

    id: Mapped[int] = mapped_column(
        primary_key=True,
        index=True
    )

    project_id: Mapped[int] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"),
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

    created_at: Mapped[DateTime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False
    )


class ProjectVocabulary(Base):
    __tablename__ = "project_vocabulary"

    id: Mapped[int] = mapped_column(
        primary_key=True,
        index=True
    )

    project_id: Mapped[int] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )

    project_topic_id: Mapped[int] = mapped_column(
        ForeignKey("project_topics.id", ondelete="CASCADE"),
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

    created_at: Mapped[DateTime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False
    )
