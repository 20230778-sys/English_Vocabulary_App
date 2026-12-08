
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.models.topics import Topic
from app.schemas.topics import TopicCreate, TopicUpdate, TopicResponse
from app.security.auth import get_current_user
from app.models.users import User


router = APIRouter(
    prefix="/topics",
    tags=["Topics"]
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
            status_code=403,
            detail="Admin permission required"
        )


# 1. Lấy danh sách chủ đề
@router.get("/", response_model=list[TopicResponse])
def get_topics(db: Session = Depends(get_db)):
    return db.query(Topic).order_by(Topic.id).all()


# 2. Xem chi tiết chủ đề
@router.get("/{topic_id}", response_model=TopicResponse)
def get_topic(topic_id: int, db: Session = Depends(get_db)):
    topic = db.query(Topic).filter(Topic.id == topic_id).first()

    if not topic:
        raise HTTPException(status_code=404, detail="Topic not found")

    return topic


# 3. Thêm chủ đề (Admin)
@router.post("/", response_model=TopicResponse, status_code=201)
def create_topic(
    data: TopicCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    check_admin(current_user)

    existing_topic = db.query(Topic).filter(
        Topic.name == data.name
    ).first()

    if existing_topic:
        raise HTTPException(
            status_code=400,
            detail="Topic already exists"
        )

    new_topic = Topic(**data.model_dump())

    db.add(new_topic)
    db.commit()
    db.refresh(new_topic)

    return new_topic


# 4. Cập nhật chủ đề (Admin)
@router.put("/{topic_id}", response_model=TopicResponse)
def update_topic(
    topic_id: int,
    data: TopicUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    check_admin(current_user)

    topic = db.query(Topic).filter(Topic.id == topic_id).first()

    if not topic:
        raise HTTPException(status_code=404, detail="Topic not found")

    update_data = data.model_dump(exclude_unset=True)

    if "name" in update_data:
        existing_topic = db.query(Topic).filter(
            Topic.name == update_data["name"],
            Topic.id != topic_id
        ).first()

        if existing_topic:
            raise HTTPException(
                status_code=400,
                detail="Topic name already exists"
            )

    for key, value in update_data.items():
        setattr(topic, key, value)

    db.commit()
    db.refresh(topic)

    return topic


# 5. Xóa chủ đề (Admin)
@router.delete("/{topic_id}")
def delete_topic(
    topic_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    check_admin(current_user)

    topic = db.query(Topic).filter(Topic.id == topic_id).first()

    if not topic:
        raise HTTPException(status_code=404, detail="Topic not found")

    db.delete(topic)
    db.commit()

    return {"message": "Topic deleted successfully"}
