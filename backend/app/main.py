from pathlib import Path
from fastapi.responses import HTMLResponse
from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException
from pydantic import BaseModel, Field
from datetime import timedelta
from sqlalchemy import func, select
from app.db import Scan, Session, now
from app.auth import current_user, router as auth_router
from web import run as run_audit  # reuses the working audit and fix logic

app = FastAPI(title="PatchRank API")
app.include_router(auth_router)
from app.account import router as account_router
app.include_router(account_router)
from app.limits import limit_requests
app.middleware("http")(limit_requests)
from app.verify import require_verified, router as verify_router
app.include_router(verify_router)
from app.wordpress import router as wordpress_router
app.include_router(wordpress_router)
from app.monitor import router as monitor_router
app.include_router(monitor_router)
from app.reset import router as reset_router
app.include_router(reset_router)
from app.changes import router as changes_router
app.include_router(changes_router)
from app.report import router as report_router
app.include_router(report_router)

# A restart kills running scans, so don't leave them stuck (single server only)
with Session.begin() as db:
    for old in db.scalars(select(Scan).where(Scan.status == "running")):
        old.status, old.result = "failed", {"error": "Interrupted by a restart. Scan again."}

from app.speed import add_speed

class NewScan(BaseModel):
    url: str = Field(min_length=3, max_length=2000)

def as_dict(s, full=False):
    data = {"id": s.id, "url": s.url, "status": s.status, "created": s.created.isoformat()}
    if full:
        data["result"] = s.result
    return data

def process(scan_id: int, url: str):
    try:
        status, result = "done", add_speed(url, run_audit(url))
    except HTTPException as e:
        status, result = "failed", {"error": e.detail}
    except Exception as e:
        print("Scan failed:", e)
        status, result = "failed", {"error": "Unexpected error. See server log."}
    with Session.begin() as db:
        scan = db.get(Scan, scan_id)
        scan.status, scan.result = status, result

@app.post("/api/scans", status_code=202)
def create_scan(body: NewScan, tasks: BackgroundTasks, user: int = Depends(require_verified)):
    with Session.begin() as db:
        since = now() - timedelta(days=1)
        used = db.scalar(select(func.count()).select_from(Scan).where(Scan.user_id == user, Scan.created > since))
        if used >= 10:
            raise HTTPException(429, "Daily limit of 10 scans reached")
        scan = Scan(url=body.url, user_id=user)
        db.add(scan)
        db.flush()
        data = as_dict(scan)
    tasks.add_task(process, data["id"], body.url)
    return data

@app.get("/api/scans")
def list_scans(user: int = Depends(current_user)):
    with Session() as db:
        return [as_dict(s) for s in db.scalars(select(Scan).where(Scan.user_id == user).order_by(Scan.id.desc()).limit(50))]

@app.get("/api/scans/{scan_id}")
def get_scan(scan_id: int, user: int = Depends(current_user)):
    with Session() as db:
        scan = db.get(Scan, scan_id)
        if not scan or scan.user_id != user:
            raise HTTPException(404, "Scan not found")
        return as_dict(scan, full=True)

@app.get("/", response_class=HTMLResponse)
def dashboard():
    return (Path(__file__).parent / "dashboard.html").read_text(encoding="utf-8")
