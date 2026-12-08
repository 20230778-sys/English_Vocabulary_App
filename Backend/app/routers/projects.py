
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.models.users import User
from app.models.projects import (
    Project,
    ProjectTopic,
    ProjectVocabulary
)
from app.security.auth import get_current_user


router = APIRouter(
    prefix="/projects",
    tags=["My Projects"]
)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def get_owned_project(db, project_id, user_id):
    project = db.query(Project).filter(
        Project.id == project_id,
        Project.user_id == user_id
    ).first()

    if not project:
        raise HTTPException(
            status_code=404,
            detail="Project not found"
        )

    return project


def get_owned_topic(db, project_id, topic_id, user_id):
    project = get_owned_project(db, project_id, user_id)

    topic = db.query(ProjectTopic).filter(
        ProjectTopic.id == topic_id,
        ProjectTopic.project_id == project.id
    ).first()

    if not topic:
        raise HTTPException(
            status_code=404,
            detail="Topic not found"
        )

    return topic


def get_owned_word(db, project_id, word_id, user_id):
    project = get_owned_project(db, project_id, user_id)

    word = db.query(ProjectVocabulary).filter(
        ProjectVocabulary.id == word_id,
        ProjectVocabulary.project_id == project.id
    ).first()

    if not word:
        raise HTTPException(
            status_code=404,
            detail="Vocabulary not found"
        )

    return word


def project_to_dict(project):
    return {
        "id": project.id,
        "name": project.name,
        "description": project.description,
        "created_at": project.created_at
    }


def topic_to_dict(topic):
    return {
        "id": topic.id,
        "project_id": topic.project_id,
        "name": topic.name,
        "description": topic.description,
        "created_at": topic.created_at
    }


def word_to_dict(word):
    return {
        "id": word.id,
        "project_id": word.project_id,
        "project_topic_id": word.project_topic_id,
        "word": word.word,
        "phonetic": word.phonetic,
        "part_of_speech": word.part_of_speech,
        "meaning": word.meaning,
        "example": word.example,
        "example_meaning": word.example_meaning,
        "audio_url": word.audio_url,
        "source_vocabulary_id": None
    }


# ==================================================
# PROJECT CRUD
# ==================================================

@router.get("/")
def get_projects(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    projects = db.query(Project).filter(
        Project.user_id == current_user.id
    ).order_by(Project.created_at.desc()).all()

    return [project_to_dict(p) for p in projects]


@router.post("/", status_code=201)
def create_project(
    data: dict,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    name = str(data.get("name", "")).strip()
    description = data.get("description")

    if not name:
        raise HTTPException(400, "Project name is required")

    if len(name) > 100:
        raise HTTPException(400, "Project name is too long")

    existing = db.query(Project).filter(
        Project.user_id == current_user.id,
        Project.name.ilike(name)
    ).first()

    if existing:
        raise HTTPException(400, "Project name already exists")

    project = Project(
        user_id=current_user.id,
        name=name,
        description=description
    )

    db.add(project)
    db.commit()
    db.refresh(project)

    return project_to_dict(project)


@router.put("/{project_id}")
def update_project(
    project_id: int,
    data: dict,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    project = get_owned_project(
        db, project_id, current_user.id
    )

    name = str(data.get("name", project.name)).strip()

    if not name:
        raise HTTPException(400, "Project name is required")

    if len(name) > 100:
        raise HTTPException(400, "Project name is too long")

    duplicate = db.query(Project).filter(
        Project.user_id == current_user.id,
        Project.id != project_id,
        Project.name.ilike(name)
    ).first()

    if duplicate:
        raise HTTPException(400, "Project name already exists")

    project.name = name
    project.description = data.get(
        "description",
        project.description
    )

    db.commit()
    db.refresh(project)

    return project_to_dict(project)


@router.delete("/{project_id}")
def delete_project(
    project_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    project = get_owned_project(
        db, project_id, current_user.id
    )

    db.delete(project)
    db.commit()

    return {"message": "Project deleted successfully"}


# ==================================================
# PROJECT TOPICS
# ==================================================

@router.get("/{project_id}/topics")
def get_project_topics(
    project_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    get_owned_project(db, project_id, current_user.id)

    topics = db.query(ProjectTopic).filter(
        ProjectTopic.project_id == project_id
    ).order_by(ProjectTopic.created_at.desc()).all()

    return [topic_to_dict(t) for t in topics]


@router.post("/{project_id}/topics", status_code=201)
def create_project_topic(
    project_id: int,
    data: dict,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    get_owned_project(db, project_id, current_user.id)

    name = str(data.get("name", "")).strip()

    if not name:
        raise HTTPException(400, "Topic name is required")

    if len(name) > 100:
        raise HTTPException(400, "Topic name is too long")

    duplicate = db.query(ProjectTopic).filter(
        ProjectTopic.project_id == project_id,
        ProjectTopic.name.ilike(name)
    ).first()

    if duplicate:
        raise HTTPException(400, "Topic name already exists")

    topic = ProjectTopic(
        project_id=project_id,
        name=name,
        description=data.get("description")
    )

    db.add(topic)
    db.commit()
    db.refresh(topic)

    return topic_to_dict(topic)


@router.put("/{project_id}/topics/{topic_id}")
def update_project_topic(
    project_id: int,
    topic_id: int,
    data: dict,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    topic = get_owned_topic(
        db, project_id, topic_id, current_user.id
    )

    name = str(data.get("name", topic.name)).strip()

    if not name:
        raise HTTPException(400, "Topic name is required")

    duplicate = db.query(ProjectTopic).filter(
        ProjectTopic.project_id == project_id,
        ProjectTopic.id != topic_id,
        ProjectTopic.name.ilike(name)
    ).first()

    if duplicate:
        raise HTTPException(400, "Topic name already exists")

    topic.name = name
    topic.description = data.get(
        "description",
        topic.description
    )

    db.commit()
    db.refresh(topic)

    return topic_to_dict(topic)


@router.delete("/{project_id}/topics/{topic_id}")
def delete_project_topic(
    project_id: int,
    topic_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    topic = get_owned_topic(
        db, project_id, topic_id, current_user.id
    )

    db.delete(topic)
    db.commit()

    return {"message": "Topic deleted successfully"}


# ==================================================
# PROJECT VOCABULARY
# ==================================================

@router.get("/{project_id}/vocabulary")
def get_project_vocabulary(
    project_id: int,
    topic_id: int | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    get_owned_project(db, project_id, current_user.id)

    query = db.query(ProjectVocabulary).filter(
        ProjectVocabulary.project_id == project_id
    )

    if topic_id is not None:
        get_owned_topic(
            db, project_id, topic_id, current_user.id
        )
        query = query.filter(
            ProjectVocabulary.project_topic_id == topic_id
        )

    words = query.order_by(
        ProjectVocabulary.created_at.desc()
    ).all()

    return [word_to_dict(w) for w in words]


@router.post("/{project_id}/vocabulary", status_code=201)
def create_project_vocabulary(
    project_id: int,
    data: dict,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    get_owned_project(db, project_id, current_user.id)

    topic_id = data.get("project_topic_id")
    if not topic_id:
        raise HTTPException(400, "Please select a project topic")

    get_owned_topic(
        db, project_id, topic_id, current_user.id
    )

    word = str(data.get("word", "")).strip()
    meaning = str(data.get("meaning", "")).strip()

    if not word or not meaning:
        raise HTTPException(400, "Word and meaning are required")

    if len(word) > 100:
        raise HTTPException(400, "Word is too long")

    item = ProjectVocabulary(
        project_id=project_id,
        project_topic_id=topic_id,
        word=word,
        phonetic=data.get("phonetic"),
        part_of_speech=data.get("part_of_speech"),
        meaning=meaning,
        example=data.get("example"),
        example_meaning=data.get("example_meaning"),
        audio_url=data.get("audio_url")
    )

    db.add(item)
    db.commit()
    db.refresh(item)

    return word_to_dict(item)


@router.put("/{project_id}/vocabulary/{word_id}")
def update_project_vocabulary(
    project_id: int,
    word_id: int,
    data: dict,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    item = get_owned_word(
        db, project_id, word_id, current_user.id
    )

    topic_id = data.get(
        "project_topic_id",
        item.project_topic_id
    )

    get_owned_topic(
        db, project_id, topic_id, current_user.id
    )

    word = str(data.get("word", item.word)).strip()
    meaning = str(data.get("meaning", item.meaning)).strip()

    if not word or not meaning:
        raise HTTPException(400, "Word and meaning are required")

    item.project_topic_id = topic_id
    item.word = word
    item.phonetic = data.get("phonetic")
    item.part_of_speech = data.get("part_of_speech")
    item.meaning = meaning
    item.example = data.get("example")
    item.example_meaning = data.get("example_meaning")
    item.audio_url = data.get("audio_url")

    db.commit()
    db.refresh(item)

    return word_to_dict(item)


@router.delete("/{project_id}/vocabulary/{word_id}")
def delete_project_vocabulary(
    project_id: int,
    word_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    item = get_owned_word(
        db, project_id, word_id, current_user.id
    )

    db.delete(item)
    db.commit()

    return {"message": "Vocabulary deleted successfully"}
