"""WebAuthn round trip with an ephemeral ES256 authenticator."""
import hashlib
import json
import os
os.environ["DATABASE_URL"] = ""  # Keep test accounts off the shared server.
import secrets
import tempfile
import unittest
from unittest.mock import patch

import cbor2
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.hashes import SHA256
from fastapi import FastAPI
from fastapi.testclient import TestClient
from webauthn.helpers import bytes_to_base64url as encode

from backend import classroom
import main

ORIGIN = "http://localhost:8000"
BASE = "/api/passkeys/"


class PasskeyTests(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(main, "DB_PATH", os.path.join(folder, "test.db")))
        self.enterContext(patch.dict(os.environ, WEBAUTHN_ORIGIN=ORIGIN, COOKIE_SECURE="false"))
        app = FastAPI()
        classroom.install(app, main.db)
        self.client = self.enterContext(TestClient(app, base_url=ORIGIN, headers={"origin": ORIGIN}))
        with main.db() as conn:
            conn.execute("INSERT INTO classroom VALUES(1,?)", (json.dumps({
                "K": [{"id":"1234","n":"Lina","h":[],"owner":"teacher"}], "L":[], "revision":1}),))
            conn.execute("INSERT INTO sessions VALUES('teacher',NULL,9999999999,'teacher','teacher')")
        self.secret = ec.generate_private_key(ec.SECP256R1())
        self.identifier = secrets.token_bytes(32)
        self.rp = hashlib.sha256(b"localhost").digest()

    def start(self, mode):
        response = self.client.post(BASE+mode+"/options")
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def payload(self, start, signup=False, verified=True, origin=ORIGIN):
        options = start["options"]
        client = json.dumps({"challenge":options["challenge"],"origin":origin,
                             "type":"webauthn.create" if signup else "webauthn.get"}).encode()
        response = {"clientDataJSON":encode(client)}
        if signup:
            self.handle = options["user"]["id"]
            point = self.secret.public_key().public_numbers()
            cose = cbor2.dumps({1:2,3:-7,-1:1,-2:point.x.to_bytes(32,"big"),-3:point.y.to_bytes(32,"big")})
            data = self.rp + bytes([69 if verified else 65]) + bytes(20) + b"\x00\x20" + self.identifier + cose
            response["attestationObject"] = encode(cbor2.dumps({"fmt":"none","attStmt":{},"authData":data}))
        else:
            data = self.rp + bytes([5 if verified else 1]) + (1).to_bytes(4,"big")
            signature = self.secret.sign(data + hashlib.sha256(client).digest(), ec.ECDSA(SHA256()))
            response.update(authenticatorData=encode(data),signature=encode(signature),userHandle=self.handle)
        return {"ticket":start["ticket"],"credential":{"type":"public-key","id":encode(self.identifier),
                "rawId":encode(self.identifier),"response":response,"clientExtensionResults":{}}}

    def enroll(self):
        self.client.post("/api/child/login", json={"id":"1234","n":"Lina"}).raise_for_status()
        start = self.start("register")
        self.assertEqual(start["options"]["authenticatorSelection"]["residentKey"], "required")
        response = self.client.post(BASE+"register/verify", json=self.payload(start, True))
        self.assertEqual(response.status_code,200,response.text)
        self.assertEqual(self.client.post(BASE+"register/options").status_code,409)
        self.client.post("/api/logout").raise_for_status()

    def test_local_entry(self):
        with TestClient(main.app, base_url="http://127.0.0.1:8000") as browser:
            page = browser.get("/")
            self.assertEqual(page.status_code, 200)
            self.assertEqual(str(page.url), ORIGIN + "/")
            self.assertEqual(len(page.history), 1)
            response = browser.post(ORIGIN + BASE + "login/options", headers={"origin": ORIGIN})
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json()["options"]["rpId"], "localhost")
            for headers in ({}, {"origin":"http://127.0.0.1:8000"}, {"origin":"https://example.org"}):
                self.assertEqual(browser.post(BASE + "login/options", headers=headers).status_code, 403)
            with patch.dict(os.environ, WEBAUTHN_ORIGIN="https://classe.example.org"):
                self.assertEqual(browser.get("/", follow_redirects=False).status_code, 200)

    def test_login_and_revoke(self):
        self.enroll()
        body = self.payload(self.start("login"))
        response = self.client.post(BASE+"login/verify",json=body)
        self.assertEqual(response.status_code,200,response.text)
        self.assertEqual(self.client.get("/api/class").json()["keys"],["1234"])
        self.assertEqual(self.client.post(BASE+"login/verify",json=body).status_code,400)
        self.assertEqual(self.client.post(BASE+"revoke",json={"child":"1234"}).status_code,403)
        with TestClient(self.client.app, base_url=ORIGIN) as teacher:
            teacher.cookies.set("nc","teacher")
            teacher.post(BASE+"revoke",json={"child":"1234"}).raise_for_status()
        self.assertEqual(self.client.get("/api/class").status_code,401)
        body=self.payload(self.start("login"))
        self.assertEqual(self.client.post(BASE+"login/verify",json=body).status_code,401)

    def test_verification_required(self):
        self.assertEqual(self.client.post(BASE+"register/options").status_code,401)
        self.assertEqual(self.client.post(BASE+"login/options",headers={"origin":"https://example.org"}).status_code,403)
        self.enroll()
        for changes in ({"origin":"https://example.org"},{"verified":False}):
            body = self.payload(self.start("login"), **changes)
            self.assertEqual(self.client.post(BASE+"login/verify",json=body).status_code,401)
        self.assertEqual(self.client.get("/api/class").status_code,401)
