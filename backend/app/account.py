import hmac, os
from html import escape
from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field
from sqlalchemy import delete
from app.auth import current_user, digest
from app.db import Login, Scan, Session, User
from app.monitor import Monitor
from app.reset import Reset
from app.verify import Unverified
from app.wordpress import WordPress

router = APIRouter()

class Confirm(BaseModel):
    password: str = Field(max_length=200)

@router.post("/api/account/delete")
def delete_account(body: Confirm, response: Response, user: int = Depends(current_user)):
    with Session.begin() as db:
        account = db.get(User, user)
        salt, stored = account.password.split(":")
        if not hmac.compare_digest(digest(body.password, bytes.fromhex(salt)).hex(), stored):
            raise HTTPException(403, "Wrong password")
        for table in (Login, Scan, Monitor, Reset, Unverified, WordPress):
            db.execute(delete(table).where(table.user_id == user))
        db.delete(account)
    response.delete_cookie("session")
    return {"message": "Your account has been deleted."}

@router.get("/privacy", response_class=HTMLResponse)
def privacy():
    contact = escape(os.getenv("MAIL_FROM", "the person who invited you"))
    return f"""<!doctype html><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>PatchRank privacy</title>
<body style="font-family:system-ui;max-width:640px;margin:40px auto;padding:0 16px;line-height:1.6">
<h1>Privacy note</h1>
<p>PatchRank is an early test version.</p>
<h2>What we store</h2>
<p>Your email address, a hashed password, the websites you scan and their reports, sites you monitor,
and, if you connect WordPress, its address, your username and an encrypted application password.
Your IP address is recorded to limit abuse and kept for about a day in our database.
Our hosting provider also keeps server logs. A login cookie lasts up to 7 days.</p>
<h2>Who else receives data</h2>
<p>Render (hosting) and Neon (database). Text from scanned pages goes to Google Gemini, whose free tier
may use it to improve Google products. Page addresses may go to Google PageSpeed Insights.
Brevo sends our emails. Only scan public pages.</p>
<h2>Deleting your data</h2>
<p>Use Delete account in the app. Copies may remain for a while in provider backups and logs.
Also revoke the application password in WordPress, and remove the PatchRank plugin if you no longer want it.</p>
<p>Questions: {contact}</p><p><a href="/">Back to PatchRank</a></p>"""
