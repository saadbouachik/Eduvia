"""Operational telemetry without requests, message contents, or session credentials."""
import asyncio
import contextvars
import json
import logging
import os
import time
from datetime import date
from pathlib import Path
from contextlib import asynccontextmanager

from fastapi import HTTPException
from pydantic import BaseModel, Field
from backend.config import settings
from backup import backup

usage = contextvars.ContextVar("usage", default=None)


def count(payload):
    meter = usage.get()
    if meter is not None:
        tokens = payload.get("usage") or {}
        meter[0] += 1
        meter[1] += int(tokens.get("prompt_tokens") or 0)
        meter[2] += int(tokens.get("completion_tokens") or 0)


class Brand(BaseModel):
    name: str = Field(min_length=1,max_length=60)
    logo: str = Field(default="",max_length=180000,pattern=r"^(|data:image/(png|jpeg|webp);base64,[A-Za-z0-9+/=]+)$")


def init(conn):
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS branding(id INTEGER PRIMARY KEY, data TEXT);
        CREATE TABLE IF NOT EXISTS events(stamp REAL, role TEXT, action TEXT, status INTEGER,
            calls INTEGER, incoming INTEGER, outgoing INTEGER);
        CREATE TABLE IF NOT EXISTS snapshots(day TEXT PRIMARY KEY, status TEXT);
    """)


def daily(db,root):
    if os.getenv("DATABASE_URL"):
        return  # backup.py only handles SQLite.
    day=date.today().isoformat()
    with db() as conn:
        if not conn.execute("INSERT OR IGNORE INTO snapshots VALUES(?,?)",(day,"En cours")).rowcount:
            return
    try:
        backup(root,root/"backups"/("auto-"+day))
        status="Terminée"
    except Exception:
        logging.exception("Sauvegarde automatique impossible")
        status="Échec"
    with db() as conn:
        conn.execute("UPDATE snapshots SET status=? WHERE day=?",(status,day))


@asynccontextmanager
async def lifespan(app):
    from main import DATA_DIR,db
    async def clock():
        while True:
            await asyncio.sleep(60)
            try:
                await asyncio.to_thread(daily,db,DATA_DIR)
            except Exception:
                logging.exception("Planification des sauvegardes")
            await asyncio.sleep(3540)
    task=asyncio.create_task(clock())
    try:
        yield
    finally:
        task.cancel()


def record(db,request,response,meter):
    path=request.url.path
    if path in {"/","/health","/api/contacts","/api/branding","/api/activity","/classroom.js"} and response.status_code<400:
        return
    route=getattr(request.scope.get("route"),"path","inconnue")
    with db() as conn:
        conn.execute("INSERT INTO events VALUES(?,?,?,?,?,?,?)",(
            time.time(),getattr(request.state,"role","public"),request.method+" "+route,response.status_code,*meter))


def install(app,db):
    @app.middleware("http")
    async def audit(request,call_next):
        meter=[0,0,0]
        token=usage.set(meter)
        try:
            response=await call_next(request)
            return response
        finally:
            usage.reset(token)
            try:
                from fastapi import Response
                record(db,request,locals().get("response",Response(status_code=500)),meter)
            except Exception:
                logging.exception("Journal indisponible")

    @app.get("/api/branding")
    def branding():
        with db() as conn:
            row=conn.execute("SELECT data FROM branding WHERE id=1").fetchone()
            data = json.loads(row[0]) if row else {"name":"Eduvia","logo":""}
            if data["name"] == "Nour Classe":
                data["name"] = "Eduvia"
            return data

    @app.put("/api/branding")
    def customize(body:Brand):
        if not body.name.strip():
            raise HTTPException(422,"Nom requis.")
        with db() as conn:
            conn.execute("INSERT OR REPLACE INTO branding VALUES(1,?)",(body.model_dump_json(),))
        return body

    @app.get("/api/operations")
    def monitor():
        from backend.services import USE_MOCK_AUDIO
        with db() as conn:
            def records(where,limit=25):
                return [dict(row) for row in conn.execute(
                    "SELECT * FROM events WHERE "+where+" ORDER BY stamp DESC LIMIT ?",(limit,))]
            def health(mock,where):
                hits=records(where,1)
                if mock:
                    return "Simulation"
                if not hits:
                    return "Aucun appel observé"
                return "Dernier appel HTTP "+str(hits[0]["status"])
            calls,inc,out=conn.execute("SELECT sum(calls),sum(incoming),sum(outgoing) FROM events").fetchone()
            audio=conn.execute("SELECT count(*) FROM events WHERE action LIKE 'POST /voice/%'").fetchone()[0]
            try:
                cost=(inc*float(os.environ["LLM_INPUT_USD_M"])+out*float(os.environ["LLM_OUTPUT_USD_M"]))/1e6
            except (TypeError,ValueError,KeyError):
                cost=None
            return dict(events=records("1=1"),errors=records("status>=400"),calls=calls or 0,
                        incoming=inc or 0,outgoing=out or 0,cost=cost,audioCalls=audio,
                        llm=health(settings.use_mocks,"calls>0 OR action IN ('POST /chat','POST /api/generate','POST /api/advice')"),
                        audio=health(USE_MOCK_AUDIO,"action LIKE 'POST /voice/%'"),
                        backups=[dict(r) for r in conn.execute("SELECT * FROM snapshots ORDER BY day DESC LIMIT 7")])
