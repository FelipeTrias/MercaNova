"""Base declarativa común a todos los modelos SQLAlchemy."""

from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    """Base de los modelos; Base.metadata tiene todas las tablas."""
