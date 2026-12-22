"""FastAPI dependencies for a database session and the current user."""

from app.db.session import get_db

__all__ = ["get_db"]
