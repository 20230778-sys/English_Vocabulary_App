import os

from dotenv import load_dotenv
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from app.models.base import Base

load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL")

if not DATABASE_URL:
    raise ValueError("DATABASE_URL not found in .env file")


# Tạo kết nối đến PostgreSQL
engine = create_engine(
    DATABASE_URL,
    pool_pre_ping=True
)


# Tạo phiên làm việc với database
SessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine
)


# Kiểm tra kết nối database
def test_database_connection():
    with engine.connect() as connection:
        result = connection.execute(text("SELECT 1"))
        return result.scalar()


# Tạo các bảng dữ liệu
def create_tables():
    import app.models

    Base.metadata.create_all(bind=engine)