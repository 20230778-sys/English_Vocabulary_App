from datetime import datetime
from pydantic import BaseModel, ConfigDict, Field


# ==========================================
# TẠO LỚP HỌC
# ==========================================

class ClassCreate(BaseModel):
    name: str = Field(min_length=1, max_length=150)
    description: str | None = None


# ==========================================
# THAM GIA LỚP BẰNG MÃ
# ==========================================

class ClassJoin(BaseModel):
    code: str = Field(min_length=1, max_length=20)


# ==========================================
# THÔNG TIN LỚP HỌC
# ==========================================

class ClassResponse(BaseModel):
    id: int
    name: str
    description: str | None
    code: str
    owner_id: int

    model_config = ConfigDict(from_attributes=True)


# ==========================================
# THÊM CHỦ ĐỀ TỪ VỰNG VÀO LỚP
# ==========================================

class ClassVocabularyCreate(BaseModel):
    topic_id: int = Field(gt=0)


# ==========================================
# THÔNG TIN CHỦ ĐỀ ĐƯỢC CHIA SẺ
# ==========================================

class ClassVocabularyResponse(BaseModel):
    id: int
    class_id: int
    topic_id: int
    added_by_id: int

    model_config = ConfigDict(from_attributes=True)


# ==========================================
# THÊM TỪ VỰNG RIÊNG CHO LỚP
# ==========================================

class ClassCustomVocabularyCreate(BaseModel):
    word: str = Field(min_length=1, max_length=150)
    meaning: str = Field(min_length=1)
    phonetic: str | None = Field(default=None, max_length=100)
    part_of_speech: str | None = Field(default=None, max_length=50)
    example: str | None = None
    example_meaning: str | None = None


# ==========================================
# CẬP NHẬT TỪ VỰNG RIÊNG CỦA LỚP
# ==========================================

class ClassCustomVocabularyUpdate(BaseModel):
    word: str = Field(min_length=1, max_length=150)
    meaning: str = Field(min_length=1)
    phonetic: str | None = Field(default=None, max_length=100)
    part_of_speech: str | None = Field(default=None, max_length=50)
    example: str | None = None
    example_meaning: str | None = None


# ==========================================
# THÔNG TIN TỪ VỰNG RIÊNG CỦA LỚP
# ==========================================

class ClassCustomVocabularyResponse(BaseModel):
    id: int
    class_id: int
    word: str
    meaning: str
    phonetic: str | None
    part_of_speech: str | None
    example: str | None
    example_meaning: str | None
    added_by_id: int

    model_config = ConfigDict(from_attributes=True)

# ==========================================
# DANH SÁCH THÀNH VIÊN TRONG LỚP
# ==========================================

class ClassMemberResponse(BaseModel):
    id: int
    user_id: int
    full_name: str
    email: str
    role: str
    joined_at: datetime

    model_config = ConfigDict(from_attributes=True)
