import os, secrets
from datetime import datetime, timedelta
from functools import wraps
from dotenv import load_dotenv
from flask import Flask, render_template, request, redirect, session, jsonify, flash, abort, g
from flask_sqlalchemy import SQLAlchemy
from flask_migrate import Migrate
from flask_wtf import CSRFProtect
from sqlalchemy import update, or_
from sqlalchemy.exc import IntegrityError
from werkzeug.security import generate_password_hash, check_password_hash

load_dotenv()
db, migrate, csrf = SQLAlchemy(), Migrate(), CSRFProtect()
now = datetime.utcnow
C, I, S = db.Column, db.Integer, db.String
def key(): return C(I, primary_key=True)
def fk(t): return C(I, db.ForeignKey(t + ".id"), nullable=False)

class User(db.Model):
    id=key(); campus_id=C(S(40), unique=True, nullable=False); name=C(S(80), nullable=False)
    password=C(S(255), nullable=False); role=C(S(20), nullable=False, default="participant")
class Event(db.Model):
    id=key(); title=C(S(120), nullable=False); capacity=C(I, nullable=False)
class Session(db.Model):
    id=key(); event_id=fk("event"); title=C(S(120), nullable=False); capacity=C(I, nullable=False)
    taken=C(I, nullable=False, default=0); active=C(db.Boolean, nullable=False, default=True)
class ParticipantCode(db.Model):
    id=key(); code=C(S(20), unique=True, nullable=False); user_id=fk("user"); session_id=fk("session")
    expires=C(db.DateTime, nullable=False); revoked=C(db.Boolean, nullable=False, default=False)
class CheckIn(db.Model):
    id=key(); user_id=fk("user"); session_id=fk("session"); at=C(db.DateTime, default=now)
    idem=C(S(80), unique=True, nullable=False)
    __table_args__=(db.UniqueConstraint("user_id", "session_id"),)
class AuditEntry(db.Model):
    id=key(); actor=C(S(80)); action=C(S(80)); at=C(db.DateTime, default=now)
    old=C(S(120)); new=C(S(120)); result=C(S(120))

def audit(actor, action, result, old="", new=""):
    db.session.add(AuditEntry(actor=actor, action=action, result=result, old=old, new=new))

def check_in(code, sid, idem, actor):
    """One transaction: insert is unique, seat update is atomic."""
    def done(status, msg, old="", new=""):
        audit(actor, "check-in", f"{status}: {msg}", old, new); db.session.commit()
        return {"status": status, "message": msg}
    prior = CheckIn.query.filter_by(idem=idem).first()
    if prior: return done("duplicate", "This request was already counted")
    pc = ParticipantCode.query.filter_by(code=code).first()
    s = db.session.get(Session, sid)
    if not pc: return done("rejected", "Code not found")
    if not s or not s.active or pc.session_id != s.id: return done("rejected", "Code is not valid for this session")
    if pc.revoked: return done("rejected", "Code was revoked")
    if CheckIn.query.filter_by(user_id=pc.user_id, session_id=s.id).first():
        return done("duplicate", "Already checked in")
    if pc.expires < now(): return done("rejected", "Code expired. Get a new one")
    try:
        db.session.add(CheckIn(user_id=pc.user_id, session_id=s.id, idem=idem)); db.session.flush()
        n = db.session.execute(update(Session).where(Session.id == s.id, Session.taken < Session.capacity)
                               .values(taken=Session.taken + 1)).rowcount
        if not n:
            db.session.rollback(); return done("rejected", "Session is full")
        db.session.refresh(s)
        return done("success", "Checked in", f"seats={s.taken-1}", f"seats={s.taken}")
    except IntegrityError:
        db.session.rollback(); return done("duplicate", "Already checked in")

def roles(*allowed):
    def wrap(f):
        @wraps(f)
        def inner(*a, **k):
            if not g.user:
                return (jsonify(error="signed out"), 401) if request.path.startswith("/api") else redirect("/login")
            if g.user.role not in allowed: abort(403)
            return f(*a, **k)
        return inner
    return wrap

def create_app(config=None):
    app = Flask(__name__)
    url = os.getenv("DATABASE_URL") or ("sqlite:////tmp/eventsync.db" if os.getenv("VERCEL") else "sqlite:///eventsync.db")
    app.config.update(SECRET_KEY=os.getenv("SECRET_KEY") or secrets.token_hex(32),
        SQLALCHEMY_DATABASE_URI=url.replace("postgres://", "postgresql://", 1),
        SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=bool(os.getenv("VERCEL")), CODE_TTL=int(os.getenv("CODE_TTL", 60)))
    app.config.update(config or {})
    db.init_app(app); migrate.init_app(app, db); csrf.init_app(app)

    @app.before_request
    def load(): g.user = db.session.get(User, session["uid"]) if "uid" in session else None

    @app.errorhandler(403)
    def denied(e): return render_template("page.html", view="denied"), 403

    @app.route("/")
    def home():
        if not g.user: return render_template("page.html", view="landing")
        codes = ParticipantCode.query.filter_by(user_id=g.user.id).order_by(ParticipantCode.id.desc()).limit(1).all()
        return render_template("page.html", view="home", sessions=Session.query.all(), events=Event.query.all(),
                               code=codes[0] if codes else None, now=now())

    @app.route("/login", methods=["GET", "POST"])
    def login():
        if request.method == "POST":
            f = request.form; cid = f.get("campus_id", "").strip().upper()[:40]
            pw = f.get("password", ""); u = User.query.filter_by(campus_id=cid).first()
            if f.get("register"):
                name = f.get("name", "").strip()[:80]
                if u or not name or not cid or len(pw) < 8:
                    flash("Enter a name, an unused campus ID and a password of 8+ characters."); return redirect("/login")
                u = User(campus_id=cid, name=name, password=generate_password_hash(pw))
                db.session.add(u); db.session.flush(); audit(cid, "register", "success"); db.session.commit()
            elif not u or not check_password_hash(u.password, pw):
                flash("Campus ID or password is wrong."); return redirect("/login")
            if not f.get("register") and f.get("role") and f.get("role") != u.role:
                flash("Choose the role assigned to your account."); return redirect("/login")
            session.clear(); session["uid"] = u.id; return redirect("/")
        return render_template("page.html", view="login")

    @app.post("/logout")
    def logout(): session.clear(); return redirect("/login")

    @app.post("/code")
    @roles("participant")
    def code():
        s = db.session.get(Session, request.form.get("session_id", type=int) or 0)
        if not s or not s.active: abort(400)
        ParticipantCode.query.filter_by(user_id=g.user.id, session_id=s.id).update({"revoked": True})
        c = "EV-" + secrets.token_hex(4).upper()
        db.session.add(ParticipantCode(code=c, user_id=g.user.id, session_id=s.id,
                       expires=now() + timedelta(seconds=app.config["CODE_TTL"])))
        audit(g.user.campus_id, "issue code", "success", new=f"session={s.id}"); db.session.commit()
        return redirect("/")

    @app.post("/api/checkin")
    @roles("volunteer", "organizer")
    def api_checkin():
        d = request.get_json(silent=True) or {}
        c, sid, idem = str(d.get("code", "")).strip().upper(), str(d.get("session_id", "")), str(d.get("idem", ""))
        if not c or len(c) > 20 or not sid.isdigit() or not 8 <= len(idem) <= 80:
            return jsonify(status="rejected", message="Enter a code and choose a session"), 400
        return jsonify(check_in(c, int(sid), idem, g.user.campus_id))

    @app.get("/api/live")
    @roles("organizer", "volunteer", "participant")
    def live():
        sid, q = request.args.get("session", type=int), request.args.get("q", "").strip()[:50]
        qs = Session.query.filter_by(id=sid) if sid else Session.query
        out = {"updated": now().isoformat() + "Z", "rows": [], "codes": [], "audit": [],
               "sessions": [dict(id=s.id, title=s.title, taken=s.taken, capacity=s.capacity, active=s.active) for s in qs]}
        if g.user.role == "participant":
            out["mine"] = [c.session_id for c in CheckIn.query.filter_by(user_id=g.user.id)]
        if g.user.role != "participant":
            r = db.session.query(CheckIn, User, Session).join(User, CheckIn.user_id == User.id).join(Session, CheckIn.session_id == Session.id)
            if sid: r = r.filter(Session.id == sid)
            if q: r = r.filter(or_(User.name.icontains(q), User.campus_id.icontains(q)))
            out["rows"] = [[u.name, u.campus_id, s.title, c.at.isoformat() + "Z"] for c, u, s in r.order_by(CheckIn.id.desc()).limit(50)]
        if g.user.role == "organizer":
            out["codes"] = [[p.id, p.code] for p in ParticipantCode.query.filter(ParticipantCode.revoked.is_(False), ParticipantCode.expires > now())]
            out["audit"] = [[a.at.isoformat() + "Z", a.actor, a.action, a.old, a.new, a.result] for a in AuditEntry.query.order_by(AuditEntry.id.desc()).limit(30)]
        return jsonify(out)

    @app.post("/manage")
    @roles("organizer")
    def manage():
        f = request.form; a = f.get("action"); title = f.get("title", "").strip()[:120]
        cap = f.get("capacity", 0, type=int); i = f.get("id", 0, type=int)
        old = new = ""
        if a == "event" and title and 0 < cap <= 10000:
            db.session.add(Event(title=title, capacity=cap)); new = title
        elif a == "session" and title and (e := db.session.get(Event, i)) and 0 < cap <= e.capacity:
            db.session.add(Session(event_id=i, title=title, capacity=cap)); new = title
        elif a == "capacity" and (s := db.session.get(Session, i)) and max(s.taken, 1) <= cap <= db.session.get(Event, s.event_id).capacity:
            old, new, s.capacity = str(s.capacity), str(cap), cap
        elif a == "revoke" and (p := db.session.get(ParticipantCode, i)):
            old, new, p.revoked = "active", "revoked", True
        else:
            flash("Check the values. Session seats cannot exceed event capacity or fall below seats taken.")
            audit(g.user.campus_id, str(a), "rejected"); db.session.commit(); return redirect("/")
        audit(g.user.campus_id, a, "success", old, new); db.session.commit(); return redirect("/")

    @app.cli.command("seed")
    def seed_cmd(): seed(); print("Seeded")

    if os.getenv("VERCEL"):
        with app.app_context(): db.create_all(); seed()
    return app

def seed():
    if User.query.first(): return
    pw = os.getenv("SEED_PASSWORD", "Ripple@123")
    for cid, name, role in [("ORG-001", "Meera Nair", "organizer"), ("VOL-001", "Arun Das", "volunteer"), ("STU-001", "Ananya R", "participant")]:
        db.session.add(User(campus_id=cid, name=name, role=role, password=generate_password_hash(pw)))
    e = Event(title="Campus Workshop Day", capacity=60); db.session.add(e); db.session.flush()
    for t, c in [("WS-101 IoT Basics", 10), ("WS-102 PCB Design", 12), ("WS-103 Python Lab", 7)]:
        db.session.add(Session(event_id=e.id, title=t, capacity=c))
    db.session.commit()

app = create_app()
