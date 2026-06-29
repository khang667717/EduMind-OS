# routes/__init__.py — EduMind OS v3.7
# Makes `routes` a proper Python package; collect all sub-routers here.

from routes.health     import router as health_router
from routes.documents  import router as documents_router
from routes.qa         import router as qa_router
from routes.quiz       import router as quiz_router
from routes.review     import router as review_router
from routes.dashboard  import router as dashboard_router
from routes.export     import router as export_router
from routes.tasks      import router as tasks_router

__all__ = [
    "health_router",
    "documents_router",
    "qa_router",
    "quiz_router",
    "review_router",
    "dashboard_router",
    "export_router",
    "tasks_router",
]
