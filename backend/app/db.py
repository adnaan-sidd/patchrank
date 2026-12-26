import os
from datetime import datetime, timezone
from sqlalchemy import JSON, create_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker

URL = os.getenv("DATABASE_URL", "sqlite:///patchrank.db")
engine = create_engine(URL, connect_args={"check_same_thread": False} if URL.startswith("sqlite") else {})
Session = sessionmaker(engine)

class Base(DeclarativeBase):
    pass

class Scan(Base):
    __tablename__ = "scans"
    id: Mapped[int] = mapped_column(primary_key=True)
    url: Mapped[str]
    status: Mapped[str] = mapped_column(default="running")
    created: Mapped[datetime] = mapped_column(default=lambda: datetime.now(timezone.utc))
    result: Mapped[dict | None] = mapped_column(JSON, default=None)

Base.metadata.create_all(engine)
