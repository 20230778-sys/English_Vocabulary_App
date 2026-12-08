
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.models.vocabulary import Vocabulary
from app.models.topics import Topic
from app.models.user_vocabulary import UserVocabulary
from app.models.users import User

from app.schemas.vocabulary import (
    VocabularyCreate,
    VocabularyUpdate,
    VocabularyResponse
)

from app.security.auth import get_current_user


router = APIRouter(
    prefix="/vocabulary",
    tags=["Vocabulary"]
)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def check_admin(current_user: User):
    if current_user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin permission required"
        )


# Kiểm tra và lấy danh sách chủ đề hợp lệ
def get_valid_topics(db: Session, topic_ids: list[int]):
    topic_ids = list(dict.fromkeys(topic_ids))

    if not topic_ids:
        return []

    topics = db.query(Topic).filter(
        Topic.id.in_(topic_ids)
    ).all()

    found_ids = {topic.id for topic in topics}
    missing_ids = set(topic_ids) - found_ids

    if missing_ids:
        raise HTTPException(
            status_code=404,
            detail=f"Topics not found: {sorted(missing_ids)}"
        )

    return topics


# 1. Lấy danh sách và tìm kiếm từ vựng
@router.get("/", response_model=list[VocabularyResponse])
def get_vocabulary_list(
    q: str | None = None,
    topic_id: int | None = None,
    skip: int = 0,
    limit: int = 50,
    db: Session = Depends(get_db)
):
    query = db.query(Vocabulary)

    if q:
        query = query.filter(
            Vocabulary.word.ilike(f"%{q.strip()}%")
        )

    if topic_id is not None:
        query = query.filter(
            Vocabulary.topics.any(Topic.id == topic_id)
        )

    return (
        query.order_by(Vocabulary.id)
        .offset(skip)
        .limit(min(max(limit, 1), 100))
        .all()
    )


# 2. Lấy danh sách từ người dùng chưa học
@router.get("/new", response_model=list[VocabularyResponse])
def get_new_vocabulary(
    topic_id: int | None = None,
    skip: int = 0,
    limit: int = 50,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    query = (
        db.query(Vocabulary)
        .outerjoin(
            UserVocabulary,
            (Vocabulary.id == UserVocabulary.vocabulary_id)
            & (UserVocabulary.user_id == current_user.id)
        )
        .filter(UserVocabulary.id.is_(None))
    )

    if topic_id is not None:
        query = query.filter(
            Vocabulary.topics.any(Topic.id == topic_id)
        )

    return (
        query.order_by(Vocabulary.id)
        .offset(skip)
        .limit(min(max(limit, 1), 100))
        .all()
    )


# 3. Xem chi tiết một từ vựng
@router.get("/{vocabulary_id}", response_model=VocabularyResponse)
def get_vocabulary_detail(
    vocabulary_id: int,
    db: Session = Depends(get_db)
):
    vocabulary = db.query(Vocabulary).filter(
        Vocabulary.id == vocabulary_id
    ).first()

    if not vocabulary:
        raise HTTPException(
            status_code=404,
            detail="Vocabulary not found"
        )

    return vocabulary


# 4. Thêm từ vựng hoặc bổ sung chủ đề cho từ đã tồn tại
@router.post(
    "/",
    response_model=VocabularyResponse,
    status_code=status.HTTP_201_CREATED
)
def create_vocabulary(
    data: VocabularyCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    check_admin(current_user)

    word = data.word.strip()

    if not word:
        raise HTTPException(
            status_code=400,
            detail="Word cannot be empty"
        )

    # Gộp topic_ids mới và topic_id cũ
    topic_ids = list(data.topic_ids)

    if data.topic_id is not None:
        topic_ids.append(data.topic_id)

    topics = get_valid_topics(db, topic_ids)

    # Tìm từ đã tồn tại, không phân biệt chữ hoa/chữ thường
    existing_vocabulary = db.query(Vocabulary).filter(
        func.lower(func.trim(Vocabulary.word)) == word.lower()
    ).first()

    if existing_vocabulary:
        existing_topic_ids = {
            topic.id for topic in existing_vocabulary.topics
        }

        for topic in topics:
            if topic.id not in existing_topic_ids:
                existing_vocabulary.topics.append(topic)

        # Giữ topic_id cũ để tương thích
        if existing_vocabulary.topic_id is None and topics:
            existing_vocabulary.topic_id = topics[0].id

        db.commit()
        db.refresh(existing_vocabulary)

        return existing_vocabulary

    # Tạo từ mới
    primary_topic_id = topics[0].id if topics else None

    new_vocabulary = Vocabulary(
        word=word,
        phonetic=data.phonetic,
        part_of_speech=data.part_of_speech,
        meaning=data.meaning,
        example=data.example,
        example_meaning=data.example_meaning,
        audio_url=data.audio_url,
        topic_id=primary_topic_id,
        topics=topics
    )

    db.add(new_vocabulary)
    db.commit()
    db.refresh(new_vocabulary)

    return new_vocabulary


# 5. Cập nhật từ vựng và chủ đề
@router.put("/{vocabulary_id}", response_model=VocabularyResponse)
def update_vocabulary(
    vocabulary_id: int,
    data: VocabularyUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    check_admin(current_user)

    vocabulary = db.query(Vocabulary).filter(
        Vocabulary.id == vocabulary_id
    ).first()

    if not vocabulary:
        raise HTTPException(
            status_code=404,
            detail="Vocabulary not found"
        )

    update_data = data.model_dump(exclude_unset=True)

    # Xử lý thay đổi danh sách chủ đề
    if "topic_ids" in update_data or "topic_id" in update_data:

        if "topic_ids" in update_data:
            topic_ids = update_data["topic_ids"] or []
        else:
            topic_ids = []

        # Hỗ trợ code cũ chỉ gửi topic_id
        if "topic_id" in update_data:
            old_topic_id = update_data["topic_id"]

            if old_topic_id is not None:
                topic_ids.append(old_topic_id)

        topics = get_valid_topics(db, topic_ids)

        vocabulary.topics = topics

        # Đồng bộ cột topic_id cũ
        vocabulary.topic_id = topics[0].id if topics else None

    # Chỉ cập nhật các trường thông tin từ vựng
    update_data.pop("topic_ids", None)
    update_data.pop("topic_id", None)

    for key, value in update_data.items():
        if key == "word" and value is not None:
            value = value.strip()

            if not value:
                raise HTTPException(
                    status_code=400,
                    detail="Word cannot be empty"
                )

        setattr(vocabulary, key, value)

    db.commit()
    db.refresh(vocabulary)

    return vocabulary


# 6. Xóa từ vựng
@router.delete("/{vocabulary_id}")
def delete_vocabulary(
    vocabulary_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    check_admin(current_user)

    vocabulary = db.query(Vocabulary).filter(
        Vocabulary.id == vocabulary_id
    ).first()

    if not vocabulary:
        raise HTTPException(
            status_code=404,
            detail="Vocabulary not found"
        )

    db.delete(vocabulary)
    db.commit()

    return {
        "message": "Vocabulary deleted successfully"
    }
