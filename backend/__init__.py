"""MuseWish Studio FastAPI Backend Package (100% MIT Clean-Room)."""

from .project_store import DEFAULT_PROJECTS_DIR, DEFAULT_WORKSPACE_ROOT, ProjectStore

__all__ = [
    "DEFAULT_WORKSPACE_ROOT",
    "DEFAULT_PROJECTS_DIR",
    "ProjectStore",
]
