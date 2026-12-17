import os
os.environ["DATABASE_URL"] = ""  # Keep test accounts off the shared server.
import tempfile
import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient
import main


class MobileTests(unittest.TestCase):
    def test_public_install_files(self):
        from io import BytesIO
        from PIL import Image
        client = TestClient(main.app)
        manifest = client.get('/manifest.webmanifest').json()
        self.assertEqual(manifest['display'], 'standalone')
        self.assertIn('/manifest.webmanifest', client.get(manifest['start_url']).text)
        for icon in manifest['icons']:
            with Image.open(BytesIO(client.get(icon['src']).content)) as image:
                self.assertEqual(icon['sizes'], '%dx%d' % image.size)
        for path in ['/sw.js', '/mobile.js']:
            self.assertIn('javascript', client.get(path).headers['content-type'])
        self.assertIn(client.get('/api/class').status_code, (401, 403))


class ClassroomTests(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(main, 'DB_PATH', os.path.join(folder, 'test.db')))
        self.enterContext(patch.dict(os.environ, ADULT_CODE='0932', COOKIE_SECURE='false'))
        main.init_db()
        from backend.classroom import install
        from fastapi import FastAPI
        install(FastAPI(), main.db)
        self.admin = self.enterContext(TestClient(main.app,client=('admin-'+self._testMethodName,1234)))
        self.adult = self.enterContext(TestClient(main.app, client=(self._testMethodName, 1234)))
        self.kid = self.enterContext(TestClient(main.app, client=('kid-'+self._testMethodName, 1234)))
        self.assertEqual(self.admin.post('/api/adult/login', json={'code':'0932'}).status_code, 200)
        teacher = dict(role='teacher', username='prof', password='0163')
        self.assertEqual(self.admin.post('/api/accounts', json={**teacher,'recovery_email':'prof.test@gmail.com'}).status_code, 200)
        self.assertEqual(self.adult.post('/api/account/login', json=teacher).status_code, 200)
        lesson = dict(ti='Test', l='fr', m='fr', em='', r='Résumé', sl=[])
        self.data = dict(revision=0, K=[dict(n='Lina', id='1234', h=[]),dict(n='Ali', id='321', h=[])],
                         L=[dict(lesson,id=1,ok=True),dict(lesson,id=2,ok=False)])
        self.assertEqual(self.adult.put('/api/class',json=self.data).status_code,200)

    def login(self):
        self.assertEqual(self.kid.post('/api/child/login',json={'n':'Lina','id':'1234'}).status_code,200)

    def test_illustration(self):
        import httpx
        from backend import illustrations
        path = '/api/illustration'
        body = {'topic': 'bee'}
        self.assertEqual(self.kid.post(path, json=body).status_code, 401)
        self.login()
        with patch.dict(os.environ, CLOUDFLARE_API_TOKEN=''):
            self.assertEqual(self.kid.post(path, json=body).status_code, 503)
        with patch.dict(os.environ, CLOUDFLARE_API_TOKEN='test', CLOUDFLARE_ACCOUNT_ID='a'*32), \
                patch.object(illustrations, '_cache', {}), patch('httpx.AsyncClient.post') as post:
            post.return_value = httpx.Response(200, request=httpx.Request('POST','https://example.org'),
                                               json={'result': {'image': '/9j/'}})
            self.assertEqual(self.kid.post(path, json={'topic':'unknown'}).status_code, 422)
            for _ in range(2):
                self.assertEqual(self.kid.post(path, json=body).json(), {'image':'/9j/'})
            post.assert_awaited_once()
        self.assertEqual(self.kid.get('/api/operations').status_code, 403)
        usage = self.admin.get('/api/operations').json()['consumption']
        for period in ('today', 'cumulative'):
            self.assertEqual(usage[period]['images'], 1)
            self.assertEqual(usage[period]['neurons'], 57.6)

    def test_minou_rejects_unapproved_scene_before_generation(self):
        self.login()
        with patch("backend.illustrations.credentials",return_value=("url","token")), \
             patch("backend.config.Settings.use_mocks",False), \
             patch("backend.school.generated",return_value='{"allowed":false}'), \
             patch("backend.illustrations.generate") as generate:
            response = self.kid.post('/api/illustration',json={"question":"Une photo"})
            self.assertIn("autre sujet", response.json()["answer"])
            generate.assert_not_awaited()

    def test_all_sections_illustrated(self):
        sections = [dict(image_query=str(i), image_alt=str(i)) for i in range(10)]
        with patch('backend.illustrations.credentials', return_value=('url', 'token')), \
                patch('backend.illustrations.generate', return_value='encoded') as generate, \
                patch('backend.illustrations.slide_picture', return_value='photo'):
            main.illustrate_sections(sections)
            main.illustrate_sections(sections)
        self.assertEqual(generate.await_count, 10)
        self.assertTrue(all(s.get('picture') == 'photo' for s in sections))

    def test_estimated_quota(self):
        import time
        model = "openai/gpt-oss-20b"
        with main.db() as conn:
            now = time.time()
            conn.execute("INSERT INTO events VALUES(?,?,?,?,?,?,?)",
                         (now, "kid", "POST /chat", 200, 2, 1200, 300))
            conn.execute("INSERT INTO voice_usage VALUES(?,60)", (now,))
            conn.execute("INSERT INTO image_usage VALUES(?,1,57.6)", (now,))
            conn.execute("INSERT INTO groq_limits VALUES(?,?,100,90)", (model, now))
        with patch.dict(os.environ, LLM_MODEL=model, LLM_BASE_URL="https://api.groq.com/openai/v1"):
            quotas = self.admin.get('/api/operations').json()['consumption']['quotas']
        self.assertEqual(quotas['groq'], dict(tokens=198500, calls=98))
        self.assertEqual(quotas['snapshot']['remaining'], 90)
        self.assertEqual(quotas['neurons'], 9895.8)
        self.assertEqual(quotas['images'], 171)

    def test_course_photos_survive_publication_and_partial_failure(self):
        import base64
        import io
        from PIL import Image
        from fastapi import HTTPException
        buf = io.BytesIO()
        Image.new("RGB", (32, 32)).save(buf, "PNG")
        sections = [dict(image_query=subject, image_alt=subject, explanation=subject)
                    for subject in ("bee", "flower")]
        with patch.dict(os.environ, CLOUDFLARE_ACCOUNT_ID='a'*32, CLOUDFLARE_API_TOKEN='test'), \
                patch('backend.illustrations.generate', side_effect=[
                    base64.b64encode(buf.getvalue()).decode(), HTTPException(429)]):
            main.illustrate_sections(sections)
        self.assertTrue(sections[0]["picture"].startswith("data:image/jpeg;base64,"))
        self.assertNotIn("picture", sections[1])
        data = self.adult.get("/api/class").json()
        data["L"][0]["sl"] = [dict(e="", t=s["explanation"], d=s["image_alt"],
                                   picture=s.get("picture", "")) for s in sections]
        self.adult.put("/api/class", json=data).raise_for_status()
        self.login()
        slides = self.kid.get("/api/class").json()["L"][0]["sl"]
        self.assertEqual(slides[0]["picture"], sections[0]["picture"])
        self.assertEqual(slides[1]["t"], "flower")

    def test_chat_after_teacher_login_in_another_tab(self):
        from backend.services import MockLLM
        browser = self.kid
        child = {"X-Eduvia-Tab": "1"*32}
        teacher = {"X-Eduvia-Tab": "2"*32}
        browser.post("/api/child/login", headers=child, json={"id":"1234","n":"Lina"}).raise_for_status()
        browser.post("/api/account/login", headers=teacher,
                     json=dict(username="prof",password="0163",role="teacher")).raise_for_status()
        question = "Explique-moi comment une graine devient une plante."
        with patch.object(main,"get_llm",return_value=MockLLM()):
            for body in [dict(mode="general"),dict(mode="course",lesson_id=1)]:
                result=browser.post("/chat",headers=child,json=dict(body,question=question))
                self.assertEqual(result.status_code,200,result.text)
            body=dict(mode="course",lesson_id=2,question=question)
            self.assertEqual(browser.post("/chat",headers=child,json=body).status_code,403)
        browser.post("/api/logout",headers=teacher).raise_for_status()
        self.assertEqual(browser.get("/api/class",headers=teacher).status_code,401)
        self.assertEqual(browser.get("/api/class",headers=child).status_code,200)

    def test_profile_chat_format(self):
        import json
        from backend.school import chat_style, present_answer
        from backend.llm_service import answer_auto
        same = "La graine gonfle. La racine sort."
        self.assertEqual(present_answer(same, []), same)
        self.assertEqual(present_answer(same, ['dys']), "La graine gonfle.\nLa racine sort.")
        self.assertEqual(present_answer(same, ['deaf']), "◆ La graine gonfle.\n◆ La racine sort.")
        numbered = "1. La graine gonfle.\n2. La racine sort."
        self.assertEqual(present_answer(same, ['calm']), numbered)
        self.assertEqual(present_answer(numbered, ['dys','calm']), numbered)
        styles = {chat_style([h]) for h in ['dys','deaf','calm','blind','audioOnly']}
        self.assertEqual(len(styles),5)
        self.assertNotIn("écoute seule",chat_style(['blind','deaf']))
        with patch.dict(os.environ, USE_MOCK_LLM="false"), patch("backend.llm_service._chat") as model:
            model.side_effect=['{"language":"ary","answer":[{}]}',
                               '{"language":"ary","answer":["كتشرب الما.","كتكبر."]}']
            result=answer_auto("كيفاش كتكبر؟",None,[],chat_style(['dys']))
            self.assertEqual(result['answer'],"كتشرب الما.\nكتكبر.")
            prompt=json.loads(model.call_args.args[0][-1]['content'])
            self.assertEqual(prompt['presentation'],chat_style(['dys']))
            self.assertEqual(model.call_count,2)

    def test_profile_in_catalog_chat(self):
        from backend.school import chat_style, reading_batches
        self.login()
        current = self.adult.get('/api/class').json()
        current['K'][0]['h'] = ['blind', 'dys']
        self.adult.put('/api/class', json=current).raise_for_status()
        body = dict(mode="course", lesson_id=1, question="Explique le cours.")
        with patch.object(main, "get_llm") as llm:
            reply = llm.return_value.answer_auto
            reply.return_value = {"language":"fr","answer":"Une phrase."}
            self.kid.post("/chat", json=body).raise_for_status()
            self.assertIn("Résumé", reply.call_args.args[1])
            self.assertEqual(reply.call_args.args[-1], chat_style(['blind','dys']))
            self.assertEqual(self.kid.post("/chat", json=dict(body,lesson_id=2)).status_code,403)
            self.assertEqual(reply.call_count,1)
        groups = reading_batches({"slides":[{"text":"a"*4500},{"text":"b"*4500}]})
        self.assertEqual([g["slides"][0]["id"] for g in groups],[0,0])

    def test_open_lesson_question_and_general_routing(self):
        from backend.services import RealLLM
        self.login()
        current = self.adult.get('/api/class').json()
        current['L'][0].update(ti="Photosynthèse", sl=[
            dict(e="", heading="La lumière", t="La feuille capte la lumière.", d=""),
            dict(e="", heading="La respiration", t="La plante respire.", d="")])
        self.adult.put('/api/class', json=current).raise_for_status()
        body = dict(mode="course", lesson_id=1, question="Est-ce que tu peux m'expliquer la première partie du cours de photosynthèse en arabe ?")
        with patch.dict(os.environ, USE_MOCK_LLM="false"), patch.object(main, "get_llm", return_value=RealLLM()), patch("backend.llm_service._chat") as model:
            model.side_effect = ['{"language":"ar","answer":["تلتقط الورقة الضوء."]}',
                                 '{"language":"fr","off_topic":true,"answer":[]}',
                                 'Paris.', '{"language":"fr","uncertain":true,"answer":["Le cours ne le précise pas."]}']
            reply = self.kid.post('/chat', json=body).json()
            self.assertEqual((reply['mode'], reply['language']), ('course', 'ar'))
            prompt = str(model.call_args.args[0])
            self.assertIn("Partie 1 — La lumière", prompt)
            self.assertNotIn("La plante respire", prompt)
            self.assertIn("language=ar", prompt)
            general = dict(body, question="Quelle est la capitale de la France ?", history=[dict(role="user",text="Bonjour")])
            reply = self.kid.post('/chat', json=general).json()
            self.assertEqual((reply['mode'],reply['answer']), ('general','Paris.'))
            self.assertNotIn('La feuille capte', str(model.call_args.args[0]))
            reply = self.kid.post('/chat', json=dict(body,question="Combien de lumière ?")).json()
            self.assertTrue(reply['uncertain'])
            self.assertEqual(reply['mode'], 'course')
            self.assertEqual(model.call_count, 4)

    def test_chat_groq_limit(self):
        import httpx
        from backend.llm_service import answer_auto, LLMError
        models = []
        def respond(url, **options):
            models.append(options["json"]["model"])
            if len(models) == 2:
                return httpx.Response(200, json={"choices":[{"message":{"content":'{"language":"fr","answer":["4"]}'}}]})
            return httpx.Response(429, headers={"retry-after":"60"})
        with patch.dict(os.environ, USE_MOCK_LLM="false", LLM_MODEL="openai/gpt-oss-20b",
                        LLM_BASE_URL="https://api.groq.com/openai/v1"), patch("backend.llm_service.httpx.post",side_effect=respond), patch("backend.llm_service.time.sleep") as delay:
            self.assertEqual(answer_auto("2+2",None,[])["answer"],"4")
            self.assertEqual(models, ["openai/gpt-oss-20b","openai/gpt-oss-120b"])
            with self.assertRaises(LLMError) as error:
                answer_auto("2+2",None,[])
            self.assertEqual(error.exception.status,429)
            self.assertEqual(len(models),4)
            delay.assert_not_called()

    def test_missing_title_icon(self):
        from backend.services import RealLLM
        lesson = {"title":"La photosynthèse","title_svg":[]}
        with patch.object(main, "get_llm", return_value=RealLLM()), patch("backend.llm_service._chat") as model:
            model.side_effect = ['{"title_svg":[{"fill":"red","d":"<script>"}]}',
                                 '{"title_svg":[{"fill":"#008855","d":"M5 5 L40 20 L20 45 Z"}]}']
            self.assertFalse(main.complete_title_icon(lesson))
            self.assertTrue(main.complete_title_icon(lesson))
            self.assertEqual(lesson["title_svg"][0]["fill"], "#008855")
            self.assertFalse(main.complete_title_icon(lesson))
            self.assertEqual(model.call_count, 2)

    def test_personal_reading(self):
        import json
        from backend.school import teaching_style
        self.login()
        current = self.adult.get('/api/class').json()
        current['K'][0]['h'] = ['dys']
        current['L'][0]['sl'] = [dict(e='🍌', t='Une banane.', d='Un fruit jaune.')]
        self.adult.put('/api/class', json=current).raise_for_status()
        output = dict(summary='Le fruit',slides=[dict(id=0,text='La banane.')])
        def read(lesson=1):
            return self.kid.post('/api/reading',json={'id':lesson,'h':['audioOnly']})
        with patch.dict(os.environ, USE_MOCK_LLM='false'), patch('backend.school.generated',return_value=json.dumps(output)) as generate:
            self.assertEqual(read(2).status_code,404)
            self.assertEqual(self.adult.post('/api/reading',json={'id':1}).status_code,403)
            self.assertEqual(read().json()['slides'],output['slides'])
            self.assertTrue(read().json()['adapted'])
            self.assertEqual(generate.call_count,1)
            self.assertIn(teaching_style(['dys']),generate.call_args.args[0])
            self.assertNotIn('Lina',generate.call_args.args[1])
            current = self.adult.get('/api/class').json()
            self.assertEqual(current['L'][0]['sl'][0]['t'],'Une banane.')
            current['K'][0]['h']=['calm','deaf']
            self.adult.put('/api/class',json=current).raise_for_status()
            self.assertTrue(read().json()['adapted'])
            self.assertEqual(generate.call_count,2)
            self.assertIn(teaching_style(['calm','deaf']),generate.call_args.args[0])
            current=self.adult.get('/api/class').json()
            current['L'][0]['l']='ar'
            self.adult.put('/api/class',json=current).raise_for_status()
            generate.return_value='{"summary":"test","slides":[]}'
            self.assertEqual(read().status_code,502)
            self.assertIn('arabe standard',generate.call_args.args[0])
            self.assertNotIn("écoute seule",teaching_style(['audioOnly','deaf']))

    def account(self, role, name, children=None):
        user = self.enterContext(TestClient(main.app,client=(name+self._testMethodName,1234)))
        credentials = dict(username=name,role=role,password="0746")
        self.admin.post("/api/accounts",json={**credentials,"children":children or [],"recovery_email":name+"@gmail.com"}).raise_for_status()
        user.post("/api/account/login",json=credentials).raise_for_status()
        return user

    def test_chat_language_changes_with_each_question(self):
        from backend.services import MockLLM
        self.login()
        history = []
        with patch.object(main, 'get_llm', return_value=MockLLM()):
            for question, expected in [('Pourquoi la pluie ?', 'fr'), ('ما لون التفاحة؟', 'ar'),
                                       ('علاش التفاحة حمرا؟', 'ary'), ('chno hiya toufaha ?', 'ary'),
                                       ('2 + 2 ?', 'ary'), ('What is an apple?', 'fr'), ('¿Qué es esto?', 'fr'), ('Comment ça marche ?', 'fr')]:
                response = self.kid.post('/chat', json=dict(question=question, mode='general',
                                                            language='fr', history=history))
                self.assertEqual(response.status_code, 200, response.text)
                result = response.json()
                self.assertEqual(result['language'], expected)
                history.extend([dict(role='user', text=question), dict(role='assistant', text=result['answer'])])

    def test_retired_profiles(self):
        import json
        from backend.classroom import install, read
        from fastapi import FastAPI
        with main.db() as conn:
            data = read(conn)
            data["K"][0]["h"] = ["focus", "dys", "motor"]
            conn.execute("UPDATE classroom SET data=? WHERE id=1", (json.dumps(data),))
        install(FastAPI(), main.db)
        current = self.adult.get("/api/class").json()
        self.assertEqual(current["K"][0]["h"], ["dys"])
        current["K"][0]["h"].extend(["focus", "motor"])
        self.adult.put("/api/class", json=current).raise_for_status()
        self.assertEqual(self.adult.get("/api/class").json()["K"][0]["h"], ["dys"])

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

    def test_resume_long_import(self):
        from io import BytesIO
        from pathlib import Path
        from docx import Document
        from backend.errors import AIUnavailableError
        main.init_adaptations_table()
        file=BytesIO()
        document=Document()
        document.add_paragraph("Un exercice. "*1300+"Dernière partie.")
        document.save(file)
        with patch.object(main,"STORAGE",Path(main.DB_PATH).parent):
            upload=self.adult.post("/courses",files={"file":("long.docx",file.getvalue())})
            upload.raise_for_status()
            path="/courses/"+upload.json()["course_id"]+"/adapt"
            part={"title":"Cours","sections":[{"explanation":"Début"}]}
            end={"title":"Cours","sections":[{"explanation":"Fin"}]}
            with patch.object(main,"get_llm") as llm:
                adapt=llm.return_value.adapt_course
                adapt.side_effect=[part,AIUnavailableError("Impossible de joindre le service IA."),end]
                failed=self.adult.post(path,json={"language":"fr"})
                self.assertEqual(failed.status_code,503)
                self.assertIn("Impossible de joindre",failed.json()["error"]["message"])
                self.assertTrue(adapt.call_args.args[0].endswith("Dernière partie."))
                retry=self.adult.post(path,json={"language":"fr"})
                self.assertEqual([s["explanation"] for s in retry.json()["sections"]],["Début","Fin"])
                self.assertEqual(self.adult.post(path,json={"language":"fr"}).json(),retry.json())
                duplicate=self.adult.post("/courses",files={"file":("long.docx",file.getvalue())})
                duplicate.raise_for_status()
                new_id=duplicate.json()["course_id"]
                recovered=self.adult.post("/courses/"+new_id+"/adapt",json={"language":"fr"})
                self.assertEqual(recovered.json(),dict(retry.json(),course_id=new_id))
                self.assertEqual(adapt.call_count,3)

    def test_recover_accounts(self):
        parent=self.account("parent","family",["1234"])
        client=self.enterContext(TestClient(main.app,client=("recover",1234)))
        self.enterContext(patch.dict(os.environ,SMTP_HOST="smtp.gmail.com",SMTP_USERNAME="sender@gmail.com",
                                     SMTP_PASSWORD="x"*16,SMTP_SSL="false",SMTP_PORT="587",SMTP_FROM=""))
        smtp=self.enterContext(patch("backend.recovery.smtplib.SMTP")).return_value.__enter__.return_value
        self.enterContext(patch("backend.recovery.secrets.randbelow",side_effect=[111111,222222]))
        for role,name,email,code,session in [
                ("teacher","prof","prof.test@gmail.com","111111",self.adult),
                ("parent","family","family@gmail.com","222222",parent)]:
            identity=dict(role=role,username=name)
            reply=client.post("/api/account/recover",json={**identity,"email":"ignored@gmail.com"})
            self.assertEqual(reply.json(),{"ok":True})
            mail=smtp.send_message.call_args.args[0]
            self.assertEqual(mail["To"],email)
            self.assertIn(code,mail.get_content())
            body=dict(**identity,code=code,new_password="0123")
            client.post("/api/account/recover/verify",json=body).raise_for_status()
            self.assertEqual(session.get("/api/class").status_code,401)
            self.assertEqual(client.post("/api/account/recover/verify",json=body).status_code,401)
            client.post("/api/account/login",json=dict(**identity,password=body["new_password"])).raise_for_status()
            self.assertEqual(client.get("/api/accounts").status_code,403)

    def test_four_digit_codes(self):
        client=self.enterContext(TestClient(main.app,client=("codes",1234)))
        identity=dict(username="prof",role="teacher")
        for invalid in ("123", "12345", "ab12", " 123", "old-password"):
            body=dict(**identity,password=invalid)
            self.assertEqual(self.admin.put("/api/accounts",json=body).status_code,422)
            self.assertEqual(client.post("/api/account/login",json=body).status_code,422)
            reset=dict(**identity,code="123456",new_password=invalid)
            self.assertEqual(client.post("/api/account/recover/verify",json=reset).status_code,422)
        client.post("/api/account/login",json=dict(**identity,password="0163")).raise_for_status()
        with main.db() as conn:
            conn.execute("UPDATE accounts SET pin_ready=0 WHERE username='prof'")
        self.assertEqual(client.post("/api/account/login",json=dict(**identity,password="0163")).status_code,401)
        self.admin.put("/api/accounts",json=dict(**identity,password="0007")).raise_for_status()
        client.post("/api/account/login",json=dict(**identity,password="0007")).raise_for_status()

    def test_pin_limit(self):
        client=self.enterContext(TestClient(main.app,client=("rate",1234)))
        identity=dict(username="prof",role="teacher")
        for _ in range(5):
            self.assertEqual(client.post("/api/account/login",json=dict(**identity,password="9999")).status_code,401)
        self.assertEqual(client.post("/api/account/login",json=dict(**identity,password="0163")).status_code,429)
        self.admin.put("/api/accounts",json=dict(**identity,password="0125")).raise_for_status()
        client.post("/api/account/login",json=dict(**identity,password="0125")).raise_for_status()

    def test_gmail_changes(self):
        identity=dict(username="prof",role="teacher")
        client=self.enterContext(TestClient(main.app,client=("changes",1234)))
        self.enterContext(patch("backend.recovery.smtp_config"))
        send=self.enterContext(patch("backend.recovery.send_code"))
        request="/api/account/recover"
        for name,role in [("missing","teacher"),("prof","parent")]:
            self.assertEqual(client.post(request,json=dict(username=name,role=role)).json(),{"ok":True})
        send.assert_not_called()
        client.post(request,json=identity).raise_for_status()
        code=send.call_args.args[1]
        client.post(request,json=identity).raise_for_status()
        send.assert_called_once()
        for address in ("", "test", "test@gmail.com.example.org"):
            self.assertEqual(self.admin.put("/api/accounts",json=dict(**identity,recovery_email=address)).status_code,422)
        self.admin.put("/api/accounts",json=dict(**identity,recovery_email="New.Mail@gmail.com")).raise_for_status()
        body=dict(**identity,code=code,new_password="0123")
        self.assertEqual(client.post(request+"/verify",json=body).status_code,401)
        client.post(request,json=identity).raise_for_status()
        self.assertEqual(send.call_args.args[0],"new.mail@gmail.com")
        actual=send.call_args.args[1]
        body["code"]="000001" if actual=="000000" else "000000"
        for _ in range(5):
            self.assertEqual(client.post(request+"/verify",json=body).status_code,401)
        body["code"]=actual
        self.assertEqual(client.post(request+"/verify",json=body).status_code,401)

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
        from backend import operations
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
        with patch.dict(os.environ,USE_MOCK_LLM="false"),patch("backend.school.generated") as generate:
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
            username='prof',role='parent',password='0163')).status_code,401)
        directory=self.admin.get('/api/accounts').json()
        self.assertEqual(directory['accounts'],[dict(username='prof',role='teacher',children=[],recovery_email='prof.test@gmail.com',pin_ready=1)])
        self.assertNotIn('h', directory['children'][0])

    def test_family(self):
        parent=self.enterContext(TestClient(main.app))
        login=dict(role='parent',username='family',password='5813')
        self.assertEqual(self.admin.post('/api/accounts',json={**login,'recovery_email':'family@gmail.com','children':['999']}).status_code,422)
        self.assertEqual(self.admin.post('/api/accounts',json={**login,'recovery_email':'family@gmail.com','children':['1234']}).status_code,200)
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
        from backend.classroom import install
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
