from pathlib import Path

from sqlmodel import SQLModel, Session, create_engine, select

from .models import Category, DEFAULT_CATEGORIES

DB_PATH = Path(__file__).parent / "deadlines.db"
engine = create_engine(f"sqlite:///{DB_PATH}", connect_args={"check_same_thread": False})


def init_db() -> None:
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        existing = set(session.exec(select(Category.name)).all())
        for name in DEFAULT_CATEGORIES:
            if name not in existing:
                session.add(Category(name=name))
        session.commit()


def get_session():
    with Session(engine) as session:
        yield session
