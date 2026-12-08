from datetime import datetime, timedelta, timezone
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from sqlalchemy import or_
from app.database import SessionLocal
from app.models.users import User
from app.models.vocabulary import Vocabulary
from app.models.user_vocabulary import UserVocabulary
from app.models.review_history import ReviewHistory
from app.schemas.review import ReviewRequest, ReviewResponse
from app.security.auth import get_current_user


router = APIRouter(
    prefix="/review",
    tags=["Spaced Repetition"]
)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


# ==================================================
# 1. THUẬT TOÁN SM-2
# ==================================================

def calculate_sm2(quality, repetitions, interval, ease_factor):

    # Cập nhật hệ số dễ nhớ
    ease_factor = ease_factor + (
        0.1 - (5 - quality) * (
            0.08 + (5 - quality) * 0.02
        )
    )

    ease_factor = max(1.3, ease_factor)

    # Nếu nhớ kém, đặt lại số lần lặp
    if quality < 3:
        repetitions = 0
        interval = 1

    else:
        repetitions += 1

        if repetitions == 1:
            interval = 1

        elif repetitions == 2:
            interval = 6

        else:
            interval = round(interval * ease_factor)

    return repetitions, interval, ease_factor


# ==================================================
# 2. GỬI KẾT QUẢ ÔN TẬP
# ==================================================

@router.post("/", response_model=ReviewResponse)
def submit_review(
    data: ReviewRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):

    # Kiểm tra từ vựng
    vocabulary = db.query(Vocabulary).filter(
        Vocabulary.id == data.vocabulary_id
    ).first()

    if not vocabulary:
        raise HTTPException(
            status_code=404,
            detail="Vocabulary not found"
        )

    # Tìm tiến trình học của người dùng hiện tại
    progress = db.query(UserVocabulary).filter(
        UserVocabulary.user_id == current_user.id,
        UserVocabulary.vocabulary_id == data.vocabulary_id
    ).first()

    # Nếu chưa có tiến trình thì tạo mới
    if not progress:
        progress = UserVocabulary(
            user_id=current_user.id,
            vocabulary_id=data.vocabulary_id,
            repetitions=0,
            interval=0,
            ease_factor=2.5
        )

    db.add(progress)
    db.flush()

    # Tính toán thuật toán SM-2
    repetitions, interval, ease_factor = calculate_sm2(
        data.quality,
        progress.repetitions,
        progress.interval,
        progress.ease_factor
    )

    # Tính ngày ôn tập tiếp theo
    now = datetime.now(timezone.utc)
    next_review = now + timedelta(days=interval)

    # Cập nhật tiến trình học
    progress.repetitions = repetitions
    progress.interval = interval
    progress.ease_factor = ease_factor
    progress.last_review_date = now
    progress.next_review_date = next_review

    # Lưu lịch sử ôn tập
    history = ReviewHistory(
        user_id=current_user.id,
        vocabulary_id=data.vocabulary_id,
        quality=data.quality
    )

    db.add(history)
    db.commit()
    db.refresh(progress)

    return {
        "vocabulary_id": data.vocabulary_id,
        "quality": data.quality,
        "repetitions": progress.repetitions,
        "interval": progress.interval,
        "ease_factor": progress.ease_factor,
        "next_review_date": progress.next_review_date,
        "message": "Review completed successfully"
    }


# ==================================================
# 3. ĐÁNH DẤU TỪ BẮT ĐẦU HỌC
# ==================================================

@router.post("/start/{vocabulary_id}")
def start_learning_vocabulary(
    vocabulary_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    # Kiểm tra từ vựng có tồn tại không
    vocabulary = db.query(Vocabulary).filter(
        Vocabulary.id == vocabulary_id
    ).first()

    if not vocabulary:
        raise HTTPException(
            status_code=404,
            detail="Vocabulary not found"
        )

    # Kiểm tra người dùng đã bắt đầu học từ này chưa
    progress = db.query(UserVocabulary).filter(
        UserVocabulary.user_id == current_user.id,
        UserVocabulary.vocabulary_id == vocabulary_id
    ).first()

    # Chỉ tạo tiến trình nếu đây là từ mới
    started = False

    if not progress:
        progress = UserVocabulary(
            user_id=current_user.id,
            vocabulary_id=vocabulary_id,
            repetitions=0,
            interval=0,
            ease_factor=2.5
        )

        db.add(progress)
        db.commit()
        started = True

    # Đếm tổng số từ đã bắt đầu học
    total_started = db.query(UserVocabulary).filter(
        UserVocabulary.user_id == current_user.id
    ).count()

    return {
        "vocabulary_id": vocabulary_id,
        "started": started,
        "total_started": total_started,
        "message": (
            "Vocabulary started successfully"
            if started else
            "Vocabulary was already started"
        )
    }

# ==================================================
# 4. ĐẾM SỐ TỪ ĐÃ BẮT ĐẦU HỌC
# ==================================================

@router.get("/progress-count")
def get_progress_count(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):

    total_started = db.query(UserVocabulary).filter(
        UserVocabulary.user_id == current_user.id
    ).count()

    return {
        "total_started": total_started
    }

# ==================================================
# 5. LẤY DANH SÁCH TỪ ĐẾN HẠN ÔN TẬP
# ==================================================

@router.get("/due")
def get_due_vocabulary(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    now = datetime.now(timezone.utc)

    due_words = (
        db.query(Vocabulary)
        .join(
            UserVocabulary,
            Vocabulary.id == UserVocabulary.vocabulary_id
        )
        .filter(
            UserVocabulary.user_id == current_user.id,
            or_(
                UserVocabulary.next_review_date.is_(None),
                UserVocabulary.next_review_date <= now
            )
        )
        .order_by(
            UserVocabulary.next_review_date.asc()
        )
        .all()
    )

    return due_words


# ==================================================
# 5. LẤY DANH SÁCH TỪ ĐÃ GHI NHỚ
# ==================================================

@router.get("/mastered")
def get_mastered_vocabulary(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    mastered_words = (
        db.query(Vocabulary)
        .join(
            UserVocabulary,
            Vocabulary.id == UserVocabulary.vocabulary_id
        )
        .filter(
            UserVocabulary.user_id == current_user.id,
            UserVocabulary.repetitions >= 1
        )
        .order_by(Vocabulary.word)
        .all()
    )

    return mastered_words
