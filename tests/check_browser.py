"""Optional browser integration check. Run directly with Playwright and Chrome installed."""
import os
os.environ["DATABASE_URL"] = ""  # Keep test accounts off the shared server.
import tempfile
from pathlib import Path


def check(root):
    os.environ.update(NOUR_DATA_DIR=root, COOKIE_SECURE="false", ADULT_CODE="0932",
                      USE_MOCK_LLM="true", USE_MOCK_AUDIO="true", PORT="8000")
    from playwright.sync_api import sync_playwright
    from fastapi.testclient import TestClient
    import main
    assert Path(main.DB_PATH).parent == Path(root)
    origin="http://localhost:8000"
    with sync_playwright() as runner, TestClient(main.app,base_url=origin) as admin:
        browser=runner.chromium.launch(channel="chrome",headless=True)
        errors=[]
        # The same cookie jar serves all tabs, including adult and child logins.
        client=TestClient(main.app,base_url=origin)
        def page_for():
            page=browser.new_page(viewport={"width":1280,"height":850})
            def route(r):
                req=r.request
                if not req.url.startswith(origin+"/"):
                    r.abort()
                    return
                response=client.request(req.method,req.url,content=req.post_data_buffer,
                                        headers={"content-type":req.headers.get("content-type",""),
                                                 "X-Eduvia-Tab":req.headers.get("x-eduvia-tab","")})
                r.fulfill(status=response.status_code,body=response.content,content_type=response.headers.get("content-type",""))
            page.route("**/*",route)
            page.on("pageerror",lambda error: errors.append(str(error)))
            page.set_default_timeout(4000)
            page.on("dialog",lambda dialog:dialog.accept())
            page.goto(origin)
            assert page.title()=="Eduvia"
            page.wait_for_function("""()=>document.querySelector('.wrap img[src="/eduvia.png"]')?.naturalWidth > 0""")
            return page

        admin.post("/api/adult/login",json={"code":"0932"}).raise_for_status()
        password="0571"
        admin.post("/api/accounts",json=dict(username="teacher1",role="teacher",password=password,recovery_email="teacher1@gmail.com")).raise_for_status()
        def login(role,user):
            p=page_for()
            p.get_by_text("Espace adulte",exact=False).first.click()
            p.get_by_text(role,exact=True).click()
            p.locator('[name=username]').fill(user)
            p.locator('[name=password]').fill(password)
            p.get_by_role("button",name="Entrer",exact=True).click()
            p.get_by_text("Messagerie",exact=False).first.wait_for()
            return p
        teacher=login("Professeur","teacher1")
        teacher.get_by_text("Classes et planning").click()
        teacher.locator("#new-group").fill("Classe A")
        teacher.get_by_text("Créer",exact=True).click()
        teacher.get_by_text("Classe A",exact=True).first.wait_for()
        teacher.get_by_text("Affecter les élèves").click()
        teacher.locator("#an").fill("Lina")
        teacher.locator("#ai").fill("123456")
        with teacher.expect_response(lambda r:r.url.endswith('/api/class') and r.request.method=="PUT"):
            teacher.get_by_role("button",name="Ajouter",exact=True).click()
        with teacher.expect_response(lambda r:r.url.endswith('/api/class') and r.request.method=="PUT"):
            teacher.locator('select').first.select_option("Classe A")
        teacher.get_by_text("Classes et planning").click()
        teacher.locator("details summary").first.click()
        form=teacher.locator("details form").first
        form.locator('[name=group]').check()
        form.locator('[name=prompt]').fill("Quel animal dit meuh ?")
        form.locator('[name=choice]').nth(0).fill("La vache")
        form.locator('[name=choice]').nth(1).fill("Le chat")
        form.locator('[name=explanation]').fill("La vache meugle.")
        form.get_by_text("Enregistrer le planning",exact=False).click()
        teacher.get_by_text("Planning enregistré.").wait_for()
        teacher.locator("nav").get_by_text("Cours").first.click()
        teacher.evaluate("""()=>{
          L.find(l=>l.ti==='Les animaux de la ferme').title_svg=[
            {fill:'#00BFFF',d:'M32 4 Q4 32 32 60 Q60 32 32 4 Z'}
          ];
        }""")
        teacher.get_by_text("Les animaux de la ferme",exact=True).first.click()
        teacher.wait_for_function("document.querySelector('#course-dialog-title .course-icon')?.naturalWidth>0")
        from base64 import b64decode
        fixture=b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=")
        teacher.locator("#course-edit input[type=file]").first.set_input_files(
            {"name":"test.png","mimeType":"image/png","buffer":fixture})
        teacher.locator("#scene-0 img").wait_for()
        assert not teacher.locator("#describe-0").count()
        teacher.locator('[name="description-0"]').fill("Un petit point noir.")
        teacher.get_by_text("Valider ce cours",exact=False).click()
        teacher.get_by_text("Cours enregistré et validé.",exact=True).wait_for()
        teacher.keyboard.press("Escape")
        teacher.locator("nav").get_by_text("Tableau").first.click()
        admin.post("/api/accounts",json=dict(username="parent1",role="parent",password=password,children=["123456"],recovery_email="parent1@gmail.com")).raise_for_status()
        child=page_for()
        child.set_viewport_size({"width":390,"height":844})
        child.get_by_text("Prénom et identifiant",exact=False).first.click()
        child.locator("#kn").fill("Lina")
        child.locator("#ki").fill("123456")
        child.locator("#ki").press("Enter")
        child.get_by_text("Ma semaine").click()
        assert child.evaluate("document.documentElement.scrollWidth<=innerWidth")
        child.get_by_text("Les animaux de la ferme",exact=True).click()
        # Synthetic audio only. Avoid the physical microphone and external transcription.
        child.evaluate("""() => {
          window.sourceContext=new AudioContext();
          const oscillator=sourceContext.createOscillator();
          window.volumeNode=sourceContext.createGain();
          volumeNode.gain.value=0;
          oscillator.connect(volumeNode);oscillator.start();
          navigator.mediaDevices.getUserMedia=async()=>{
            const output=sourceContext.createMediaStreamDestination();
            volumeNode.connect(output);return output.stream;
          };
          window.originalTranscribe=transcribeAudio;
          window.transcriptions=[];
          transcribeAudio=async(blob,capture)=>{
            if(capture.submit&&blob.size)transcriptions.push(performance.now());
          };
        }""")
        child.locator(".sl").first.wait_for()
        child.wait_for_function("document.querySelector('h1 .course-icon')?.naturalWidth>0")
        child.evaluate("go('chat')")
        from unittest.mock import patch
        from base64 import b64encode
        from backend.illustrations import Scene
        scene=Scene(allowed=True, scene="A dolphin", caption="Un dauphin dans la mer.")
        with patch("backend.illustrations.prepare_scene",return_value=scene), \
             patch("backend.illustrations.credentials",return_value=("url","token")), \
             patch("backend.illustrations.generate",return_value=b64encode(fixture).decode()) as photos:
            child.locator("#ci").fill("Minou, génère une photo de dauphin")
            child.locator("#ci").press("Enter")
            child.wait_for_function("document.querySelector('#cb img')?.naturalWidth>0")
            child.evaluate("onVoice('Montre-moi une image de dauphin')")
            child.wait_for_function("document.querySelectorAll('#cb img').length===2")
            assert photos.await_count==2
            child.evaluate("stop()")
        chat_mic=child.locator("[data-chat-mic]")
        child.evaluate("""()=>{
          window.fakeMicrophone=navigator.mediaDevices.getUserMedia;
          navigator.mediaDevices.getUserMedia=async()=>{throw new DOMException('blocked','NotAllowedError')};
        }""")
        chat_mic.click()
        child.get_by_text("Micro bloqué",exact=False).wait_for()
        child.evaluate("()=>{navigator.mediaDevices.getUserMedia=window.fakeMicrophone}")
        chat_mic.click()
        child.locator("#mic-strip").wait_for()
        assert chat_mic.get_attribute("aria-pressed")=="true"
        chat_mic.click()
        child.wait_for_function("!recording && !S.mic")
        child.evaluate("back()")
        child.locator(".wrap .mic").first.click()
        child.locator("#mic-strip").wait_for()
        child.evaluate("async()=>{await sourceContext.resume();volumeNode.gain.value=.2}")
        child.wait_for_function("document.querySelector('#mic-wave i:nth-child(20)').getBoundingClientRect().height>15")
        assert child.evaluate("document.documentElement.scrollWidth<=innerWidth")
        child.wait_for_function("recording?.segmentHasSpeech")
        child.evaluate("volumeNode.gain.value=0")
        child.wait_for_function("document.querySelector('#mic-wave i:nth-child(20)').getBoundingClientRect().height<5")
        child.wait_for_timeout(1100)
        assert child.evaluate("transcriptions.length===0 && !!recording")
        child.evaluate("volumeNode.gain.value=.2")
        child.wait_for_function("recording?.loudSamples>=3")
        child.evaluate("()=>{volumeNode.gain.value=0;window.lastSound=recording.lastVoice}")
        child.wait_for_function("transcriptions.length===1")
        assert child.evaluate("transcriptions[0]-lastSound>=2000")
        child.locator("#mic-strip").wait_for(state="hidden")
        child.wait_for_function("recording===null")
        assert child.evaluate("()=>{S.kid.h.push('dys');startAutoTranscription();S.kid.h.pop();return !autoMicSession&&!S.mic}")
        child.evaluate("""()=>{
          S.kid.h.push('blind');
          window.SpeechSynthesisUtterance=class {constructor(text){this.text=text}};
          speechSynthesis.getVoices=()=>[{lang:'fr-FR'}];
          speechSynthesis.speak=u=>window.welcome=u;
          welcomeChild();
        }""")
        child.wait_for_function("!!window.welcome")
        assert child.evaluate("welcome.text") == "Bonjour, ça va ? Comment puis-je vous aider ?"
        child.wait_for_timeout(600)
        assert child.evaluate("P.on && !autoMicSession && !S.mic && transcriptions.length===1")
        child.evaluate("welcome.onend()")
        child.locator("#mic-strip").wait_for()
        child.wait_for_timeout(2200)
        assert child.evaluate("transcriptions.length===1")
        child.evaluate("volumeNode.gain.value=.2")
        child.wait_for_function("autoMicSession.segmentHasSpeech")
        child.evaluate("()=>{volumeNode.gain.value=0;window.lastSound=autoMicSession.lastVoice}")
        child.wait_for_function("transcriptions.length===2")
        assert child.evaluate("transcriptions[1]-lastSound>=2000 && autoMicSession.recorder.state==='recording'")
        child.evaluate("volumeNode.gain.value=.2")
        child.wait_for_function("document.querySelector('#mic-wave i:nth-child(20)').getBoundingClientRect().height>15")
        child.wait_for_function("autoMicSession.segmentHasSpeech")
        child.locator("#mic-end").click()
        child.locator("#mic-strip").wait_for(state="hidden")
        child.wait_for_function("transcriptions.length===3")
        child.evaluate("""()=>{
          S.kid.h.pop();
          transcribeAudio=originalTranscribe;
          window.originalFetch=window.fetch;
          window.fetch=(url,opts)=>url==='/voice/transcribe'?Response.json({transcript:'Pourquoi la pluie ?'}):
            url==='/chat'?Response.json({answer:'Les nuages donnent de la pluie.',language:'fr'}):originalFetch(url,opts);
          window.SpeechSynthesisUtterance=class {constructor(text){this.text=text}};
          speechSynthesis.getVoices=()=>[{lang:'fr-FR'}];
          speechSynthesis.speak=u=>window.reply=u;
        }""")
        for automatic in (False, True):
            child.evaluate("""automatic=>{
              window.reply=null;
              if(automatic){S.kid.h.push('blind');startAutoTranscription()}else recordVoice();
            }""",automatic)
            child.wait_for_function("(autoMicSession||recording)?.segmentHasSpeech")
            if automatic:
                child.evaluate("stopUser()")
            child.evaluate("volumeNode.gain.value=0")
            child.wait_for_function("!!window.reply && !!releaseVoiceTurn",timeout=6000)
            assert child.evaluate("!autoMicSession?.recorder && recording?.recorder?.state!=='recording'")
            assert "Pourquoi la pluie" in child.locator("#voice-result").inner_text()
            child.evaluate("reply.onend()")
            child.wait_for_function("(autoMicSession||recording)?.recorder?.state==='recording'")
            child.locator("#mic-end").click()
            child.wait_for_function("!recording&&!autoMicSession")
            child.evaluate("volumeNode.gain.value=.2")
        child.evaluate("()=>{S.kid.h.pop();S.dx=false;dockX();window.fetch=originalFetch;sourceContext.close()}")
        child.evaluate("""() => {
          window.spoken=[];
          window.SpeechSynthesisUtterance=class {constructor(text){this.text=text}};
          speechSynthesis.getVoices=()=>[{lang:'fr-FR'}];
          speechSynthesis.speak=u=>spoken.push(u.text);
          document.addEventListener('contextmenu',e=>window.prevented=e.defaultPrevented);
        }""")
        child.locator("#picture-0 img").click(button="right")
        child.wait_for_function("spoken[0]==='Un petit point noir.'")
        assert child.evaluate("window.prevented")
        child.locator("#description-0 .picture-stop").click()
        child.locator("#picture-1").click(button="right")
        child.wait_for_function("spoken.length===2")
        assert child.evaluate("spoken[1]")==child.locator("#picture-text-1").text_content()
        child.locator("#picture-0").press("Enter")
        child.wait_for_function("spoken[2]==='Un petit point noir.'")
        child.evaluate("""()=>{
          stop();
          window.oldProfiles=S.kid.h;
          window.oldPost=postJSON;
          window.oldText=cur().sl[0].t;
          postJSON=async(path,...args)=>path!=='/api/reading'?oldPost(path,...args):{
            adapted:true,summary:'Les fruits.',slides:cur().sl.map((s,id)=>({id,text:'La banane. Partie '+(id+1)+'.'}))
          };
          S.kid.h=['dys','calm'];draw();
        }""")
        child.get_by_text("Texte adapté par Minou").wait_for()
        assert child.locator(".sl").count()==1
        child.locator("#reading-split").click()
        assert child.locator(".txt .syllables span").all_text_contents()==['ba','na','ne']
        child.evaluate("()=>{P.k='t';followWord(3)}")
        assert child.locator(".txt mark").text_content()=="banane"
        child.get_by_text("Étape suivante",exact=True).click()
        assert "Partie 2" in child.locator(".txt").inner_text()
        child.locator("#reading-original").click()
        assert child.locator(".txt").first.text_content()==child.evaluate("oldText")
        child.evaluate("()=>{S.kid.h=['deaf'];draw()}")
        child.wait_for_function("!!reading.adapted")
        assert not child.locator("#reading-panel [onclick='readText()']").count()
        child.evaluate("()=>{S.kid.h=['audioOnly'];draw();readText()}")
        child.wait_for_function("spoken.some(t=>t.includes('La banane.')&&t.includes('Un petit point noir.'))")
        child.evaluate("()=>{stop();S.kid.h=oldProfiles;postJSON=oldPost;draw()}")
        child.get_by_text("J’ai terminé").click()
        child.get_by_text("Cours terminé !").wait_for()
        child.get_by_text("Faire l’exercice").click()
        child.get_by_text("1. La vache",exact=True).click()
        child.get_by_text("La vache meugle.",exact=True).wait_for()
        child.locator("nav").get_by_text("Accueil",exact=False).first.click()
        child.get_by_text("Ma semaine").click()
        child.get_by_text("Les légumes",exact=True).click()
        child.get_by_text("Faire l’exercice").click()
        child.get_by_text("1. Le brocoli",exact=True).click()
        child.get_by_text("Le brocoli a une tige",exact=False).wait_for()
        from backend.services import MockLLM
        with patch.object(main,"get_llm",return_value=MockLLM()):
            languages=child.evaluate("""async()=>{
                for(const q of ['Pourquoi la pluie ?', 'ما لون التفاحة؟', 'chno hiya toufaha ?', 'What is an apple?'])
                    await send(q,0);
                return S.chat.filter(m=>m.w==='bot').slice(-4).map(m=>m.lang)
            }""")
            assert languages==['fr','ar','ary','fr'], languages
        parent=login("Parent","parent1")
        parent.set_viewport_size({"width":390,"height":844})
        parent.get_by_text("30 jours",exact=True).click()
        assert parent.locator(".chart div").count()==30
        parent.get_by_text("2/2 réponses justes",exact=False).first.wait_for()
        parent.get_by_text("Messagerie",exact=False).first.click()
        parent.get_by_text("Lina · teacher1",exact=False).click()
        parent.locator("textarea").fill("Bonjour")
        parent.get_by_role("button",name="Envoyer",exact=True).click()
        parent.locator("#feed").get_by_text("Bonjour",exact=True).wait_for()
        teacher.get_by_text("Tableau",exact=False).first.click()
        teacher.get_by_text("Messagerie",exact=False).first.click()
        teacher.get_by_text("Lina · parent1",exact=False).click()
        teacher.locator("#feed").get_by_text("Bonjour",exact=True).wait_for()
        management=page_for()
        management.get_by_text("Espace adulte",exact=False).first.click()
        management.get_by_text("Administration",exact=True).click()
        for key in "0932":
            management.keyboard.press(key)
        management.keyboard.press("Enter")
        management.get_by_role("button",name="Consommation IA").click()
        usage=management.locator("#usage-dialog")
        usage.get_by_text("FLUX.1 Schnell",exact=False).wait_for()
        usage.locator("select").select_option("cumulative")
        usage.get_by_text("neurones restants",exact=False).wait_for()
        usage.get_by_text("Fermer").click()
        management.get_by_text("Services, coûts",exact=False).click()
        management.get_by_text("Serveur et SQLite accessibles").wait_for()
        management.get_by_text("Retour",exact=False).first.click()
        management.locator("article").filter(has_text="parent1").get_by_text("Modifier",exact=True).click()
        management.locator('[name="recovery_email"]').fill("updated.test@gmail.com")
        management.get_by_role("button",name="Enregistrer",exact=True).click()
        management.get_by_text("Gmail de récupération · updated.test@gmail.com",exact=True).wait_for()
        with patch("backend.recovery.smtp_config"),patch("backend.recovery.send_code") as mail:
            reset=page_for()
            reset.get_by_text("Espace adulte",exact=False).first.click()
            reset.get_by_text("Parent",exact=True).click()
            reset.get_by_text("Mot de passe oublié ?",exact=True).click()
            reset.locator("[name=recovery_username]").fill("parent1")
            reset.get_by_text("Recevoir un code").click()
            reset.locator("[name=code]").wait_for()
            assert mail.call_args.args[0]=="updated.test@gmail.com"
            reset.locator("[name=code]").fill(mail.call_args.args[1])
            for field in ("new_password","confirm"):
                reset.locator(f"[name={field}]").fill("0876")
            reset.get_by_text("Enregistrer le nouveau mot de passe").click()
            reset.get_by_text("Mot de passe modifié.",exact=False).wait_for()
            reset.locator("[name=password]").fill("0876")
            reset.get_by_text("Entrer",exact=True).click()
            reset.get_by_text("Progrès de mes enfants").wait_for()
        account=dict(username="teacher2",role="teacher",password=password)
        admin.post("/api/accounts",json={**account,"recovery_email":"teacher2@gmail.com"}).raise_for_status()
        with TestClient(main.app,base_url=origin) as existing:
            existing.post("/api/account/login",json=account).raise_for_status()
            existing.put("/api/class",json={"revision":0,"K":[],"L":[dict(
                ti="Mon cours",id=123,m="fr",l="fr",em="",r="Test",ok=True,sl=[])]}).raise_for_status()
            second=login("Professeur","teacher2")
            second.get_by_text("Catalogue de cours",exact=True).click()
            second.get_by_text("Tout sélectionner",exact=False).click()
            second.get_by_text("Ajouter la sélection",exact=True).first.click()
            second.get_by_text("Les fruits",exact=True).wait_for()
            stored=existing.get("/api/class").json()["L"]
            assert len(stored)==17 and stored[0]["ti"]=="Mon cours"
            assert not any(l["ok"] for l in stored[1:])
            second.get_by_text("Catalogue de cours",exact=True).click()
            assert second.locator('#catalog input:disabled').count()==16
            from io import BytesIO
            from docx import Document
            from backend.errors import AIUnavailableError
            source=Document()
            source.add_paragraph("Un exercice. "*1300+"Dernière partie.")
            file=BytesIO()
            source.save(file)
            second.locator("nav").get_by_text("Importer").click()
            with patch.object(main,"get_llm",side_effect=AIUnavailableError("IA hors ligne.")):
                second.locator("#fi").set_input_files({"name":"Exercices.docx","mimeType":
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document","buffer":file.getvalue()})
                second.get_by_text("Nouvelle tentative automatique",exact=False).wait_for()
                second.get_by_text("Adaptation interrompue",exact=False).wait_for(timeout=15000)
            second.locator("nav").get_by_text("Tableau").click()
            from backend.services import MockLLM
            with patch.object(main, "get_llm", return_value=MockLLM()):
                second.locator("nav").get_by_text("Importer").click()
                assert not second.locator("#im, #local-import, #pending-imports button, [data-local]").count()
                second.get_by_text("Brouillon enregistré",exact=False).wait_for()
            draft=existing.get("/api/class").json()["L"][-1]
            assert not draft["ok"] and len(draft["sl"]) > 1 and "Un exercice" in draft["sl"][0]["t"]
            assert len(existing.get("/courses").json())==1
        assert parent.evaluate("document.documentElement.scrollWidth<=innerWidth")
        assert not errors,errors
        browser.close()
        print("Chrome: classroom, exercise, parent report, messaging and monitoring OK")


if __name__=="__main__":
    with tempfile.TemporaryDirectory() as root:
        check(root)
