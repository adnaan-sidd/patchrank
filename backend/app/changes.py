from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from app.auth import current_user
from app.db import Scan, Session

router = APIRouter()

def site(url):
    rest = url.strip().split("://")[-1].rstrip("/")
    host, _, path = rest.partition("/")
    return host.lower().removeprefix("www.") + "/" + path

def keyed(result):
    # Broken links are told apart by their target, which is in the problem text
    return {(i["url"].rstrip("/"), i["code"], i["problem"] if i["code"] == "broken_link" else ""): i
            for i in result.get("issues", [])}

def blocked(result):
    return any(i["code"] in ("blocked", "broken_page") for i in result.get("issues", []))

@router.get("/api/scans/{scan_id}/changes")
def changes(scan_id: int, user: int = Depends(current_user)):
    with Session() as db:
        scan = db.get(Scan, scan_id)
        if not scan or scan.user_id != user or scan.status != "done":
            raise HTTPException(404, "Scan not found")
        older = db.scalars(select(Scan).where(Scan.user_id == user, Scan.status == "done",
                                              Scan.id < scan_id).order_by(Scan.id.desc()))
        previous = next((s for s in older if site(s.url) == site(scan.url)), None)
    # A failed page would make its issues look fixed, so don't compare
    if not previous or blocked(scan.result) or blocked(previous.result):
        return {"previous": None}
    old, new = keyed(previous.result), keyed(scan.result)
    if "speed_score" not in previous.result or "speed_score" not in scan.result:
        old = {k: v for k, v in old.items() if not k[1].startswith("speed_")}
        new = {k: v for k, v in new.items() if not k[1].startswith("speed_")}
    return {"previous": previous.created.isoformat()[:10],
            "gone": [old[k] for k in old.keys() - new.keys()],
            "new": [new[k] for k in new.keys() - old.keys()],
            "remaining": len(old.keys() & new.keys())}
