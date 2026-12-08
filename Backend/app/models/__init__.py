
from app.models.users import User
from app.models.topics import Topic
from app.models.vocabulary import Vocabulary
from app.models.vocabulary_topics import vocabulary_topics
from app.models.user_vocabulary import UserVocabulary
from app.models.review_history import ReviewHistory
from app.models.favorites import Favorite
from app.models.quizzes import Quiz
from app.models.quiz_results import QuizResult
from app.models.email_verification import EmailVerification

# Classroom
from app.models.classroom import StudyClass
from app.models.classroom import ClassMember
from app.models.classroom import ClassVocabularySet
from app.models.classroom import ClassCustomVocabulary

# Personal Topics - giữ nguyên tính năng cũ
from app.models.user_topics import UserTopic
from app.models.user_topics import UserCustomVocabulary
from app.models.user_topics import user_topic_vocabulary

# Personal Projects - tính năng mới
from app.models.projects import Project
from app.models.projects import ProjectTopic
from app.models.projects import ProjectVocabulary
