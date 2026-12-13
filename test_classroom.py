import os
import tempfile
import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient
import main


class ClassroomTests(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(main, 'DB_PATH', os.path.join(folder, 'test.db')))
        self.enterContext(patch.dict(os.environ, ADULT_CODE='0932', COOKIE_SECURE='false'))
        main.init_db()
        from classroom import install
        from fastapi import FastAPI
        install(FastAPI(), main.db)
        self.admin = self.enterContext(TestClient(main.app,client=('admin-'+self._testMethodName,1234)))
        self.adult = self.enterContext(TestClient(main.app, client=(self._testMethodName, 1234)))
        self.kid = self.enterContext(TestClient(main.app))
        self.assertEqual(self.admin.post('/api/adult/login', json={'code':'0932'}).status_code, 200)
        teacher = dict(role='teacher', username='prof', password='test-only-123')
        self.assertEqual(self.admin.post('/api/accounts', json=teacher).status_code, 200)
        self.assertEqual(self.adult.post('/api/account/login', json=teacher).status_code, 200)
        lesson = dict(ti='Test', l='fr', m='fr', em='', r='Résumé', sl=[])
        self.data = dict(revision=0, K=[dict(n='Lina', id='1234', h=[]),dict(n='Ali', id='321', h=[])],
                         L=[dict(lesson,id=1,ok=True),dict(lesson,id=2,ok=False)])
        self.assertEqual(self.adult.put('/api/class',json=self.data).status_code,200)

    def login(self):
        self.assertEqual(self.kid.post('/api/child/login',json={'n':'Lina','id':'1234'}).status_code,200)

    def account(self, role, name, children=None):
        user = self.enterContext(TestClient(main.app,client=(name+self._testMethodName,1234)))
        credentials = dict(username=name,role=role,password="testing-account-123")
        self.admin.post("/api/accounts",json={**credentials,"children":children or []}).raise_for_status()
        user.post("/api/account/login",json=credentials).raise_for_status()
        return user

    def test_teacher_boundaries(self):
        other=self.account("teacher","another")
        self.assertEqual(other.get("/api/class").json()["K"],[])
        self.assertEqual(other.put("/api/class",json=self.data).status_code,409)
        self.assertEqual(other.post("/api/passkeys/revoke",json={"child":"1234"}).status_code,403)
        self.assertEqual(other.post("/api/generate",json={"id":1}).status_code,404)
        self.assertEqual(other.post("/api/advice",json={"child":"1234"}).status_code,403)
        with main.db() as conn:
            conn.execute("INSERT INTO documents VALUES('sample','prof')")
        self.assertEqual(other.get("/courses/sample").status_code,403)
        self.assertEqual(other.post("/chat",json=dict(question="test",mode="course",
            language="fr",course_id="sample")).status_code,403)
        self.assertEqual(other.delete("/courses/sample").status_code,403)

    def test_assignment_after_revocation(self):
        other=self.account("teacher","another")
        self.admin.delete("/api/accounts?username=prof").raise_for_status()
        self.assertEqual(self.adult.get("/api/class").status_code,401)
        directory=self.admin.get("/api/accounts").json()
        self.assertEqual(other.get("/api/class").json()["K"],[])
        self.admin.post("/api/assign-legacy",json={
            "teacher":"another","source":directory["archived"][0]}).raise_for_status()
        self.assertEqual(len(other.get("/api/class").json()["K"]),2)

    def test_legacy_import(self):
        import json
        with main.db() as conn:
            conn.execute("UPDATE classroom SET data=? WHERE id=1",(json.dumps(self.data),))
        self.assertTrue(self.admin.get("/api/accounts").json()["legacy"])
        self.assertEqual(self.adult.get("/api/class").json()["L"],[])
        self.admin.post("/api/assign-legacy",json={"teacher":"prof"}).raise_for_status()
        self.assertEqual(len(self.adult.get("/api/class").json()["L"]),2)
        self.login()
        self.assertEqual(len(self.kid.get("/api/class").json()["L"]),1)

    def test_planning_and_exercise(self):
        self.data.update(revision=1,groups=["A","B"])
        self.data["K"][0]["group"]="A"
        self.data["K"][1]["group"]="B"
        self.data["L"][0].update(groups=["B"])
        self.data["L"][1].update(ok=True,students=["1234"],day=2,question=dict(
            prompt="Deux et deux ?",choices=["4","6"],correct=0,explanation="2 + 2 = 4"))
        self.adult.put("/api/class",json=self.data).raise_for_status()
        self.login()
        lessons=self.kid.get("/api/class").json()["L"]
        self.assertEqual([l["id"] for l in lessons],[2])
        self.assertNotIn("correct",lessons[0]["question"])
        self.assertNotIn("students",lessons[0])
        self.assertEqual(self.kid.post("/api/activity",json={"lesson":1,"done":True}).status_code,403)
        self.kid.post("/api/activity",json={"lesson":2,"seconds":15,"done":True}).raise_for_status()
        answer=self.kid.post("/api/practice",json={"id":2,"exercise":True,"answer":"6"}).json()
        self.assertFalse(answer["correct"])
        self.assertEqual(answer["explanation"],"2 + 2 = 4")
        parent=self.account("parent","guardian",["1234"])
        data=parent.get("/api/class").json()["progress"]["child-0"]
        self.assertTrue(data["courses"][0]["done"])
        self.assertEqual(data["daily"][0]["seconds"],15)
        self.assertEqual(len(data["courses"]),1)

    def test_private_messages(self):
        family=self.account("parent","guardian",["1234"])
        other=self.account("parent","another",["321"])
        tid=family.get("/api/contacts").json()[0]["id"]
        payload=dict(thread=tid,kind="Bilan",text="Bonjour")
        self.adult.post("/api/messages",json=payload).raise_for_status()
        self.assertEqual(family.get("/api/contacts").json()[0]["unread"],1)
        for client in (other,self.kid,self.admin):
            self.assertIn(client.get("/api/messages",params={"thread":tid}).status_code,(401,403))
            self.assertIn(client.post("/api/messages",json=payload).status_code,(401,403))
        self.assertEqual(family.get("/api/messages",params={"thread":tid}).json()[0]["message"],"Bonjour")
        self.assertEqual(family.get("/api/contacts").json()[0]["unread"],0)
        self.admin.put("/api/accounts",json=dict(role="parent",username="guardian",children=["321"])).raise_for_status()
        self.assertEqual(self.adult.get("/api/messages",params={"thread":tid}).status_code,403)

    def test_operations(self):
        from pathlib import Path
        import operations
        root=Path(main.DB_PATH).parent
        (root/"storage").mkdir()
        self.assertEqual(self.adult.get("/api/operations").status_code,403)
        self.assertEqual(self.adult.put("/api/branding",json={"name":"x"}).status_code,403)
        self.admin.put("/api/branding",json={"name":"École test"}).raise_for_status()
        self.assertEqual(self.kid.get("/api/branding").json()["name"],"École test")
        original=root/"courses.db"
        with patch.object(main,"DB_PATH",str(original)):
            import shutil
            shutil.copy(root/"test.db",original)
            operations.daily(main.db,root)
            operations.daily(main.db,root)
            report=self.admin.get("/api/operations").json()
            self.assertEqual(report["backups"][0]["status"],"Terminée")
            self.assertTrue(report["errors"])
            self.assertEqual(len(list((root/"backups").iterdir())),1)

    def test_ai(self):
        with patch.dict(os.environ,USE_MOCK_LLM="false"),patch("school.generated") as generate:
            generate.return_value='{"prompt":"Q","choices":["A","B"],"correct":1,"explanation":"B"}'
            self.assertEqual(self.adult.post("/api/generate",json={"id":1}).json()["correct"],1)
            generate.return_value='{"text":"Exemple"}'
            self.assertEqual(self.adult.post("/api/advice",json={"child":"1234"}).json()["text"],"Exemple")
            self.assertNotIn("Lina",generate.call_args.args[1])
        with patch.dict(os.environ,USE_MOCK_LLM="true"):
            self.assertEqual(self.adult.post("/api/generate",json={"id":1}).status_code,503)

    def test_access(self):
        self.assertEqual(self.kid.get('/courses').status_code,401)
        self.login()
        self.assertEqual(self.kid.delete('/courses/123').status_code,403)
        self.assertEqual(self.kid.put('/api/class',json=self.data).status_code,403)
        data=self.kid.get('/api/class').json()
        self.assertEqual([k['n'] for k in data['K']],['Lina'])
        self.assertEqual([l['id'] for l in data['L']],[1])
        self.kid.post('/api/logout')
        self.assertEqual(self.kid.get('/api/class').status_code,401)

    def test_role_boundaries(self):
        self.assertEqual(self.admin.get('/api/class').status_code,403)
        self.assertEqual(self.admin.get('/courses').status_code,403)
        self.assertEqual(self.adult.get('/api/accounts').status_code,403)
        self.assertEqual(self.adult.post('/api/adult/change-code',json={}).status_code,403)
        self.assertEqual(self.adult.get('/courses').status_code,200)
        self.assertEqual(self.kid.post('/api/account/login',json=dict(
            username='prof',role='parent',password='test-only-123')).status_code,401)
        directory=self.admin.get('/api/accounts').json()
        self.assertEqual(directory['accounts'],[dict(username='prof',role='teacher',children=[])])
        self.assertNotIn('h', directory['children'][0])

    def test_family(self):
        parent=self.enterContext(TestClient(main.app))
        login=dict(role='parent',username='family',password='test-only-456')
        self.assertEqual(self.admin.post('/api/accounts',json={**login,'children':['999']}).status_code,422)
        self.assertEqual(self.admin.post('/api/accounts',json={**login,'children':['1234']}).status_code,200)
        self.assertEqual(parent.post('/api/account/login',json=login).status_code,200)
        with main.db() as conn:
            conn.executemany("INSERT INTO results VALUES(?,1,1,1)", [('1234',),('321',)])
        data=parent.get('/api/class').json()
        self.assertEqual(data['K'],[dict(n='Lina',id='child-0')])
        self.assertEqual(data['L'],[dict(ti='Test',id=1)])
        self.assertEqual([s['child'] for s in data['stats']],['child-0'])
        self.assertEqual(parent.put('/api/class',json=self.data).status_code,403)
        self.assertEqual(parent.get('/api/accounts').status_code,403)
        self.assertEqual(parent.post('/api/practice',json={}).status_code,403)
        self.assertEqual(self.admin.put('/api/accounts',json={**login,'password':'','children':['321']}).status_code,200)
        self.assertEqual(parent.get('/api/class').status_code,401)
        self.assertEqual(parent.post('/api/account/login',json=login).status_code,200)
        self.assertEqual(parent.get('/api/class').json()['K'][0]['n'],'Ali')
        self.assertEqual(self.admin.delete('/api/accounts?username=family').status_code,200)
        self.assertEqual(parent.get('/api/class').status_code,401)

    def test_legacy_sessions(self):
        from classroom import install
        from fastapi import FastAPI
        with main.db() as conn:
            conn.executescript("""
                DROP TABLE sessions;
                CREATE TABLE sessions(token TEXT PRIMARY KEY, child TEXT, expires REAL);
                INSERT INTO sessions VALUES ('old',NULL,9999999999);
            """)
        install(FastAPI(), main.db)
        self.admin.cookies.clear()
        self.admin.cookies.set('nc','old')
        self.assertEqual(self.admin.get('/api/accounts').status_code,401)
        with main.db() as conn:
            self.assertEqual(conn.execute("SELECT count(*) FROM classroom").fetchone()[0],1)
            self.assertEqual(conn.execute("SELECT count(*) FROM sessions").fetchone()[0],0)

    def test_results(self):
        self.login()
        for answer in ('Test','Autre'):
            self.assertEqual(self.kid.post('/api/practice',json=dict(id=1,answer=answer)).status_code,200)
        self.assertEqual(self.kid.post('/api/practice',json=dict(id=2,answer='Test')).status_code,403)
        stats=self.adult.get('/api/class').json()['stats'][0]
        self.assertEqual((stats['wins'],stats['total']),(1,2))

    def test_revision(self):
        self.assertEqual(self.adult.put('/api/class',json=self.data).status_code,409)
        self.login()
        self.data.update(revision=1,K=[])
        self.assertEqual(self.adult.put('/api/class',json=self.data).status_code,200)
        self.assertEqual(self.kid.get('/api/class').status_code,401)
