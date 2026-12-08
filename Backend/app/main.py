
from fastapi import FastAPI

from app.routers import (
    health,
    auth,
    vocabulary,
    topics,
    review,
    statistics,
    classroom,
    my_topics,
    projects
)


app = FastAPI(
    title="English Vocabulary Learning App",
    description="API for English Vocabulary Learning Software",
    version="1.0.0"
)


@app.get("/")
def home():
    return {
        "message": "Welcome to English Vocabulary Learning App!",
        "status": "success"
    }


app.include_router(health.router)
app.include_router(auth.router)
app.include_router(vocabulary.router)
app.include_router(topics.router)
app.include_router(review.router)
app.include_router(statistics.router)
app.include_router(classroom.router)
app.include_router(my_topics.router)
app.include_router(projects.router)
