from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
import pytest
from app import *

@pytest.fixture
def app(tmp_path):
    a = create_app({"TESTING": True, "WTF_CSRF_ENABLED": False, "SQLALCHEMY_DATABASE_URI": f"sqlite:///{tmp_path/'t.db'}"})
    with a.app_context():
        db.create_all(); seed()
    return a

def make(app, code="EV-TEST", secs=60, user=3, revoked=False):
    with app.app_context():
        db.session.add(ParticipantCode(code=code, user_id=user, session_id=1, revoked=revoked, expires=now()+timedelta(seconds=secs))); db.session.commit()

def run(app, code="EV-TEST", sid=1, idem="key-0001"):
    with app.app_context(): return check_in(code, sid, idem, "VOL-001")["status"]

def test_concurrent_counts_once(app):
    make(app)
    with ThreadPoolExecutor(2) as p: r = list(p.map(lambda i: run(app, idem=f"kiosk-{i}00"), [1, 2]))
    assert sorted(r) == ["duplicate", "success"]
    with app.app_context(): assert db.session.get(Session, 1).taken == 1

@pytest.mark.parametrize("kw,sid", [({"secs": -20}, 1), ({"revoked": True}, 1), ({}, 2)])
def test_rejections(app, kw, sid):
    make(app, **kw); assert run(app, sid=sid) == "rejected"

def test_full_and_retry(app):
    make(app); make(app, "EV-TWO", user=2)
    with app.app_context(): db.session.get(Session, 1).capacity = 1; db.session.commit()
    assert [run(app), run(app), run(app, "EV-TWO", idem="key-0002")] == ["success", "duplicate", "rejected"]

def test_role_denied(app):
    c = app.test_client()
    c.post("/login", data={"campus_id": "STU-001", "password": "Ripple@123"})
    assert c.post("/api/checkin", json={}).status_code == 403
    assert c.get("/").status_code == 200

def test_pages(app):
    c = app.test_client()
    c.post("/login", data={"campus_id": "ORG-001", "password": "Ripple@123"})
    assert c.get("/").status_code == 200 and c.get("/api/live").status_code == 200
