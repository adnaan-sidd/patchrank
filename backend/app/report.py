from html import escape
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import HTMLResponse
from app.auth import current_user
from app.db import Scan, Session

router = APIRouter()
STYLE = """body{font-family:system-ui,sans-serif;max-width:720px;margin:32px auto;padding:0 16px;
color:#14213d;background:#fff;overflow-wrap:anywhere}
section{border-top:1px solid #ccd;padding:10px 0;break-inside:avoid}"""

def build(url, created, result):
    e = lambda value: escape(str(value))
    issues = result.get("issues", [])
    parts = [f'<!doctype html><meta charset="utf-8"><title>PatchRank report</title><style>{STYLE}</style>',
             f"<h1>SEO report</h1><p>{e(url)}<br>Scanned {created:%d %B %Y} (UTC)<br>"
             f"{e(result.get('pages', 0))} page(s) checked, {len(issues)} issue(s) found</p>"]
    if result.get("suggestions"):
        parts.append("<h2>Suggested search listings</h2><p>AI-generated. Check before publishing.</p>")
        for s in result["suggestions"]:
            parts.append(f"<section><p>{e(s['url'])}</p><p><b>Title:</b> {e(s['title'])}</p>"
                         f"<p><b>Description:</b> {e(s['description'])}</p></section>")
    parts.append("<h2>What to fix</h2>")
    for i in issues:
        parts.append(f"<section><p><b>{e(i['severity'].title())} priority: {e(i['problem'])}</b></p>"
                     f"<p>{e(i['fix'])}</p><p>{e(i['url'])}</p></section>")
    return "".join(parts)

@router.get("/api/scans/{scan_id}/report")
def download(scan_id: int, user: int = Depends(current_user)):
    with Session() as db:
        scan = db.get(Scan, scan_id)
        if not scan or scan.user_id != user or scan.status != "done":
            raise HTTPException(404, "Report not found")
        page = build(scan.url, scan.created, scan.result)
    return HTMLResponse(page, headers={
        "Content-Disposition": f'attachment; filename="patchrank-report-{scan_id}.html"'})
