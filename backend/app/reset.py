import hashlib, os, secrets, time
from datetime import timedelta
from pathlib import Path
import httpx
from fastapi import APIRouter, BackgroundTasks, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field
from sqlalchemy import ForeignKey, delete, select
from sqlalchemy.orm import Mapped, mapped_column
from app.db import Base, Login, Session, User, engine, now
from app.auth import digest

class Reset(Base):
    __tablename__ = "resets"
    token_hash: Mapped[str] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    expires: Mapped[float]

Base.metadata.create_all(engine)
router = APIRouter()
sent: dict[str, float] = {}

class Forgot(BaseModel):
    email: str = Field(max_length=200)

class NewPassword(BaseModel):
    token: str = Field(max_length=100)
    password: str = Field(min_length=8, max_length=200)

def hashed(token):
    return hashlib.sha256(token.encode()).hexdigest()

def send_link(email):
    with Session.begin() as db:
        user = db.scalar(select(User).where(User.email == email))
        if not user:
            print("Reset: no account with that email in this database", flush=True)
            return
        token = secrets.token_urlsafe(32)
        db.execute(delete(Reset).where(Reset.user_id == user.id))
        db.add(Reset(token_hash=hashed(token), user_id=user.id, expires=time.time() + 1800))
    link = f"{os.getenv('APP_URL', '').rstrip('/')}/reset#{token}"
    missing = [n for n in ("BREVO_API_KEY", "MAIL_FROM", "APP_URL") if not os.getenv(n)]
    print("Reset: account found. Missing settings:", missing or "none", flush=True)
    try:
        reply = httpx.post("https://api.brevo.com/v3/smtp/email", timeout=20,
                   headers={"api-key": os.getenv("BREVO_API_KEY", "")},
                   json={"sender": {"name": "PatchRank", "email": os.getenv("MAIL_FROM", "")},
                         "to": [{"email": email}], "subject": "Reset your PatchRank password",
                         "textContent": f"Set a new password (link works for 30 minutes):\n{link}\n\n"
                                        "If you did not ask for this, ignore this email."})
        print("Reset: Brevo replied", reply.status_code, reply.text[:200], flush=True)
    except httpx.HTTPError as e:
        print("Reset email failed:", e)

@router.post("/api/auth/forgot")
def forgot(body: Forgot, tasks: BackgroundTasks):
    email = body.email.strip().lower()
    if time.time() - sent.get(email, 0) > 120:
        sent[email] = time.time()
        tasks.add_task(send_link, email)
    return {"message": "If that account exists, a reset link has been emailed. Check spam too."}

@router.post("/api/auth/reset")
def reset(body: NewPassword):
    with Session.begin() as db:
        row = db.get(Reset, hashed(body.token))
        if not row or row.expires < time.time():
            raise HTTPException(400, "This link is invalid or has expired")
        salt = os.urandom(16)
        db.get(User, row.user_id).password = salt.hex() + ":" + digest(body.password, salt).hex()
        db.execute(delete(Login).where(Login.user_id == row.user_id))  # sign out everywhere
        db.delete(row)
        from app.verify import Unverified
        db.execute(delete(Unverified).where(Unverified.user_id == row.user_id))
    return {"message": "Password changed. You can now log in."}

@router.get("/reset", response_class=HTMLResponse)
def page():
    return (Path(__file__).parent / "reset.html").read_text(encoding="utf-8")
