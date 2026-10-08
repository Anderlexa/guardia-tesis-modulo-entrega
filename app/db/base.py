"""Base declarativa compartida por todos los modelos ORM."""
from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    """Clase base para todos los modelos del proyecto unificado."""
    pass
