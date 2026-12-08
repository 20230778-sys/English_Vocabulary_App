
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.models.users import User
from app.models.vocabulary import Vocabulary
from app.models.user_topics import (
    UserTopic,
    UserCustomVocabulary,
    user_topic_vocabulary
)
from app.security.auth import get_current_user


router = APIRouter(
    prefix="/my-topics",
    tags=["My Topics"]
)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def get_owned_topic(db, topic_id, user_id):
    topic = db.query(UserTopic).filter(
        UserTopic.id == topic_id,
        UserTopic.user_id == user_id
    ).first()

    if not topic:
        raise HTTPException(
            status_code=404,
            detail="Topic not found or you do not own this topic"
        )

    return topic


# 1. Lấy danh sách chủ đề riêng
@router.get("/")
def get_my_topics(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    return db.query(UserTopic).filter(
        UserTopic.user_id == current_user.id
    ).order_by(UserTopic.id.desc()).all()


# 2. Tạo chủ đề riêng
@router.post("/", status_code=201)
def create_my_topic(
    data: dict,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    name = str(data.get("name", "")).strip()
    description = data.get("description")

    if not name:
        raise HTTPException(
            status_code=400,
            detail="Topic name is required"
        )

    if len(name) > 100:
        raise HTTPException(
            status_code=400,
            detail="Topic name must not exceed 100 characters"
        )

    existing = db.query(UserTopic).filter(
        UserTopic.user_id == current_user.id,
        UserTopic.name.ilike(name)
    ).first()

    if existing:
        raise HTTPException(
            status_code=400,
            detail="You already have a topic with this name"
        )

    topic = UserTopic(
        user_id=current_user.id,
        name=name,
        description=description
    )

    db.add(topic)
    db.commit()
    db.refresh(topic)

    return topic


# 3. Xóa chủ đề riêng
@router.delete("/{topic_id}")
def delete_my_topic(
    topic_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    topic = get_owned_topic(
        db, topic_id, current_user.id
    )

    db.execute(
        user_topic_vocabulary.delete().where(
            user_topic_vocabulary.c.topic_id == topic_id
        )
    )

    db.query(UserCustomVocabulary).filter(
        UserCustomVocabulary.topic_id == topic_id,
        UserCustomVocabulary.user_id == current_user.id
    ).delete(synchronize_session=False)

    db.delete(topic)
    db.commit()

    return {"message": "Personal topic deleted successfully"}


# 4. Xem từ vựng trong chủ đề riêng
@router.get("/{topic_id}/vocabulary")
def get_my_topic_vocabulary(
    topic_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    get_owned_topic(db, topic_id, current_user.id)

    # Từ được chọn từ thư viện chung
    shared_words = (
        db.query(Vocabulary)
        .join(
            user_topic_vocabulary,
            Vocabulary.id == user_topic_vocabulary.c.vocabulary_id
        )
        .filter(
            user_topic_vocabulary.c.topic_id == topic_id
        )
        .order_by(Vocabulary.id)
        .all()
    )

    results = []

    for word in shared_words:
        results.append({
            "id": word.id,
            "word": word.word,
            "phonetic": word.phonetic,
            "part_of_speech": word.part_of_speech,
            "meaning": word.meaning,
            "example": word.example,
            "example_meaning": word.example_meaning,
            "audio_url": word.audio_url,
            "source": "library"
        })

    # Từ do người dùng tự tạo
    custom_words = db.query(UserCustomVocabulary).filter(
        UserCustomVocabulary.topic_id == topic_id,
        UserCustomVocabulary.user_id == current_user.id
    ).order_by(UserCustomVocabulary.id).all()

    for word in custom_words:
        results.append({
            "id": f"custom-{word.id}",
            "word": word.word,
            "phonetic": word.phonetic,
            "part_of_speech": word.part_of_speech,
            "meaning": word.meaning,
            "example": word.example,
            "example_meaning": word.example_meaning,
            "audio_url": word.audio_url,
            "source": "custom"
        })

    return results


# 5. Thêm từ đã có trong thư viện vào chủ đề riêng
@router.post("/{topic_id}/vocabulary/existing", status_code=201)
def add_existing_vocabulary(
    topic_id: int,
    data: dict,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    get_owned_topic(db, topic_id, current_user.id)

    vocabulary_id = data.get("vocabulary_id")

    if not vocabulary_id:
        raise HTTPException(
            status_code=400,
            detail="vocabulary_id is required"
        )

    word = db.query(Vocabulary).filter(
        Vocabulary.id == vocabulary_id
    ).first()

    if not word:
        raise HTTPException(
            status_code=404,
            detail="Vocabulary not found"
        )

    existing = db.execute(
        user_topic_vocabulary.select().where(
            user_topic_vocabulary.c.topic_id == topic_id,
            user_topic_vocabulary.c.vocabulary_id == vocabulary_id
        )
    ).first()

    if existing:
        raise HTTPException(
            status_code=400,
            detail="This word is already in your topic"
        )

    db.execute(
        user_topic_vocabulary.insert().values(
            topic_id=topic_id,
            vocabulary_id=vocabulary_id
        )
    )

    db.commit()

    return {"message": "Vocabulary added successfully"}


# 6. Tự tạo từ vựng trong chủ đề riêng
@router.post("/{topic_id}/vocabulary/custom", status_code=201)
def create_custom_vocabulary(
    topic_id: int,
    data: dict,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    get_owned_topic(db, topic_id, current_user.id)

    word = str(data.get("word", "")).strip()
    meaning = str(data.get("meaning", "")).strip()

    if not word or not meaning:
        raise HTTPException(
            status_code=400,
            detail="Word and meaning are required"
        )

    if len(word) > 100:
        raise HTTPException(
            status_code=400,
            detail="Word must not exceed 100 characters"
        )

    custom_word = UserCustomVocabulary(
        topic_id=topic_id,
        user_id=current_user.id,
        word=word,
        phonetic=data.get("phonetic"),
        part_of_speech=data.get("part_of_speech"),
        meaning=meaning,
        example=data.get("example"),
        example_meaning=data.get("example_meaning"),
        audio_url=data.get("audio_url")
    )

    db.add(custom_word)
    db.commit()
    db.refresh(custom_word)

    return {
        "id": f"custom-{custom_word.id}",
        "word": custom_word.word,
        "phonetic": custom_word.phonetic,
        "part_of_speech": custom_word.part_of_speech,
        "meaning": custom_word.meaning,
        "example": custom_word.example,
        "example_meaning": custom_word.example_meaning,
        "audio_url": custom_word.audio_url,
        "source": "custom"
    }
