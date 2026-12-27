import hmac, os, time
import httpx
from fastapi import APIRouter, Depends, Header, HTTPException
from sqlalchemy import ForeignKey, func, select
from sqlalchemy.orm import Mapped, mapped_column
from app.db import Base, Scan, Session, User, engine
from app.changes import blocked, keyed, site
from app.verify import require_verified

class Monitor(Base):
    __tablename__ = "monitors"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    url: Mapped[str]
    last_run: Mapped[float] = mapped_column(default=0)

Base.metadata.create_all(engine)
router = APIRouter()
WEEK = 6 * 86400  # a little under 7 days so a weekly job never skips

def find(db, scan_id, user):
    scan = db.get(Scan, scan_id)
    if not scan or scan.user_id != user:
        raise HTTPException(404, "Scan not found")
    mine = db.scalars(select(Monitor).where(Monitor.user_id == user)).all()
    return scan, mine, next((m for m in mine if site(m.url) == site(scan.url)), None)

@router.get("/api/scans/{scan_id}/monitor")
def status(scan_id: int, user: int = Depends(require_verified)):
    with Session() as db:
        return {"on": find(db, scan_id, user)[2] is not None}

@router.post("/api/scans/{scan_id}/monitor")
def toggle(scan_id: int, user: int = Depends(require_verified)):
    with Session.begin() as db:
        scan, mine, existing = find(db, scan_id, user)
        if existing:
            db.delete(existing)
            return {"on": False}
        if len(mine) >= 3:
            raise HTTPException(429, "You can monitor up to 3 sites")
        db.add(Monitor(user_id=user, url=scan.url, last_run=time.time()))
    return {"on": True}

def new_issues(user, scan_id):
    with Session() as db:
        scan = db.get(Scan, scan_id)
        older = db.scalars(select(Scan).where(Scan.user_id == user, Scan.status == "done",
                                              Scan.id < scan_id).order_by(Scan.id.desc()))
        previous = next((s for s in older if site(s.url) == site(scan.url)), None)
    if scan.status != "done" or not previous or blocked(scan.result) or blocked(previous.result):
        return []
    old, new = keyed(previous.result), keyed(scan.result)
    both = "speed_score" in previous.result and "speed_score" in scan.result
    return [new[k] for k in new.keys() - old.keys() if both or not k[1].startswith("speed_")]

def alert(email, url, issues):
    lines = "\n".join(f"- {i['problem']} ({i['url']})" for i in issues[:10])
    try:
        httpx.post("https://api.brevo.com/v3/smtp/email", timeout=20,
            headers={"api-key": os.getenv("BREVO_API_KEY", "")},
            json={"sender": {"name": "PatchRank", "email": os.getenv("MAIL_FROM", "")},
                  "to": [{"email": email}], "subject": f"{len(issues)} new SEO issue(s) found",
                  "textContent": f"New since the last scan of {url}:\n{lines}\n\n"
                                 f"Full report: {os.getenv('APP_URL', '')}\n"
                                 "To stop these emails, open the report and choose Stop monitoring."}
        ).raise_for_status()
    except httpx.HTTPError as e:
        print("Alert email failed:", e, flush=True)

@router.post("/api/cron/weekly")
def weekly(x_cron_secret: str = Header("")):
    """Scans one due site per call. The scheduler repeats until remaining is 0."""
    secret = os.getenv("CRON_SECRET", "")
    if not secret or not hmac.compare_digest(x_cron_secret.encode(), secret.encode()):
        raise HTTPException(403, "Not allowed")
    from app.main import process  # imported here to avoid a circular import
    due = Monitor.last_run < time.time() - WEEK
    with Session.begin() as db:
        monitor = db.scalar(select(Monitor).where(due).limit(1))
        if not monitor:
            return {"remaining": 0}
        monitor.last_run = time.time() - WEEK + 86400  # retried tomorrow unless it succeeds
        user, url, monitor_id = monitor.user_id, monitor.url, monitor.id
        scan = Scan(url=url, user_id=user)
        db.add(scan)
        db.flush()
        scan_id = scan.id
    process(scan_id, url)
    with Session.begin() as db:
        monitor = db.get(Monitor, monitor_id)
        if monitor and db.get(Scan, scan_id).status == "done":
            monitor.last_run = time.time()
    issues = new_issues(user, scan_id)
    if issues:
        with Session() as db:
            alert(db.get(User, user).email, url, issues)
    with Session() as db:
        return {"remaining": db.scalar(select(func.count()).select_from(Monitor).where(due))}
