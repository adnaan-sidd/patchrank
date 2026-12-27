import os
from urllib.parse import urlsplit
import httpx
from cryptography.fernet import Fernet, InvalidToken
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import ForeignKey
from sqlalchemy.orm import Mapped, mapped_column
from app.db import Base, Scan, Session, engine
from app.crawler.safety import check_url, UnsafeURL
from app.verify import require_verified

class WordPress(Base):
    __tablename__ = "wordpress"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    site: Mapped[str]
    username: Mapped[str]
    secret: Mapped[str]  # encrypted application password

Base.metadata.create_all(engine)
router = APIRouter()

def cipher():
    key = os.getenv("ENCRYPTION_KEY")
    if not key:
        raise HTTPException(503, "WordPress connections are not configured on this server")
    return Fernet(key)

def call(method, url, auth, body=None):
    """HTTPS only, no redirects, pinned to a checked public address."""
    try:
        ip = check_url(url)
        target = httpx.URL(url)
        with httpx.Client(timeout=30) as client:
            request = client.build_request(method, target.copy_with(host=ip), json=body,
                headers={"Host": target.netloc.decode(), "Connection": "close",
                         "User-Agent": "PatchRankBot/0.1"},
                extensions={"sni_hostname": target.host})
            reply = client.send(request, auth=auth)
    except (UnsafeURL, httpx.HTTPError, httpx.InvalidURL):
        raise HTTPException(400, "Could not reach that WordPress site")
    if reply.status_code != 200:
        try:
            message = str(reply.json()["message"])[:200]
        except (ValueError, KeyError, TypeError):
            message = f"status {reply.status_code}"
        raise HTTPException(400, f"WordPress said: {message}")
    return reply

class Connection(BaseModel):
    site: str = Field(max_length=300)
    username: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=8, max_length=100)

@router.post("/api/wordpress")
def connect(c: Connection, user: int = Depends(require_verified)):
    box = cipher()
    site = c.site.strip().rstrip("/")
    if not site.startswith("https://"):
        raise HTTPException(400, "The site address must start with https://")
    call("GET", site + "/wp-json/wp/v2/users/me?context=edit", (c.username, c.password))
    with Session.begin() as db:
        db.merge(WordPress(user_id=user, site=site, username=c.username,
                           secret=box.encrypt(c.password.encode()).decode()))
    return {"message": "WordPress connected."}

@router.delete("/api/wordpress")
def disconnect(user: int = Depends(require_verified)):
    with Session.begin() as db:
        row = db.get(WordPress, user)
        if row:
            db.delete(row)
    return {"message": "Disconnected. Also revoke the application password in WordPress."}

class Page(BaseModel):
    url: str = Field(max_length=2000)

@router.post("/api/scans/{scan_id}/wordpress/{action}")
def change(scan_id: int, action: str, page: Page, user: int = Depends(require_verified)):
    if action not in ("apply", "undo"):
        raise HTTPException(404, "Unknown action")
    with Session() as db:
        scan, wp = db.get(Scan, scan_id), db.get(WordPress, user)
    if not scan or scan.user_id != user or not scan.result:
        raise HTTPException(404, "Scan not found")
    if not wp:
        raise HTTPException(400, "Connect your WordPress site first")
    fix = next((s for s in scan.result.get("suggestions", []) if s["url"] == page.url), None)
    if not fix or urlsplit(page.url).netloc != urlsplit(wp.site).netloc:
        raise HTTPException(400, "That page is not on your connected site")
    try:
        password = cipher().decrypt(wp.secret.encode()).decode()
    except InvalidToken:
        raise HTTPException(400, "Please connect WordPress again")
    body = {"url": page.url}
    if action == "apply":
        body.update(title=fix["title"], description=fix["description"])
    call("POST", f"{wp.site}/wp-json/patchrank/v1/{action}", (wp.username, password), body)
    return {"message": "Applied. Check the page." if action == "apply" else "Undone."}
