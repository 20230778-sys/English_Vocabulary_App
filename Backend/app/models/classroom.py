
from sqlalchemy import (
    String,
    Text,
    Integer,
    DateTime,
    ForeignKey,
    UniqueConstraint,
    func
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class StudyClass(Base):
    __tablename__ = "study_classes"

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
        index=True
    )

    name: Mapped[str] = mapped_column(
        String(150),
        nullable=False
    )

    description: Mapped[str | None] = mapped_column(
        Text,
        nullable=True
    )

    code: Mapped[str] = mapped_column(
        String(20),
        unique=True,
        nullable=False,
        index=True
    )

    owner_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False
    )

    created_at: Mapped[DateTime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False
    )


class ClassMember(Base):
    __tablename__ = "class_members"

    __table_args__ = (
        UniqueConstraint(
            "class_id",
            "user_id",
            name="uq_class_member"
        ),
    )

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True
    )

    class_id: Mapped[int] = mapped_column(
        ForeignKey("study_classes.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )

    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )

    role: Mapped[str] = mapped_column(
        String(20),
        default="student",
        nullable=False
    )

    joined_at: Mapped[DateTime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False
    )

# ==========================================
# BỘ CHỦ ĐỀ TỪ VỰNG ĐƯỢC CHIA SẺ TRONG LỚP
# ==========================================

class ClassVocabularySet(Base):
    __tablename__ = "class_vocabulary_sets"

    __table_args__ = (
        UniqueConstraint(
            "class_id",
            "topic_id",
            name="uq_class_vocabulary_set"
        ),
    )

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
        index=True
    )

    class_id: Mapped[int] = mapped_column(
        ForeignKey("study_classes.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )

    topic_id: Mapped[int] = mapped_column(
        ForeignKey("topics.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )

    added_by_id: Mapped[int] = mapped_column(
        ForeignKey("users.id"),
        nullable=False
    )

    added_at: Mapped[DateTime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False
    )
    
class ClassCustomVocabulary(Base):
    __tablename__ = "class_custom_vocabulary"

    __table_args__ = (
        UniqueConstraint(
            "class_id",
            "word",
            name="uq_class_custom_vocabulary_word"
        ),
    )

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
        index=True
    )

    class_id: Mapped[int] = mapped_column(
        ForeignKey("study_classes.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )

    word: Mapped[str] = mapped_column(
        String(150),
        nullable=False
    )

    meaning: Mapped[str] = mapped_column(
        Text,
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

    example: Mapped[str | None] = mapped_column(
        Text,
        nullable=True
    )

    example_meaning: Mapped[str | None] = mapped_column(
        Text,
        nullable=True
    )

    added_by_id: Mapped[int] = mapped_column(
        ForeignKey("users.id"),
        nullable=False,
        index=True
    )

    created_at: Mapped[DateTime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False
    )