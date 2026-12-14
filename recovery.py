"""Shared SMTP transport and password recovery for teacher and parent accounts."""
import logging
import os
import re
import secrets
import smtplib
import ssl
import time
from email.message import EmailMessage
from typing import Literal

from fastapi import BackgroundTasks, HTTPException
from pydantic import BaseModel, Field

REQUEST = "/api/account/recover"
VERIFY = REQUEST + "/verify"


def gmail_address(value):
    address = (value or "").strip().lower()
    if not re.fullmatch(r"[a-z0-9]+(?:\.[a-z0-9]+)*(?:\+[a-z0-9._-]+)?@gmail\.com", address) or len(address.split("@")[0]) > 64:
        raise HTTPException(422, "Indique une adresse de récupération valide en @gmail.com.")
    return address


def smtp_config():
    host = os.getenv("SMTP_HOST", "").strip()
    username = os.getenv("SMTP_USERNAME", "").strip()
    password = os.getenv("SMTP_PASSWORD", "")
    sender = os.getenv("SMTP_FROM", "").strip() or username
    if host.casefold() == "smtp.gmail.com":
        password = "".join(password.split())
        if not username or len(password) != 16:
            raise HTTPException(503, "Le responsable doit configurer le mot de passe d’application Gmail.")
    if not host or not sender or (username and not password):
        raise HTTPException(503, "La récupération par e-mail doit être configurée par le responsable.")
    return host, username, password, sender


def send_code(recipient, code, purpose):
    host, username, password, sender = smtp_config()
    try:
        mail = EmailMessage()
        mail["Subject"] = f"Nour Classe — {purpose}"
        mail["From"] = sender
        mail["To"] = recipient
        mail.set_content(f"Bonjour,\n\nVotre code de récupération Nour Classe est {code}.\n"
                         "Ce code est valable 10 minutes pour une seule utilisation. "
                         "Ne le communiquez à personne. Si vous n’avez pas fait cette demande, ignorez ce message.")
        port = int(os.getenv("SMTP_PORT", "587"))
        context = ssl.create_default_context()
        use_ssl = os.getenv("SMTP_SSL", "false").strip().lower() == "true"
        client = (smtplib.SMTP_SSL(host, port, timeout=15, context=context)
                  if use_ssl else smtplib.SMTP(host, port, timeout=15))
        with client as smtp:
            if not use_ssl:
                smtp.starttls(context=context)
            if username:
                smtp.login(username, password)
            smtp.send_message(mail)
    except (OSError, smtplib.SMTPException, ValueError) as error:
        logging.error("Échec de récupération par e-mail (%s)", type(error).__name__)
        raise HTTPException(503, "Envoi impossible pour le moment. Réessaie plus tard.") from error


class Identity(BaseModel):
    username: str = Field(pattern=r"^[a-zA-Z0-9._@-]{3,80}$")
    role: Literal["parent", "teacher"]


class Reset(Identity):
    code: str = Field(pattern=r"^[0-9]{6}$")
    new_password: str = Field(pattern=r"^[0-9]{4}$")


def init(conn):
    if "recovery_email" not in {r[1] for r in conn.execute("PRAGMA table_info(accounts)")}:
        conn.execute("ALTER TABLE accounts ADD COLUMN recovery_email TEXT")
    conn.execute("""CREATE TABLE IF NOT EXISTS password_resets(
        username TEXT PRIMARY KEY, salt BLOB NOT NULL, digest BLOB NOT NULL,
        issued REAL NOT NULL, attempts INTEGER NOT NULL)""")


def install(app, db, digest):
    def issue(username, role):
        code = f"{secrets.randbelow(1_000_000):06d}"
        salt = secrets.token_bytes(16)
        with db() as conn:
            conn.execute("BEGIN IMMEDIATE")
            now = time.time()
            conn.execute("DELETE FROM password_resets WHERE issued<=?", (now-600,))
            row = conn.execute("SELECT recovery_email FROM accounts WHERE username=? AND role=?",
                               (username, role)).fetchone()
            if not row or not row[0] or conn.execute(
                    "SELECT 1 FROM password_resets WHERE username=? AND issued>?", (username, now-60)).fetchone():
                return
            conn.execute("INSERT OR REPLACE INTO password_resets VALUES(?,?,?,?,5)",
                         (username, salt, digest(code, salt), now))
        try:
            label = "professeur" if role == "teacher" else "parent"
            send_code(row[0], code, f"réinitialisation du mot de passe {label} ({username})")
        except HTTPException:
            with db() as conn:
                conn.execute("DELETE FROM password_resets WHERE username=? AND salt=?", (username, salt))

    @app.post(REQUEST)
    def request_code(body: Identity, background: BackgroundTasks):
        smtp_config()
        background.add_task(issue, body.username.lower(), body.role)
        return {"ok": True}

    @app.post(VERIFY)
    def reset(body: Reset):
        name = body.username.lower()
        with db() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("""SELECT r.* FROM password_resets r JOIN accounts a USING(username)
                WHERE username=? AND role=? AND attempts>0 AND issued>?""",
                (name, body.role, time.time()-600)).fetchone()
            if row and secrets.compare_digest(row["digest"], digest(body.code, row["salt"])):
                salt = secrets.token_bytes(16)
                conn.execute("UPDATE accounts SET salt=?,digest=?,pin_ready=1 WHERE username=?",
                             (salt, digest(body.new_password, salt), name))
                conn.execute("DELETE FROM pin_failures WHERE username=?", (name,))
                conn.execute("DELETE FROM password_resets WHERE username=?", (name,))
                conn.execute("DELETE FROM sessions WHERE username=?", (name,))
                return {"ok": True}
            if row:
                conn.execute("UPDATE password_resets SET attempts=attempts-1 WHERE username=?", (name,))
        raise HTTPException(401, "Code incorrect ou expiré. Vérifie le code ou demande un nouvel envoi.")
