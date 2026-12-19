"""Production frontend smoke test against a disposable SQLite DB. Never loads demo fixtures."""
import os, sys, tempfile, threading, time, socket, json
from pathlib import Path
from datetime import date, timedelta
from cryptography.fernet import Fernet
from playwright.sync_api import sync_playwright
import uvicorn

root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
with tempfile.TemporaryDirectory(prefix="sv-glass-") as temp:
    os.environ.update(DATABASE_URL="sqlite:///"+temp+"/test.db",COOKIE_SECURE="false",SV_PRODUCTION_MODE="false",APP_ENCRYPTION_KEY=Fernet.generate_key().decode())
    import server
    with server.SessionLocal() as db:
        org=server.Org(name="Empresa visual teste",slug="glass-test",plan="starter")
        db.add(org); db.flush()
        db.add(server.User(org_id=org.id,name="Proprietário teste",email="glass@example.com",password=server.PH.hash("S3nhasupersegura2026!"),role="owner"))
        db.add(server.ManualSubscription(org_id=org.id,plan="starter",status="ACTIVE",valid_until=(date.today()+timedelta(days=90)).isoformat()))
        db.add(server.Record(org_id=org.id,kind="leads",body=json.dumps({"name":"Lead preservado","city":"Recife","state":"PE","consumption":500,"source":"Tráfego pago"})))
        db.add(server.Record(org_id=org.id,kind='tasks',body=json.dumps({'title':'Pendência visual','due':server.business_day()})))
        db.commit()
    sock=socket.socket();sock.bind(("127.0.0.1",0));port=sock.getsockname()[1]
    uv=uvicorn.Server(uvicorn.Config(server.app,log_level="error",access_log=False))
    thread=threading.Thread(target=uv.run,kwargs={"sockets":[sock]},daemon=True);thread.start()
    try:
        for _ in range(100):
            if uv.started:break
            time.sleep(.05)
        assert uv.started
        with sync_playwright() as p:
            browser=p.chromium.launch(executable_path=os.environ.get("CHROMIUM_PATH") or None,headless=True,args=["--no-sandbox","--disable-dev-shm-usage"])
            page=browser.new_page(viewport={"width":1440,"height":1000},reduced_motion=os.environ.get("GLASS_MOTION","reduce"))
            errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
            page.route("https://fonts.googleapis.com/**",lambda r:r.abort())
            page.goto(f"http://127.0.0.1:{port}/#/entrar",wait_until="domcontentloaded")
            page.wait_for_selector("#auth-form");page.wait_for_function("!!window.svV700")
            page.locator("#auth-form [name=email]").fill("glass@example.com")
            page.locator("#auth-form [name=password]").fill("wrong-password")
            with page.expect_response(lambda r:r.url.endswith("/api/auth/login")) as response:
                page.locator("#auth-form [type=submit]").click()
            assert response.value.status==401
            page.wait_for_selector("#auth-form")
            page.locator("#auth-form [name=email]").fill("glass@example.com")
            page.locator("#auth-form [name=password]").fill("S3nhasupersegura2026!")
            with page.expect_response(lambda r:r.url.endswith("/api/auth/login")) as response:
                page.locator("#auth-form [type=submit]").click()
            assert response.value.ok
            page.wait_for_selector(".layout .content h1")
            page.wait_for_selector(".sv-dock")
            page.wait_for_function("!document.querySelector('.sv-auth-welcome,[data-sv-ghost]')")
            assert not page.locator("#sv-tour").count()
            assert page.evaluate("async()=>{const r=await fetch('/api/auth/me');return r.ok && (await r.json()).user.email==='glass@example.com'}")
            page.locator(".topbar .logged [data-act=notif]").click()
            page.wait_for_selector(".sv354-notice:has-text('Pendência visual')")
            read=page.locator(".sv354-notice:has-text('Pendência visual') [data-sv354-read]")
            with page.expect_response(lambda r:r.url.endswith("/api/notifications/read"),timeout=8000) as response:
                read.click()
            assert response.value.ok
            page.wait_for_selector(".sv354-notice:not(.unread):has-text('Pendência visual')")
            page.locator("#modal [data-act=close]").click()
            # Navigate using the existing application's hash routes.
            for route,selector in [
                ("leads",".sv-lead-command"),("proposals",".v23-cards"),
                ("calendar",".sv-calendar-panel"),("settings",".settings-grid"),
                ("branding","#sv-crm-brand-form"),("dashboard",".dashboard-heading"),
            ]:
                page.evaluate("route=>location.hash='/'+route", route)
                page.wait_for_selector(selector)
                if route=="leads":
                    page.get_by_text("Lead preservado",exact=False).first.wait_for(state="visible")
                if route=="calendar":
                    page.wait_for_selector(".sv-cal-toggle")
                    page.locator(".sv-cal-toggle [data-v=month]").click()
                    assert page.locator(".v16-calendar").is_visible()
                    page.locator(".sv-cal-toggle [data-v=week]").click()
                    assert page.locator(".sv-week").is_visible()
                if route=="branding":
                    page.wait_for_selector("#sv-aparencia")
                    for field in ["mode","crmColor","crmSecondaryColor","crmSidebarMode","crmTexture"]:
                        assert page.locator("#sv-crm-brand-form [name="+field+"]").count()
                    initial=page.evaluate("async()=>await (await fetch('/api/v16/brand')).json()")
                    page.locator(".sv-accent-option:has([value='#3b82f6'])").click()
                    assert page.locator("#sv-crm-brand-form [name=crmColor]").input_value()=="#3b82f6"
                    assert page.evaluate("async()=>await (await fetch('/api/v16/brand')).json()")==initial
                page.wait_for_timeout(300)
                assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+2"),route
            for width in (768,390):
                page.set_viewport_size({"width":width,"height":844})
                page.wait_for_timeout(350)
                assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+2")
                assert page.locator(".sv359-mobile-nav").is_visible()
                page.locator(".topbar .mobile-menu").click()
                assert page.locator("#side").evaluate("e=>e.classList.contains('mobile-open')")
                page.locator("#side .close-mobile").click()
            assert not errors,errors
            browser.close()
        print("Glass CRM: authentication, existing records, routes, appearance, calendar and mobile verified")
    finally:
        uv.should_exit=True;thread.join(timeout=6)
