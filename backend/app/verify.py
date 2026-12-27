import os, secrets, time
import httpx
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field
from sqlalchemy import ForeignKey, select
from sqlalchemy.orm import Mapped, mapped_column
from app.db import Base, Session, User, engine
from app.auth import current_user, token_hash

class Unverified(Base):  # accounts with no row here count as verified
    __tablename__ = "unverified"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    token: Mapped[str]
    expires: Mapped[float]
    sent: Mapped[float]

Base.metadata.create_all(engine)
router = APIRouter()

def send(email, link):
    try:
        reply = httpx.post("https://api.brevo.com/v3/smtp/email", timeout=20,
            headers={"api-key": os.getenv("BREVO_API_KEY", "")},
            json={"sender": {"name": "PatchRank", "email": os.getenv("MAIL_FROM", "")},
                  "to": [{"email": email}], "subject": "Verify your PatchRank email",
                  "textContent": f"Confirm your email (link works for 24 hours):\n{link}\n\n"
                                 "If you did not create this account, ignore this email."})
        print("Verify: Brevo replied", reply.status_code, flush=True)
    except httpx.HTTPError as e:
        print("Verification email failed:", e, flush=True)

def start(user_id, email, tasks):
    if not os.getenv("BREVO_API_KEY"):  # local development without email
        return
    token = secrets.token_urlsafe(32)
    with Session.begin() as db:
        db.merge(Unverified(user_id=user_id, token=token_hash(token),
                            expires=time.time() + 86400, sent=time.time()))
    tasks.add_task(send, email, f"{os.getenv('APP_URL', '').rstrip('/')}/verify#{token}")

def require_verified(user: int = Depends(current_user)) -> int:
    with Session() as db:
        if db.get(Unverified, user):
            raise HTTPException(403, "Verify your email before scanning. Check your inbox and spam.")
    return user

class Token(BaseModel):
    token: str = Field(max_length=100)

@router.post("/api/auth/verify")
def verify(body: Token):
    with Session.begin() as db:
        row = db.scalar(select(Unverified).where(Unverified.token == token_hash(body.token)))
        if not row or row.expires < time.time():
            raise HTTPException(400, "This link is invalid or has expired")
        db.delete(row)
    return {"message": "Email verified. You can now scan."}

@router.post("/api/auth/resend")
def resend(tasks: BackgroundTasks, user: int = Depends(current_user)):
    with Session() as db:
        row, account = db.get(Unverified, user), db.get(User, user)
    if not row:
        return {"message": "Your email is already verified."}
    if time.time() - row.sent < 120:
        raise HTTPException(429, "Please wait two minutes before resending.")
    start(user, account.email, tasks)
    return {"message": "Verification email sent. Check spam too."}

@router.get("/verify", response_class=HTMLResponse)
def page():
    return """<!doctype html><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Verify email</title>
<body style="font-family:system-ui;max-width:360px;margin:60px auto;padding:0 16px">
<h1>Verify your email</h1><button id="go">Confirm my email</button><p id="msg" role="status"></p><a href="/">Open PatchRank</a>
<script>
document.getElementById("go").onclick = async () => {
  const r = await fetch("/api/auth/verify", {method: "POST", headers: {"Content-Type": "application/json"},
    body: JSON.stringify({token: location.hash.slice(1)})});
  const d = await r.json();
  document.getElementById("msg").textContent = d.message || d.detail;
};
</script>"""
