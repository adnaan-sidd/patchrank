import hashlib, hmac, os, secrets, time
from datetime import timedelta
from fastapi import APIRouter, BackgroundTasks, Cookie, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from app.db import Login, Session, User, now

router = APIRouter(prefix="/api/auth")
SECURE = os.getenv("CODESPACES") == "true" or os.getenv("COOKIE_SECURE") == "1"
failures: dict[str, list[float]] = {}  # in memory, resets on restart

class Credentials(BaseModel):
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=200)
    password: str = Field(min_length=8, max_length=200)
    invite: str = Field("", max_length=100)

def digest(password, salt):
    return hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)

def token_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()

def sign_in(response, user_id):
    token = secrets.token_urlsafe(32)
    with Session.begin() as db:
        db.add(Login(token_hash=token_hash(token), user_id=user_id))
    response.set_cookie("session", token, max_age=7 * 86400, httponly=True,
                        samesite="lax", secure=SECURE)
    return {"ok": True}

def current_user(session: str | None = Cookie(None)) -> int:
    if session:
        with Session() as db:
            login = db.get(Login, token_hash(session))
            if login and login.created.replace(tzinfo=None) > (now() - timedelta(days=7)).replace(tzinfo=None):
                return login.user_id
    raise HTTPException(401, "Please log in")

@router.post("/register")
def register(c: Credentials, response: Response, tasks: BackgroundTasks):
    code = os.getenv("INVITE_CODE", "")
    if os.getenv("RENDER") and not code:
        raise HTTPException(403, "Registration is closed")
    if code and not hmac.compare_digest(c.invite.encode(), code.encode()):
        raise HTTPException(403, "Wrong invite code")
    salt = os.urandom(16)
    try:
        with Session.begin() as db:
            user = User(email=c.email.lower(), password=salt.hex() + ":" + digest(c.password, salt).hex())
            db.add(user)
            db.flush()
            user_id = user.id
    except IntegrityError:
        raise HTTPException(409, "That email already has an account")
    from app.verify import start  # imported here to avoid a circular import
    start(user_id, c.email.lower(), tasks)
    return sign_in(response, user_id)

@router.post("/login")
def login(c: Credentials, response: Response):
    email = c.email.lower()
    recent = [t for t in failures.get(email, []) if time.time() - t < 900]
    if len(recent) >= 5:
        raise HTTPException(429, "Too many attempts. Try again in 15 minutes.")
    with Session() as db:
        user = db.scalar(select(User).where(User.email == email))
    if user:
        salt, stored = user.password.split(":")
        if hmac.compare_digest(digest(c.password, bytes.fromhex(salt)).hex(), stored):
            failures.pop(email, None)
            return sign_in(response, user.id)
    failures[email] = recent + [time.time()]
    raise HTTPException(401, "Wrong email or password")

@router.post("/logout")
def logout(response: Response, session: str | None = Cookie(None)):
    if session:
        with Session.begin() as db:
            row = db.get(Login, token_hash(session))
            if row:
                db.delete(row)
    response.delete_cookie("session")
    return {"ok": True}
