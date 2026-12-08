from fastapi import APIRouter

from app.database import test_database_connection


router = APIRouter()


# Kiểm tra Backend
@router.get("/health")
def check_health():
    return {
        "status": "success",
        "message": "Backend is running normally"
    }


# Kiểm tra kết nối Database
@router.get("/db-test")
def check_database():
    try:
        result = test_database_connection()

        return {
            "status": "success",
            "message": "Database connected successfully",
            "result": result
        }

    except Exception as error:
        return {
            "status": "error",
            "message": str(error)
        }