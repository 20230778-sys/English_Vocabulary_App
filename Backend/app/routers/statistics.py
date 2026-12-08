from datetime import datetime, timezone, timedelta, date
from zoneinfo import ZoneInfo
from datetime import datetime, timezone

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.models.users import User
from app.models.vocabulary import Vocabulary
from app.models.user_vocabulary import UserVocabulary
from app.models.review_history import ReviewHistory
from app.security.auth import get_current_user
from app.schemas.statistics import StatisticsResponse


router = APIRouter(
    prefix="/statistics",
    tags=["Statistics"]
)


# Kết nối database
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


# Lấy thống kê học tập của người dùng
@router.get("/", response_model=StatisticsResponse)
def get_statistics(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    now = datetime.now(timezone.utc)

    # Tổng số từ vựng trong hệ thống
    total_words = db.query(Vocabulary).count()

    # Số từ người dùng đã bắt đầu học
    learned_words = db.query(UserVocabulary).filter(
        UserVocabulary.user_id == current_user.id
    ).count()

    # Số từ mới chưa học
    new_words = total_words - learned_words

    # Số từ đã đến hạn ôn tập
    due_words = db.query(UserVocabulary).filter(
        UserVocabulary.user_id == current_user.id,
        UserVocabulary.next_review_date <= now
    ).count()

    # Tổng số lượt ôn tập
    total_reviews = db.query(ReviewHistory).filter(
        ReviewHistory.user_id == current_user.id
    ).count()

    return {
        "total_words": total_words,
        "learned_words": learned_words,
        "new_words": new_words,
        "due_words": due_words,
        "total_reviews": total_reviews
    }


# Lịch sử hoạt động, chuỗi ngày học và thành tựu
@router.get("/activity")
def get_learning_activity(
    days: int = 30,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    vn_tz = ZoneInfo("Asia/Ho_Chi_Minh")
    today = datetime.now(vn_tz).date()

    days = max(7, min(days, 90))
    start_date = today - timedelta(days=days - 1)

    # Lấy toàn bộ lịch sử Review của tài khoản
    history = (
        db.query(ReviewHistory)
        .filter(ReviewHistory.user_id == current_user.id)
        .order_by(ReviewHistory.review_date.asc())
        .all()
    )

    daily_counts = {}
    quality_counts = {
        "Forgot": 0,
        "Hard": 0,
        "Good": 0,
        "Easy": 0
    }

    active_dates = set()

    for item in history:
        review_time = item.review_date

        if review_time.tzinfo is None:
            review_time = review_time.replace(tzinfo=timezone.utc)

        local_date = review_time.astimezone(vn_tz).date()

        active_dates.add(local_date)
        daily_counts[local_date] = daily_counts.get(local_date, 0) + 1

        if item.quality <= 2:
            quality_counts["Forgot"] += 1
        elif item.quality == 3:
            quality_counts["Hard"] += 1
        elif item.quality == 4:
            quality_counts["Good"] += 1
        elif item.quality >= 5:
            quality_counts["Easy"] += 1

    # Biểu đồ hoạt động theo ngày
    daily_activity = []

    for offset in range(days):
        current_date = start_date + timedelta(days=offset)

        daily_activity.append({
            "date": current_date.isoformat(),
            "reviews": daily_counts.get(current_date, 0)
        })

    # Tính Best Streak
    sorted_dates = sorted(active_dates)
    best_streak = 0
    streak = 0
    previous_date = None

    for current_date in sorted_dates:
        if previous_date is not None and (
            current_date - previous_date
        ).days == 1:
            streak += 1
        else:
            streak = 1

        best_streak = max(best_streak, streak)
        previous_date = current_date

    # Tính Current Streak
    current_streak = 0

    if active_dates:
        latest_date = max(active_dates)

        if (today - latest_date).days <= 1:
            check_date = latest_date

            while check_date in active_dates:
                current_streak += 1
                check_date -= timedelta(days=1)

    total_reviews = len(history)
    active_days = len(active_dates)

    # Thành tựu
    achievements = [
        {
            "id": "first_review",
            "title": "First Review",
            "description": "Complete your first review",
            "unlocked": total_reviews >= 1,
            "progress": min(total_reviews, 1),
            "target": 1
        },
        {
            "id": "streak_3",
            "title": "3-Day Streak",
            "description": "Study 3 days in a row",
            "unlocked": best_streak >= 3,
            "progress": min(best_streak, 3),
            "target": 3
        },
        {
            "id": "streak_7",
            "title": "7-Day Streak",
            "description": "Study 7 days in a row",
            "unlocked": best_streak >= 7,
            "progress": min(best_streak, 7),
            "target": 7
        },
        {
            "id": "reviews_100",
            "title": "100 Reviews",
            "description": "Complete 100 reviews",
            "unlocked": total_reviews >= 100,
            "progress": min(total_reviews, 100),
            "target": 100
        },
        {
            "id": "reviews_500",
            "title": "Review Master",
            "description": "Complete 500 reviews",
            "unlocked": total_reviews >= 500,
            "progress": min(total_reviews, 500),
            "target": 500
        }
    ]

    return {
        "daily_activity": daily_activity,
        "current_streak": current_streak,
        "best_streak": best_streak,
        "active_days": active_days,
        "total_reviews": total_reviews,
        "quality_counts": quality_counts,
        "achievements": achievements
    }

