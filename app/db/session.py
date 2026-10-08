"""Engine y factory de sesiones SQLAlchemy (PostgreSQL via psycopg v3)."""
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, Session

from app.config.settings import settings

engine = create_engine(settings.database_url, echo=False, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


def get_session() -> Session:
    """Devuelve una nueva sesión. El llamador es responsable de cerrarla."""
    return SessionLocal()
