import os, sys, tempfile
from pathlib import Path

# Set up a throwaway database and remove real keys before importing the app
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ["DATABASE_URL"] = f"sqlite:///{tempfile.mkdtemp()}/test.db"
for name in ("BREVO_API_KEY", "PAGESPEED_API_KEY", "INVITE_CODE", "RENDER", "CODESPACES",
             "COOKIE_SECURE", "CRON_SECRET"):
    os.environ.pop(name, None)

import uuid
import pytest
from fastapi.testclient import TestClient
import app.main as main
from app.audit.checks import audit
from app.crawler.safety import check_url, UnsafeURL

@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    monkeypatch.setattr(main, "run_audit",
                        lambda url: {"pages": 1, "issues": [], "suggestions": []})

def new_user():
    client = TestClient(main.app)
    email = f"{uuid.uuid4().hex}@example.com"
    r = client.post("/api/auth/register", json={"email": email, "password": "password123"})
    assert r.status_code == 200
    return client, email

def test_login_is_required():
    assert TestClient(main.app).get("/api/scans").status_code == 401

def test_users_only_see_their_own_scans():
    alice, _ = new_user()
    bob, _ = new_user()
    scan = alice.post("/api/scans", json={"url": "example.com"}).json()["id"]
    assert alice.get(f"/api/scans/{scan}").json()["status"] == "done"
    assert bob.get(f"/api/scans/{scan}").status_code == 404
    assert bob.get("/api/scans").json() == []

def test_repeated_wrong_passwords_are_blocked():
    client, email = new_user()
    wrong = {"email": email, "password": "wrong-password"}
    codes = [client.post("/api/auth/login", json=wrong).status_code for _ in range(6)]
    assert codes == [401] * 5 + [429]

def test_private_addresses_are_blocked():
    for url in ("http://127.0.0.1", "http://169.254.169.254", "file:///etc/passwd"):
        with pytest.raises(UnsafeURL):
            check_url(url)

def test_weekly_job_needs_the_secret():
    assert TestClient(main.app).post("/api/cron/weekly").status_code == 403

def test_audit_finds_a_missing_title():
    page = {"url": "https://a.test", "status": 200, "html": "<h1>Hi</h1>"}
    assert "no_title" in [i["code"] for i in audit([page])]

def test_password_reset_requests_are_limited():
    client = TestClient(main.app)
    body = {"email": "nobody@example.com"}
    codes = [client.post("/api/auth/forgot", json=body).status_code for _ in range(6)]
    assert codes == [200] * 5 + [429]

def test_deleting_an_account_removes_its_data():
    client, email = new_user()
    client.post("/api/scans", json={"url": "example.com"})
    assert client.post("/api/account/delete", json={"password": "wrong-one"}).status_code == 403
    assert client.post("/api/account/delete", json={"password": "password123"}).status_code == 200
    assert client.get("/api/scans").status_code == 401
    login = {"email": email, "password": "password123"}
    assert client.post("/api/auth/login", json=login).status_code == 401

def test_failed_weekly_scan_is_retried_the_next_day(monkeypatch):
    import time
    from app.monitor import Monitor, Session, WEEK
    client, _ = new_user()
    scan = client.post("/api/scans", json={"url": "retry.example"}).json()["id"]
    client.post(f"/api/scans/{scan}/monitor")
    with Session.begin() as db:
        db.query(Monitor).update({"last_run": 0})
    def fail(url):
        raise RuntimeError("site down")
    monkeypatch.setattr(main, "run_audit", fail)
    monkeypatch.setenv("CRON_SECRET", "test-secret")
    r = client.post("/api/cron/weekly", headers={"x-cron-secret": "test-secret"})
    assert r.json() == {"remaining": 0}
    with Session() as db:
        wait = db.query(Monitor).one().last_run + WEEK - time.time()
    assert 0 < wait <= 86400
