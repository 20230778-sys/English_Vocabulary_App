
import secrets

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.database import SessionLocal

from app.models.classroom import (
    StudyClass,
    ClassMember,
    ClassVocabularySet,
    ClassCustomVocabulary
)

from app.models.users import User
from app.models.topics import Topic

from app.schemas.classroom import (
    ClassCreate,
    ClassJoin,
    ClassResponse,
    ClassMemberResponse,
    ClassVocabularyCreate,
    ClassVocabularyResponse,
    ClassCustomVocabularyCreate,
    ClassCustomVocabularyUpdate,
    ClassCustomVocabularyResponse
)

from app.security.auth import get_current_user


router = APIRouter(
    prefix="/classes",
    tags=["Classes"]
)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


# ==========================================
# HÀM HỖ TRỢ
# ==========================================

# Tìm lớp học
def get_class_or_404(db: Session, class_id: int):
    study_class = db.query(StudyClass).filter(
        StudyClass.id == class_id
    ).first()

    if not study_class:
        raise HTTPException(
            status_code=404,
            detail="Class not found"
        )

    return study_class


# Kiểm tra người dùng có thuộc lớp không
def check_member(db: Session, class_id: int, user_id: int):
    member = db.query(ClassMember).filter(
        ClassMember.class_id == class_id,
        ClassMember.user_id == user_id
    ).first()

    if not member:
        raise HTTPException(
            status_code=403,
            detail="You are not a member of this class"
        )

    return member


# Kiểm tra quyền giáo viên
def check_teacher(db: Session, class_id: int, user_id: int):
    member = check_member(db, class_id, user_id)

    if member.role != "teacher":
        raise HTTPException(
            status_code=403,
            detail="Only teachers can perform this action"
        )

    return member


# ==========================================
# 1. TẠO LỚP HỌC
# ==========================================

@router.post(
    "/",
    response_model=ClassResponse,
    status_code=status.HTTP_201_CREATED
)
def create_class(
    data: ClassCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    name = data.name.strip()

    if not name:
        raise HTTPException(
            status_code=400,
            detail="Class name cannot be empty"
        )

    while True:
        code = "EV" + secrets.token_hex(3).upper()

        existing = db.query(StudyClass).filter(
            StudyClass.code == code
        ).first()

        if not existing:
            break

    new_class = StudyClass(
        name=name,
        description=data.description,
        code=code,
        owner_id=current_user.id
    )

    db.add(new_class)
    db.flush()

    owner_member = ClassMember(
        class_id=new_class.id,
        user_id=current_user.id,
        role="teacher"
    )

    db.add(owner_member)
    db.commit()
    db.refresh(new_class)

    return new_class


# ==========================================
# 2. LẤY DANH SÁCH LỚP CỦA NGƯỜI DÙNG
# ==========================================

@router.get("/", response_model=list[ClassResponse])
def get_my_classes(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    return (
        db.query(StudyClass)
        .join(
            ClassMember,
            StudyClass.id == ClassMember.class_id
        )
        .filter(ClassMember.user_id == current_user.id)
        .order_by(StudyClass.id.desc())
        .all()
    )


# ==========================================
# 3. XEM CHI TIẾT LỚP
# ==========================================

@router.get("/{class_id}", response_model=ClassResponse)
def get_class_detail(
    class_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    study_class = get_class_or_404(db, class_id)

    check_member(
        db,
        class_id,
        current_user.id
    )

    return study_class


# ==========================================
# 4. THAM GIA LỚP BẰNG MÃ
# ==========================================

@router.post("/join", response_model=ClassResponse)
def join_class(
    data: ClassJoin,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    code = data.code.strip().upper()

    study_class = db.query(StudyClass).filter(
        StudyClass.code == code
    ).first()

    if not study_class:
        raise HTTPException(
            status_code=404,
            detail="Invalid class code"
        )

    existing_member = db.query(ClassMember).filter(
        ClassMember.class_id == study_class.id,
        ClassMember.user_id == current_user.id
    ).first()

    if existing_member:
        raise HTTPException(
            status_code=400,
            detail="You have already joined this class"
        )

    new_member = ClassMember(
        class_id=study_class.id,
        user_id=current_user.id,
        role="student"
    )

    db.add(new_member)
    db.commit()

    return study_class


# ==========================================
# 5. LẤY DANH SÁCH THÀNH VIÊN TRONG LỚP
# ==========================================

@router.get(
    "/{class_id}/members",
    response_model=list[ClassMemberResponse]
)
def get_class_members(
    class_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    # Kiểm tra lớp tồn tại
    get_class_or_404(db, class_id)

    # Kiểm tra người xem có thuộc lớp không
    check_member(db, class_id, current_user.id)

    # Lấy danh sách thành viên và thông tin tài khoản
    members = (
        db.query(
            ClassMember.id,
            ClassMember.user_id,
            User.full_name,
            User.email,
            ClassMember.role,
            ClassMember.joined_at
        )
        .join(
            User,
            User.id == ClassMember.user_id
        )
        .filter(
            ClassMember.class_id == class_id
        )
        .order_by(
            ClassMember.joined_at.asc()
        )
        .all()
    )

    return [
        {
            "id": member.id,
            "user_id": member.user_id,
            "full_name": member.full_name,
            "email": member.email,
            "role": member.role,
            "joined_at": member.joined_at
        }
        for member in members
    ]
# ==========================================
# 5. THÊM CHỦ ĐỀ TỪ VỰNG VÀO LỚP
# ==========================================

@router.post(
    "/{class_id}/vocabulary-sets",
    response_model=ClassVocabularyResponse,
    status_code=status.HTTP_201_CREATED
)
def add_vocabulary_set(
    class_id: int,
    data: ClassVocabularyCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    get_class_or_404(db, class_id)

    check_teacher(
        db,
        class_id,
        current_user.id
    )

    topic = db.query(Topic).filter(
        Topic.id == data.topic_id
    ).first()

    if not topic:
        raise HTTPException(
            status_code=404,
            detail="Topic not found"
        )

    existing = db.query(ClassVocabularySet).filter(
        ClassVocabularySet.class_id == class_id,
        ClassVocabularySet.topic_id == data.topic_id
    ).first()

    if existing:
        raise HTTPException(
            status_code=400,
            detail="This vocabulary set has already been added"
        )

    new_set = ClassVocabularySet(
        class_id=class_id,
        topic_id=data.topic_id,
        added_by_id=current_user.id
    )

    db.add(new_set)
    db.commit()
    db.refresh(new_set)

    return new_set


# ==========================================
# 6. LẤY DANH SÁCH CHỦ ĐỀ TRONG LỚP
# ==========================================

@router.get(
    "/{class_id}/vocabulary-sets",
    response_model=list[ClassVocabularyResponse]
)
def get_class_vocabulary_sets(
    class_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    get_class_or_404(db, class_id)

    check_member(
        db,
        class_id,
        current_user.id
    )

    return (
        db.query(ClassVocabularySet)
        .filter(ClassVocabularySet.class_id == class_id)
        .order_by(ClassVocabularySet.id.desc())
        .all()
    )


# ==========================================
# 7. THÊM TỪ VỰNG RIÊNG VÀO LỚP
# ==========================================

@router.post(
    "/{class_id}/custom-vocabulary",
    response_model=ClassCustomVocabularyResponse,
    status_code=status.HTTP_201_CREATED
)
def add_class_custom_vocabulary(
    class_id: int,
    data: ClassCustomVocabularyCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    get_class_or_404(db, class_id)

    check_teacher(
        db,
        class_id,
        current_user.id
    )

    word = data.word.strip()
    meaning = data.meaning.strip()

    if not word or not meaning:
        raise HTTPException(
            status_code=400,
            detail="Word and meaning cannot be empty"
        )

    existing = db.query(ClassCustomVocabulary).filter(
        ClassCustomVocabulary.class_id == class_id,
        ClassCustomVocabulary.word.ilike(word)
    ).first()

    if existing:
        raise HTTPException(
            status_code=400,
            detail="This word already exists in the class"
        )

    new_word = ClassCustomVocabulary(
        class_id=class_id,
        word=word,
        meaning=meaning,
        phonetic=data.phonetic,
        part_of_speech=data.part_of_speech,
        example=data.example,
        example_meaning=data.example_meaning,
        added_by_id=current_user.id
    )

    db.add(new_word)
    db.commit()
    db.refresh(new_word)

    return new_word


# ==========================================
# 8. LẤY DANH SÁCH TỪ VỰNG RIÊNG CỦA LỚP
# ==========================================

@router.get(
    "/{class_id}/custom-vocabulary",
    response_model=list[ClassCustomVocabularyResponse]
)
def get_class_custom_vocabulary(
    class_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    get_class_or_404(db, class_id)

    check_member(
        db,
        class_id,
        current_user.id
    )

    return (
        db.query(ClassCustomVocabulary)
        .filter(ClassCustomVocabulary.class_id == class_id)
        .order_by(ClassCustomVocabulary.id.desc())
        .all()
    )


# ==========================================
# 9. SỬA TỪ VỰNG RIÊNG CỦA LỚP
# ==========================================

@router.put(
    "/{class_id}/custom-vocabulary/{word_id}",
    response_model=ClassCustomVocabularyResponse
)
def update_class_custom_vocabulary(
    class_id: int,
    word_id: int,
    data: ClassCustomVocabularyUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    get_class_or_404(db, class_id)

    check_teacher(
        db,
        class_id,
        current_user.id
    )

    custom_word = db.query(ClassCustomVocabulary).filter(
        ClassCustomVocabulary.id == word_id,
        ClassCustomVocabulary.class_id == class_id
    ).first()

    if not custom_word:
        raise HTTPException(
            status_code=404,
            detail="Vocabulary word not found"
        )

    word = data.word.strip()
    meaning = data.meaning.strip()

    if not word or not meaning:
        raise HTTPException(
            status_code=400,
            detail="Word and meaning cannot be empty"
        )

    duplicate = db.query(ClassCustomVocabulary).filter(
        ClassCustomVocabulary.class_id == class_id,
        ClassCustomVocabulary.word.ilike(word),
        ClassCustomVocabulary.id != word_id
    ).first()

    if duplicate:
        raise HTTPException(
            status_code=400,
            detail="This word already exists in the class"
        )

    custom_word.word = word
    custom_word.meaning = meaning
    custom_word.phonetic = data.phonetic
    custom_word.part_of_speech = data.part_of_speech
    custom_word.example = data.example
    custom_word.example_meaning = data.example_meaning

    db.commit()
    db.refresh(custom_word)

    return custom_word


# ==========================================
# 10. XÓA TỪ VỰNG RIÊNG CỦA LỚP
# ==========================================

@router.delete(
    "/{class_id}/custom-vocabulary/{word_id}",
    status_code=status.HTTP_204_NO_CONTENT
)
def delete_class_custom_vocabulary(
    class_id: int,
    word_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    get_class_or_404(db, class_id)

    check_teacher(
        db,
        class_id,
        current_user.id
    )

    custom_word = db.query(ClassCustomVocabulary).filter(
        ClassCustomVocabulary.id == word_id,
        ClassCustomVocabulary.class_id == class_id
    ).first()

    if not custom_word:
        raise HTTPException(
            status_code=404,
            detail="Vocabulary word not found"
        )

    db.delete(custom_word)
    db.commit()

    return None
