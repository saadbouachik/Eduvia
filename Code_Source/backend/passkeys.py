"""Discoverable WebAuthn credentials for individual student accounts."""
import json
import os
import secrets
import sqlite3
import time
from urllib.parse import urlsplit

from fastapi import HTTPException, Request
from webauthn import (
    generate_authentication_options, generate_registration_options, options_to_json,
    verify_authentication_response, verify_registration_response,
)
from webauthn.helpers import bytes_to_base64url
from webauthn.helpers.exceptions import WebAuthnException
from webauthn.helpers.structs import (
    AuthenticatorAttachment, AuthenticatorSelectionCriteria,
    ResidentKeyRequirement, UserVerificationRequirement,
)

BASE = "/api/passkeys"
LOGIN = {BASE + "/login/options", BASE + "/login/verify"}
REGISTER = {BASE + "/register/options", BASE + "/register/verify"}
MANAGE = BASE + "/revoke"
UV = UserVerificationRequirement.REQUIRED


def configured_origin():
    configured = os.getenv("WEBAUTHN_ORIGIN", "").strip().rstrip("/")
    if configured:
        return configured
    port = int(os.getenv("PORT", "8000"))
    return "http://localhost" if port == 80 else f"http://localhost:{port}"


def site(request):
    origin = configured_origin()
    url = urlsplit(origin)
    if not url.hostname or (url.scheme != "https" and not (
            url.scheme == "http" and url.hostname == "localhost")):
        raise HTTPException(503, "Les clés d’accès nécessitent HTTPS ou localhost.")
    if request.headers.get("origin") != origin:
        raise HTTPException(403, f"Ouvre Eduvia sur {origin} pour utiliser les clés d’accès.")
    return origin, url.hostname


def install(app, db, read, session):
    with db() as conn:
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS passkeys(
            child TEXT PRIMARY KEY, credential TEXT UNIQUE NOT NULL, handle BLOB NOT NULL,
            public_key BLOB NOT NULL, counter INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS key_requests(
            ticket TEXT PRIMARY KEY, challenge BLOB NOT NULL, handle BLOB,
            owner TEXT, child TEXT, expires REAL NOT NULL);
        """)

    def begin(request, options, handle=None):
        ticket = secrets.token_urlsafe(32)
        child = request.state.child if handle else None
        with db() as conn:
            conn.execute("DELETE FROM key_requests WHERE expires<=?", (time.time(),))
            conn.execute("INSERT INTO key_requests VALUES(?,?,?,?,?,?)",
                         (ticket, options.challenge, handle, request.state.session_token if child else None,
                          child, time.time()+120))
        return {"ticket": ticket, "options": json.loads(options_to_json(options))}

    def consume(request, body, registering):
        origin, rp = site(request)
        ticket = body.get("ticket")
        if not isinstance(ticket, str) or not isinstance(body.get("credential"), dict):
            raise HTTPException(400, "Réponse incomplète.")
        with db() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("SELECT * FROM key_requests WHERE ticket=?", (ticket,)).fetchone()
            conn.execute("DELETE FROM key_requests WHERE ticket=?", (ticket,))
        if not row or row["expires"] <= time.time() or bool(row["child"]) != registering or (
                registering and (row["owner"] != request.state.session_token or
                                 row["child"] != request.state.child)):
            raise HTTPException(400, "Demande expirée. Recommence.")
        return row, dict(credential=body["credential"], expected_challenge=row["challenge"],
                         expected_origin=origin, expected_rp_id=rp, require_user_verification=True)

    @app.post(BASE + "/register/options")
    def register_options(request: Request):
        _, rp = site(request)
        child = request.state.child
        with db() as conn:
            kid = next((k for k in read(conn)["K"] if k["id"] == child), None)
            if not kid:
                raise HTTPException(403, "Profil indisponible.")
            if conn.execute("SELECT 1 FROM passkeys WHERE child=?", (child,)).fetchone():
                raise HTTPException(409, "Clé déjà activée. Le professeur peut la révoquer.")
        handle = secrets.token_bytes(32)
        options = generate_registration_options(
            rp_id=rp, rp_name="Eduvia", user_id=handle, user_name=kid["n"],
            user_display_name=kid["n"], timeout=90000,
            authenticator_selection=AuthenticatorSelectionCriteria(
                authenticator_attachment=AuthenticatorAttachment.PLATFORM,
                resident_key=ResidentKeyRequirement.REQUIRED, require_resident_key=True,
                user_verification=UV))
        return begin(request, options, handle)

    @app.post(BASE + "/register/verify")
    def register(request: Request, body: dict):
        row, args = consume(request, body, True)
        try:
            result = verify_registration_response(**args)
        except (WebAuthnException, ValueError, TypeError, KeyError, AttributeError) as exc:
            raise HTTPException(400, "La clé n’a pas pu être vérifiée.") from exc
        with db() as conn:
            conn.execute("BEGIN IMMEDIATE")
            if not conn.execute("SELECT 1 FROM sessions WHERE token=? AND child=? AND expires>?",
                                (row["owner"], row["child"], time.time())).fetchone():
                raise HTTPException(401, "Session expirée.")
            try:
                conn.execute("INSERT INTO passkeys VALUES(?,?,?,?,?)", (
                    row["child"], bytes_to_base64url(result.credential_id), row["handle"],
                    result.credential_public_key, result.sign_count))
            except sqlite3.IntegrityError as exc:
                raise HTTPException(409, "Clé déjà enregistrée.") from exc
        return {"ok": True}

    @app.post(BASE + "/login/options")
    def login_options(request: Request):
        _, rp = site(request)
        return begin(request, generate_authentication_options(rp_id=rp, user_verification=UV, timeout=90000))

    @app.post(BASE + "/login/verify")
    def login(request: Request, body: dict):
        _, args = consume(request, body, False)
        credential = args["credential"]
        error = HTTPException(401, "Clé non reconnue. Utilise la connexion classique.")
        if not isinstance(credential.get("id"), str) or not isinstance(credential.get("response"), dict):
            raise error
        with db() as conn:
            key = conn.execute("SELECT * FROM passkeys WHERE credential=?", (credential["id"],)).fetchone()
        if not key or credential["response"].get("userHandle") != bytes_to_base64url(key["handle"]):
            raise error
        try:
            result = verify_authentication_response(
                **args, credential_public_key=key["public_key"], credential_current_sign_count=key["counter"])
        except (WebAuthnException, ValueError, TypeError, KeyError, AttributeError) as exc:
            raise error from exc
        with db() as conn:
            updated = conn.execute("UPDATE passkeys SET counter=? WHERE credential=? AND counter=? AND handle=?",
                                   (result.new_sign_count, key["credential"], key["counter"], key["handle"]))
            if not updated.rowcount:
                raise error
        return session(request, key["child"], "kid", expected_handle=key["handle"])

    @app.post(MANAGE)
    def revoke(body: dict, request: Request):
        child = body.get("child")
        if not isinstance(child, str):
            raise HTTPException(422, "Enfant requis.")
        with db() as conn:
            if not any(k["id"]==child and k.get("owner")==request.state.username for k in read(conn)["K"]):
                raise HTTPException(403, "Profil inaccessible.")
            conn.execute("DELETE FROM passkeys WHERE child=?", (child,))
            conn.execute("DELETE FROM key_requests WHERE child=?", (child,))
            conn.execute("DELETE FROM sessions WHERE child=?", (child,))
        return {"ok": True}
