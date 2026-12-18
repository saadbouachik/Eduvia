"""Single-class workspace and server-side access control."""
import json
import hashlib
import re
from backend import passkeys
from backend import school
from backend import operations
from backend import recovery
from backend.schemas import TitleArt
from typing import Literal
import os
import secrets
import time
from collections import defaultdict, deque
from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, field_validator


class Child(BaseModel):
    group: str = ""
    id: str = Field(pattern=r"^[0-9]{3,12}$")
    n: str = Field(min_length=1, max_length=100)
    h: list[str]

    @field_validator("h")
    @classmethod
    def active_profiles(cls, values):
        return [value for value in values if value not in {"focus", "motor"}]


class Slide(BaseModel):
    heading: str = ""
    picture: str = Field(default="",max_length=350000,pattern=r"^(|data:image/jpeg;base64,[A-Za-z0-9+/=]+)$")
    e: str
    t: str
    d: str


class Lesson(TitleArt):
    catalog_id: str | None = None
    groups: list[str] = Field(default_factory=list)
    students: list[str] = Field(default_factory=list)
    day: int = Field(default=0,ge=0,le=7)
    question: school.Question | None = None
    id: int
    course_id: str | None = None
    ti: str
    l: str = Field(pattern="^(ar|fr)$")
    m: str = Field(pattern="^(ar|fr|ma)$")
    em: str
    ok: bool
    r: str
    sl: list[Slide]


class Workspace(BaseModel):
    groups: list[str] = Field(default_factory=list)
    revision: int
    K: list[Child]
    L: list[Lesson]


class Credentials(BaseModel):
    username: str = Field(pattern=r"^[a-zA-Z0-9._@-]{3,80}$")
    role: Literal["parent", "teacher"]
    password: str = Field(pattern=r"^[0-9]{4}$")


class Account(Credentials):
    recovery_email: str | None = Field(default=None, max_length=254)
    children: list[str] = Field(default_factory=list)
    password: str = Field(default="", pattern=r"^([0-9]{4})?$")


def digest(password, salt):
    return hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)


def read(conn):
    row = conn.execute("SELECT data FROM classroom WHERE id=1").fetchone()
    return json.loads(row[0]) if row else dict(revision=0, K=[], L=[])


def install(app, db):
    with db() as conn:
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS classroom(id INTEGER PRIMARY KEY, data TEXT);
        CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY, child TEXT, expires REAL);
        CREATE TABLE IF NOT EXISTS results(child TEXT, lesson INTEGER, correct INTEGER, stamp REAL);
        CREATE TABLE IF NOT EXISTS accounts(username TEXT PRIMARY KEY, role TEXT NOT NULL,
            salt BLOB NOT NULL, digest BLOB NOT NULL);
        CREATE TABLE IF NOT EXISTS family(username TEXT, child TEXT, PRIMARY KEY(username,child));
        """)
        school.init(conn)
        operations.init(conn)
        conn.commit()
        conn.execute("BEGIN IMMEDIATE")
        workspace = read(conn)
        changed = False
        for child in workspace["K"]:
            profiles = child.get("h", [])
            if isinstance(profiles, list):
                active = Child.active_profiles(profiles)
                if active != profiles:
                    child["h"] = active
                    changed = True
        if changed:
            conn.execute("UPDATE classroom SET data=? WHERE id=1", (json.dumps(workspace),))
        recovery.init(conn)
        if "pin_ready" not in {r[1] for r in conn.execute("PRAGMA table_info(accounts)")}:
            conn.execute("ALTER TABLE accounts ADD COLUMN pin_ready INTEGER NOT NULL DEFAULT 0")
        conn.execute("""CREATE TABLE IF NOT EXISTS pin_failures(
            username TEXT PRIMARY KEY, failures INTEGER, expires REAL)""")
        if "role" not in {r[1] for r in conn.execute("PRAGMA table_info(sessions)")}:
            conn.execute("DELETE FROM sessions")
            conn.execute("ALTER TABLE sessions ADD COLUMN role TEXT")
            conn.execute("ALTER TABLE sessions ADD COLUMN username TEXT")
    attempts = defaultdict(deque)
    public = {"/", "/classroom.js", "/health", "/api/adult/login", "/api/adult/recover",
              "/api/adult/recover/verify", "/api/child/login", "/api/logout", "/api/account/login"}

    public.update(passkeys.LOGIN)
    public.update({recovery.REQUEST,recovery.VERIFY})
    recovery.install(app,db,digest)
    public.update({"/eduvia.png", "/manifest.webmanifest", "/mobile.js", "/sw.js",
                   "/icon/192.png", "/icon/512.png"})
    public.add("/school.js")
    public.add("/lessons.js")

    def session(request: Request, child=None, role="admin", username=None, expected_digest=None, expected_handle=None):
        token = secrets.token_urlsafe(32)
        with db() as conn:
            conn.execute("DELETE FROM sessions WHERE expires<=?", (time.time(),))
            if expected_handle and not conn.execute("SELECT 1 FROM passkeys WHERE child=? AND handle=?",
                                                    (child, expected_handle)).fetchone():
                raise HTTPException(401, "Clé révoquée.")
            if username and not conn.execute("SELECT 1 FROM accounts WHERE username=? AND digest=?",
                                             (username, expected_digest)).fetchone():
                raise HTTPException(401, "Compte modifié. Reconnecte-toi.")
            conn.execute("INSERT INTO sessions VALUES(?,?,?,?,?)",
                         (token, child, time.time()+3600, role, username))
        response = JSONResponse({"ok": True, "role": role})
        response.set_cookie(request.state.cookie_name, token, httponly=True, samesite="strict",
                            secure=os.getenv("COOKIE_SECURE") == "true", max_age=3600)
        return response

    passkeys.install(app, db, read, session)
    school.install(app,db,read)

    @app.middleware("http")
    async def guard(request: Request, call_next):
        path = request.url.path
        # An opaque tab identifier only selects a cookie. Authentication still
        # requires its server-issued HttpOnly token, with the session role.
        tab = request.headers.get("X-Eduvia-Tab", "")
        if path.startswith("/audio/") and not tab:
            tab = request.query_params.get("tab", "")
        if tab and not re.fullmatch("[0-9a-f]{32}", tab):
            return JSONResponse({"detail": "Onglet invalide."}, 400)
        request.state.cookie_name = "nc_" + tab if tab else "nc"
        request.state.session_token = request.cookies.get(request.state.cookie_name)
        if path in passkeys.LOGIN or path in passkeys.REGISTER or path.endswith(("/login", "/change-code", "/recover", "/recover/verify")):
            queue = attempts[request.client.host, path]
            now = time.monotonic()
            while queue and queue[0] < now-60:
                queue.popleft()
            if len(queue) >= 8:
                return JSONResponse({"detail": "Trop de tentatives. Réessaie dans une minute."}, 429)
            queue.append(now)
        if path not in public and not (path=="/api/branding" and request.method=="GET"):
            with db() as conn:
                row = conn.execute("SELECT child,role,username FROM sessions WHERE token=? AND expires>?",
                                   (request.state.session_token, time.time())).fetchone()
                if not row:
                    return JSONResponse({"detail": "Session expirée. Reconnecte-toi."}, 401)
                request.state.child, role, request.state.username = row
                request.state.role = role
                allowed = False
                if role == "admin":
                    allowed = path in {"/api/adult/change-code", "/api/accounts", "/docs","/api/assign-legacy","/api/operations","/api/branding",
                                       "/docs/oauth2-redirect", "/openapi.json", "/redoc"}
                elif role == "teacher":
                    allowed = path in {"/api/class", "/courses", passkeys.MANAGE,"/api/generate"}
                    request.state.allowed = {r[0] for r in conn.execute(
                        "SELECT id FROM documents WHERE teacher=?", (request.state.username,))}
                    if path.startswith("/courses/"):
                        allowed = path.split("/")[2] in request.state.allowed
                elif role == "parent":
                    allowed = path == "/api/class" and request.method == "GET"
                elif role == "kid":
                    allowed = path in passkeys.REGISTER or path in {"/api/activity","/api/practice","/api/reading"} or (path == "/api/class" and request.method == "GET")
                    if path == "/chat":
                        workspace=read(conn)
                        lessons = school.permitted(workspace,row[0])
                        request.state.allowed = {l.get("course_id") for l in lessons}
                        request.state.lessons = {l["id"]: l for l in lessons}
                        request.state.preferences = next((k["h"] for k in workspace["K"] if k["id"]==row[0]),[])
                if role in ("teacher","parent"):
                    allowed |= path in {"/api/contacts","/api/messages","/api/advice"}
                if role in ("teacher", "kid"):
                    allowed |= path in {"/chat", "/api/illustration", "/voice/transcribe", "/voice/synthesize",
                                        "/commands"} or path.startswith("/audio/")
                if not allowed:
                    return JSONResponse({"detail": "Accès interdit pour ce profil."}, 403)
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Frame-Options"] = "DENY"
        return response

    @app.post("/api/account/login")
    def account_login(body: Credentials, request: Request):
        name = body.username.lower()
        with db() as conn:
            row = conn.execute("SELECT salt,digest FROM accounts WHERE username=? AND role=? AND pin_ready=1",
                               (name, body.role)).fetchone()
        candidate = digest(body.password, row["salt"] if row else bytes(16))
        valid = row and secrets.compare_digest(row["digest"], candidate)
        with db() as conn:
            conn.execute("BEGIN IMMEDIATE")
            now = time.time()
            conn.execute("DELETE FROM pin_failures WHERE expires<=?", (now,))
            attempt = conn.execute("SELECT failures FROM pin_failures WHERE username=?", (name,)).fetchone()
            if attempt and attempt[0] >= 5:
                raise HTTPException(429, "Trop de tentatives. Réessaie dans cinq minutes ou utilise la récupération par Gmail.")
            if valid:
                conn.execute("DELETE FROM pin_failures WHERE username=?", (name,))
            else:
                conn.execute("INSERT OR REPLACE INTO pin_failures VALUES(?,?,?)",
                             (name, attempt[0]+1 if attempt else 1, now+300))
        if not valid:
            raise HTTPException(401, "Identifiant, mot de passe ou espace incorrect.")
        return session(request, role=body.role, username=name, expected_digest=candidate)

    @app.get("/api/accounts")
    def directory():
        with db() as conn:
            children = [{"id": k["id"], "n": k["n"]} for k in read(conn)["K"]]
            accounts = [dict(r, children=[]) for r in conn.execute(
                "SELECT username,role,recovery_email,pin_ready FROM accounts ORDER BY username")]
            by_name = {a["username"]: a for a in accounts}
            for name, child in conn.execute("SELECT username,child FROM family"):
                by_name[name]["children"].append(child)
            active = conn.execute("SELECT count(*) FROM sessions WHERE expires>?", (time.time(),)).fetchone()[0]
            data=read(conn)
            legacy=any(not x.get("owner") for x in data["K"]+data["L"]) or bool(conn.execute(
                "SELECT 1 FROM documents WHERE teacher IS NULL").fetchone())
            archived=[r[0] for r in conn.execute("SELECT teacher FROM groups_by_teacher WHERE teacher LIKE 'retired:%'")]
        return {"accounts": accounts, "children": children, "active": active,"legacy":legacy,"archived":archived}

    @app.post("/api/accounts")
    @app.put("/api/accounts")
    def manage_account(body: Account, request: Request):
        name = body.username.lower()
        create = request.method == "POST"
        if create and not body.password:
            raise HTTPException(422, "Choisis un mot de passe de 4 chiffres.")
        salt = secrets.token_bytes(16)
        hashed = digest(body.password, salt) if body.password else None
        with db() as conn:
            conn.execute("BEGIN IMMEDIATE")
            existing = conn.execute("SELECT role,recovery_email FROM accounts WHERE username=?", (name,)).fetchone()
            if create and existing:
                raise HTTPException(409, "Identifiant déjà utilisé.")
            if not create and (not existing or existing[0] != body.role):
                raise HTTPException(409, "Compte introuvable ou rôle différent.")
            address = recovery.gmail_address(body.recovery_email if create or body.recovery_email is not None else existing["recovery_email"])
            ids = set(body.children)
            if (body.role == "parent") != bool(ids) or not ids.issubset({k["id"] for k in read(conn)["K"]}):
                raise HTTPException(422, "Seul un parent doit être lié à un ou plusieurs élèves existants.")
            if create:
                conn.execute("INSERT INTO accounts(username,role,salt,digest,recovery_email,pin_ready) VALUES(?,?,?,?,?,1)",
                             (name, body.role, salt, hashed, address))
            elif hashed:
                conn.execute("UPDATE accounts SET salt=?,digest=?,pin_ready=1 WHERE username=?", (salt, hashed, name))
            if hashed:
                conn.execute("DELETE FROM pin_failures WHERE username=?", (name,))
            if not create:
                conn.execute("UPDATE accounts SET recovery_email=? WHERE username=?", (address,name))
            conn.execute("DELETE FROM password_resets WHERE username=?", (name,))
            conn.execute("DELETE FROM sessions WHERE username=?", (name,))
            conn.execute("DELETE FROM family WHERE username=?", (name,))
            for child, in conn.execute("SELECT child FROM threads WHERE parent=?", (name,)).fetchall():
                if child not in ids:
                    school.drop_threads(conn,"parent=? AND child=?",(name,child))
            conn.executemany("INSERT INTO family VALUES(?,?)", [(name, child) for child in ids])
        return {"ok": True}

    @app.delete("/api/accounts")
    def revoke(username: str):
        with db() as conn:
            conn.execute("BEGIN IMMEDIATE")
            if not conn.execute("SELECT 1 FROM accounts WHERE username=?",(username,)).fetchone():
                raise HTTPException(404,"Compte inconnu.")
            data=read(conn)
            archived="retired:"+username+":"+secrets.token_hex(4)
            for item in data["K"]+data["L"]:
                if item.get("owner")==username:
                    item["owner"]=archived
            conn.execute("UPDATE classroom SET data=? WHERE id=1",(json.dumps(data),))
            updated=conn.execute("UPDATE documents SET teacher=? WHERE teacher=?",(archived,username))
            if updated.rowcount:
                conn.execute("INSERT OR IGNORE INTO groups_by_teacher VALUES(?,'[]',0)",(username,))
            conn.execute("UPDATE groups_by_teacher SET teacher=? WHERE teacher=?",(archived,username))
            school.drop_threads(conn,"teacher=? OR parent=?",(username,username))
            conn.execute("DELETE FROM sessions WHERE username=?", (username,))
            conn.execute("DELETE FROM family WHERE username=?", (username,))
            conn.execute("DELETE FROM password_resets WHERE username=?", (username,))
            conn.execute("DELETE FROM pin_failures WHERE username=?", (username,))
            conn.execute("DELETE FROM accounts WHERE username=?", (username,))
        return {"ok": True}

    @app.post("/api/logout")
    def logout(request: Request):
        with db() as conn:
            conn.execute("DELETE FROM sessions WHERE token=?", (request.state.session_token,))
        response = JSONResponse({"ok": True})
        response.delete_cookie(request.state.cookie_name)
        return response

    @app.post("/api/child/login")
    def login(body: dict, request: Request):
        with db() as conn:
            for k in read(conn)["K"]:
                if k["id"] == body.get("id") and k["n"].casefold() == str(body.get("n")).casefold():
                    return session(request, k["id"], "kid")
        raise HTTPException(401, "Prénom ou identifiant incorrect.")

    @app.get("/api/class")
    def load(request: Request):
        child = request.state.child
        with db() as conn:
            data = read(conn)
            full=data
            if request.state.role == "parent":
                linked = {r[0] for r in conn.execute("SELECT child FROM family WHERE username=?",
                                                     (request.state.username,))}
                # The real child ID is a login credential. Use report-local keys instead.
                keys = {k["id"]: f"child-{i}" for i, k in enumerate(
                    k for k in data["K"] if k["id"] in linked)}
                kids = [{"id": keys[k["id"]], "n": k["n"]} for k in data["K"] if k["id"] in keys]
                assigned={l["id"]:l for child_id in linked for l in school.permitted(data,child_id)}
                lessons = [{"id": l["id"], "ti": l["ti"]} for l in assigned.values()]
                rows = conn.execute("""
                    SELECT r.child, lesson, count(*) AS total, sum(correct) AS wins, max(stamp) AS last
                    FROM results r JOIN family f ON r.child=f.child WHERE f.username=?
                    GROUP BY r.child,lesson ORDER BY last DESC
                """, (request.state.username,))
                return {"K": kids, "L": lessons,
                        "progress":{ref:school.summary(conn,data,k) for ref,k in school.visible(conn,data,request).items()},
                        "stats": [dict(r, child=keys[r["child"]]) for r in rows if r["child"] in keys]}
            if child:
                data={"K":[k for k in full["K"] if k["id"] == child]}
                data["L"] = [{k:v for k,v in l.items() if k not in ("groups","students","owner","question")}
                             for l in school.permitted(full,child)]
                for lesson,original in zip(data["L"],school.permitted(full,child)):
                    if original.get("question"):
                        lesson["question"]={key:original["question"][key] for key in ("prompt","choices")}
            else:
                data=school.teacher_view(conn,data,request.state.username)
            ids={k["id"] for k in data["K"]}
            data["progress"]={k["id"]:school.summary(conn,full,k) for k in data["K"]}
            data["keys"] = [r[0] for r in conn.execute(
                "SELECT child FROM passkeys WHERE ? IS NULL OR child=?", (child, child)) if r[0] in ids]
            data["stats"] = [dict(r) for r in conn.execute("""
                SELECT child, lesson, count(*) AS total, sum(correct) AS wins, max(stamp) AS last
                FROM results WHERE ? IS NULL OR child=? GROUP BY child,lesson ORDER BY last DESC
            """, (child, child)) if r["child"] in ids]
            return data

    @app.put("/api/class")
    def save(body: Workspace, request: Request):
        if request.state.child:
            raise HTTPException(403, "Accès adulte requis.")
        for items in (body.K, body.L):
            if len({x.id for x in items}) != len(items):
                raise HTTPException(422, "Identifiant en double.")
        with db() as conn:
            conn.execute("BEGIN IMMEDIATE")
            old = read(conn)
            return school.save_workspace(conn,old,body,request.state.username)

    @app.post("/api/practice")
    def practice(request: Request, body: dict):
        child = request.state.child
        with db() as conn:
            lesson = next((l for l in school.permitted(read(conn),child) if l["id"] == body.get("id")), None)
            if not child or not lesson:
                raise HTTPException(403, "Exercice indisponible.")
            q=lesson.get("question") if body.get("exercise") else None
            title=q["choices"][q["correct"]] if q else lesson["ti"]
            correct = title == body.get("answer")
            conn.execute("INSERT INTO results VALUES(?,?,?,?)", (child, lesson["id"], correct, time.time()))
        return {"correct": correct, "title":title,"explanation":q["explanation"] if q else lesson["r"]}

    operations.install(app,db)
    return session
