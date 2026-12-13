"""Optional browser integration check. Run directly with Playwright and Chrome installed."""
import os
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
        def page_for():
            page=browser.new_page(viewport={"width":1280,"height":850})
            client=TestClient(main.app,base_url=origin)
            def route(r):
                req=r.request
                if not req.url.startswith(origin+"/"):
                    r.abort()
                    return
                response=client.request(req.method,req.url,content=req.post_data_buffer,
                                        headers={"content-type":req.headers.get("content-type","")})
                r.fulfill(status=response.status_code,body=response.content,content_type=response.headers.get("content-type",""))
            page.route("**/*",route)
            page.on("pageerror",lambda error: errors.append(str(error)))
            page.set_default_timeout(4000)
            page.on("dialog",lambda dialog:dialog.accept())
            page.goto(origin)
            return page

        admin.post("/api/adult/login",json={"code":"0932"}).raise_for_status()
        password="example-for-tests"
        admin.post("/api/accounts",json=dict(username="teacher1",role="teacher",password=password)).raise_for_status()
        def login(role,user):
            p=page_for()
            p.get_by_text("Espace adulte",exact=False).first.click()
            p.get_by_text(role,exact=True).click()
            p.locator('[name=username]').fill(user)
            p.locator('[name=password]').fill(password)
            p.locator('button[type=submit]').click()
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
        teacher.get_by_text("Les animaux de la ferme",exact=True).first.click()
        from base64 import b64decode
        fixture=b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=")
        teacher.locator("#course-edit input[type=file]").first.set_input_files(
            {"name":"test.png","mimeType":"image/png","buffer":fixture})
        teacher.locator("#scene-0 img").wait_for()
        teacher.locator("#scene-0 img").click(button="right")
        teacher.get_by_text("La description nécessite",exact=False).wait_for()
        teacher.locator('[name="description-0"]').fill("Un petit point noir.")
        teacher.get_by_text("Valider ce cours",exact=False).click()
        teacher.get_by_text("Cours enregistré et validé.",exact=True).wait_for()
        teacher.keyboard.press("Escape")
        teacher.locator("nav").get_by_text("Tableau").first.click()
        admin.post("/api/accounts",json=dict(username="parent1",role="parent",password=password,children=["123456"])).raise_for_status()
        child=page_for()
        child.set_viewport_size({"width":390,"height":844})
        child.get_by_text("Prénom et identifiant",exact=False).first.click()
        child.locator("#kn").fill("Lina")
        child.locator("#ki").fill("123456")
        child.locator("#ki").press("Enter")
        child.get_by_text("Ma semaine").click()
        assert child.evaluate("document.documentElement.scrollWidth<=innerWidth")
        child.get_by_text("Les animaux de la ferme",exact=True).click()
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
        management.get_by_text("Services, coûts",exact=False).click()
        management.get_by_text("Serveur et SQLite accessibles").wait_for()
        account=dict(username="teacher2",role="teacher",password=password)
        admin.post("/api/accounts",json=account).raise_for_status()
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
        assert parent.evaluate("document.documentElement.scrollWidth<=innerWidth")
        assert not errors,errors
        browser.close()
        print("Chrome: classroom, exercise, parent report, messaging and monitoring OK")


if __name__=="__main__":
    with tempfile.TemporaryDirectory() as root:
        check(root)
