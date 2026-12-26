from pathlib import Path
from fastapi.responses import HTMLResponse
from fastapi import BackgroundTasks, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from sqlalchemy import select
from app.db import Scan, Session
from web import run as run_audit  # reuses the working audit and fix logic

app = FastAPI(title="PatchRank API")
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:3000"],
                   allow_methods=["*"], allow_headers=["*"])

class NewScan(BaseModel):
    url: str = Field(min_length=3, max_length=2000)

def as_dict(s, full=False):
    data = {"id": s.id, "url": s.url, "status": s.status, "created": s.created.isoformat()}
    if full:
        data["result"] = s.result
    return data

def process(scan_id: int, url: str):
    try:
        status, result = "done", run_audit(url)
    except HTTPException as e:
        status, result = "failed", {"error": e.detail}
    except Exception as e:
        print("Scan failed:", e)
        status, result = "failed", {"error": "Unexpected error. See server log."}
    with Session.begin() as db:
        scan = db.get(Scan, scan_id)
        scan.status, scan.result = status, result

@app.post("/api/scans", status_code=202)
def create_scan(body: NewScan, tasks: BackgroundTasks):
    with Session.begin() as db:
        scan = Scan(url=body.url)
        db.add(scan)
        db.flush()
        data = as_dict(scan)
    tasks.add_task(process, data["id"], body.url)
    return data

@app.get("/api/scans")
def list_scans():
    with Session() as db:
        return [as_dict(s) for s in db.scalars(select(Scan).order_by(Scan.id.desc()).limit(50))]

@app.get("/api/scans/{scan_id}")
def get_scan(scan_id: int):
    with Session() as db:
        scan = db.get(Scan, scan_id)
        if not scan:
            raise HTTPException(404, "Scan not found")
        return as_dict(scan, full=True)

@app.get("/", response_class=HTMLResponse)
def dashboard():
    return (Path(__file__).parent / "dashboard.html").read_text(encoding="utf-8")