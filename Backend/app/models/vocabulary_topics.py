
from sqlalchemy import Table, Column, Integer, ForeignKey

from app.models.base import Base


vocabulary_topics = Table(
    "vocabulary_topics",
    Base.metadata,

    Column(
        "vocabulary_id",
        Integer,
        ForeignKey("vocabulary.id", ondelete="CASCADE"),
        primary_key=True
    ),

    Column(
        "topic_id",
        Integer,
        ForeignKey("topics.id", ondelete="CASCADE"),
        primary_key=True
    )
)
