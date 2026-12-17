"""Operational telemetry without requests, message contents, or session credentials."""
import asyncio
import contextvars
import json
import logging
import os
import time
from urllib.parse import urlsplit
from datetime import date
from pathlib import Path
from contextlib import asynccontextmanager

from fastapi import HTTPException
from pydantic import BaseModel, Field
from backend.config import settings
from backup import backup

usage = contextvars.ContextVar("usage", default=None)
audio_duration = contextvars.ContextVar("audio_duration", default=0)


def count_whisper():
    meter = usage.get()
    if meter is not None:
        meter[5] += audio_duration.get()


def groq_snapshot(headers, model=None):
    meter = usage.get()
    if meter is None or urlsplit(settings.llm_base_url).hostname != "api.groq.com":
        return
    try:
        limit = int(headers["x-ratelimit-limit-requests"])
        remaining = int(headers["x-ratelimit-remaining-requests"])
    except (KeyError, ValueError, TypeError):
        return
    meter[6] = (model or settings.llm_model, time.time(), limit, remaining)


def quotas(conn, today):
    # Estimates for Eduvia only. Other apps can use the same provider accounts.
    balance = max(0, round(10000 - today["neurons"] - today["voiceNeurons"], 1))
    result = dict(neurons=balance, images=int(balance / 57.6), minutes=int(balance / 46.63))
    if urlsplit(settings.llm_base_url).hostname == "api.groq.com":
        row = conn.execute("SELECT stamp, ceiling, remaining FROM groq_limits WHERE model=?",
                           (settings.llm_model,)).fetchone()
        if row:
            result["snapshot"] = dict(row)
        if settings.llm_model == "openai/gpt-oss-20b":
            calls, tokens = conn.execute(
                "SELECT COALESCE(SUM(calls),0),COALESCE(SUM(incoming+outgoing),0) FROM events WHERE stamp>=?",
                (time.time()-86400,)).fetchone()
            result["groq"] = dict(tokens=max(0, 200000-int(tokens)), calls=max(0, 100-int(calls)))
    return result


def count_image(steps):
    meter = usage.get()
    if meter is not None:
        meter[3] += 1
        # FLUX.1 Schnell defaults to 1024 × 1024 (four 512 px tiles).
        meter[4] += 4 * 4.8 + steps * 9.6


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
        CREATE TABLE IF NOT EXISTS image_usage(stamp REAL, images INTEGER, neurons REAL);
        CREATE TABLE IF NOT EXISTS voice_usage(stamp REAL, seconds REAL);
        CREATE TABLE IF NOT EXISTS groq_limits(model TEXT PRIMARY KEY, stamp REAL, ceiling INTEGER, remaining INTEGER);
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
        stamp = time.time()
        conn.execute("INSERT INTO events VALUES(?,?,?,?,?,?,?)",(
            stamp,getattr(request.state,"role","public"),request.method+" "+route,response.status_code,*meter[:3]))
        if meter[3]:
            conn.execute("INSERT INTO image_usage VALUES(?,?,?)", (stamp, *meter[3:5]))
        if meter[5]:
            conn.execute("INSERT INTO voice_usage VALUES(?,?)", (stamp, meter[5]))
        if meter[6]:
            conn.execute("INSERT INTO groq_limits VALUES(?,?,?,?) ON CONFLICT(model) DO UPDATE SET "
                         "stamp=excluded.stamp, ceiling=excluded.ceiling, remaining=excluded.remaining "
                         "WHERE groq_limits.stamp <= excluded.stamp", meter[6])


def install(app,db):
    @app.middleware("http")
    async def audit(request,call_next):
        meter=[0,0,0,0,0,0,None]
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
            def consumption(start):
                totals = conn.execute(
                    "SELECT COALESCE(SUM(calls),0),COALESCE(SUM(incoming),0),COALESCE(SUM(outgoing),0) FROM events WHERE stamp>=?", (start,)
                ).fetchone()
                images, neurons = conn.execute(
                    "SELECT COALESCE(SUM(images),0),COALESCE(SUM(neurons),0) FROM image_usage WHERE stamp>=?", (start,)
                ).fetchone()
                calls, incoming, outgoing = map(int, totals)
                seconds = conn.execute("SELECT COALESCE(SUM(seconds),0) FROM voice_usage WHERE stamp>=?", (start,)).fetchone()[0]
                return dict(calls=calls, incoming=incoming, outgoing=outgoing,
                            voiceNeurons=round(seconds * 46.63 / 60, 1), minutes=round(seconds / 60, 2),
                            images=int(images), neurons=round(neurons, 1))
            cumulative = consumption(0)
            today = consumption(int(time.time()) // 86400 * 86400)
            calls, inc, out = cumulative["calls"], cumulative["incoming"], cumulative["outgoing"]
            audio=conn.execute("SELECT count(*) FROM events WHERE action LIKE 'POST /voice/%'").fetchone()[0]
            try:
                cost=(inc*float(os.environ["LLM_INPUT_USD_M"])+out*float(os.environ["LLM_OUTPUT_USD_M"]))/1e6
            except (TypeError,ValueError,KeyError):
                cost=None
            return dict(events=records("1=1"),errors=records("status>=400"),calls=calls or 0,
                        consumption=dict(today=today, cumulative=cumulative, model=settings.llm_model,
                                         quotas=quotas(conn, today)),
                        incoming=inc or 0,outgoing=out or 0,cost=cost,audioCalls=audio,
                        llm=health(settings.use_mocks,"calls>0 OR action IN ('POST /chat','POST /api/generate','POST /api/advice')"),
                        audio=health(USE_MOCK_AUDIO,"action LIKE 'POST /voice/%'"),
                        backups=[dict(r) for r in conn.execute("SELECT * FROM snapshots ORDER BY day DESC LIMIT 7")])
