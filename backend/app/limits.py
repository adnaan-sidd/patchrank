import time
from fastapi import Request
from fastapi.responses import JSONResponse
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Mapped, mapped_column
from app.db import Base, Session, engine

class Hit(Base):  # stored in the database, so limits survive restarts
    __tablename__ = "hits"
    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(index=True)
    at: Mapped[float]

Base.metadata.create_all(engine)

# path: (per visitor, window in seconds, everyone per day)
RULES = {
    "/api/auth/register": (10, 3600, 100),
    "/api/auth/forgot": (5, 3600, 100),
    "/api/auth/resend": (5, 3600, 50),
    "/api/auth/login": (20, 900, 2000),
}

def allowed(path, visitor):
    per_visitor, window, per_day = RULES[path]
    now, mine, everyone = time.time(), f"{path}|{visitor}", f"{path}|*"
    with Session.begin() as db:
        db.execute(delete(Hit).where(Hit.at < now - 86400))
        count = lambda key, since: db.scalar(
            select(func.count()).select_from(Hit).where(Hit.key == key, Hit.at > since))
        if count(mine, now - window) >= per_visitor or count(everyone, now - 86400) >= per_day:
            return False
        db.add_all([Hit(key=mine, at=now), Hit(key=everyone, at=now)])
    return True

async def limit_requests(request: Request, call_next):
    path = request.url.path
    if request.method == "POST" and path in RULES:
        if not allowed(path, request.client.host if request.client else "unknown"):
            return JSONResponse({"detail": "Too many requests. Please try again later."}, 429)
    return await call_next(request)
