import os

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, DeclarativeBase


class Base(DeclarativeBase):
    pass


engine = None
SessionLocal = None


def init_db(database_url: str | None) -> None:
    global engine, SessionLocal

    if not database_url:
        database_url = os.getenv("postgresql+psycopg2://postgres:1234@localhost:1234/Churchdb")

    if not database_url:
        raise RuntimeError("DATABASE_URL is not set. Create a .env file (see .env.example).")

    engine = create_engine(database_url, echo=False, future=True)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)

    from . import models  # noqa: F401

    Base.metadata.create_all(bind=engine)


def get_db():
    if SessionLocal is None:
        raise RuntimeError("Database not initialized. Call init_db() first.")
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

