from typing import Generator
from sqlmodel import Session, create_engine
from .config import get_settings

engine = create_engine(
  get_settings().resolved_database_url,
  echo=False,
  pool_pre_ping=True,
)


def get_session() -> Generator[Session, None, None]:
  """Yields a session bound to the configured engine."""

  with Session(engine) as session:
    yield session
