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
            full=os.environ.get("GLASS_MOTION","reduce")!="reduce"
            if not full:
                page.add_init_script("localStorage.setItem('sv-motion','reduced')")
            # Simulate a slow API without altering the application or production data.
            page.add_init_script("""(()=>{const real=window.fetch;window.sv758Test={delays:{},counts:{}};
              window.fetch=async function(input,init){const path=new URL(typeof input==='string'?input:input.url,location.href).pathname;
              const state=window.sv758Test;state.counts[path]=(state.counts[path]||0)+1;
              const delay=state.delays[path]||0;const res=await real.apply(this,arguments);
              if(delay)await new Promise(r=>setTimeout(r,delay));return res}})()""")
            errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
            page.route("https://fonts.googleapis.com/**",lambda r:r.abort())
            page.goto(f"http://127.0.0.1:{port}/#/entrar",wait_until="domcontentloaded")
            page.wait_for_selector("#auth-form");page.wait_for_function("!!window.svV700")
            assert page.evaluate("document.documentElement.classList.contains('sv-motion-reduced')")== (not full)
            def assert_stars():
                # Click a real empty part of the page, not a control.
                page.wait_for_selector("#sv-sky",state="attached")
                assert page.evaluate("""()=>{const a=document.querySelector('#sv-sky'),b=document.querySelector('#sv-silk');return !b||Number(getComputedStyle(a).zIndex)>Number(getComputedStyle(b).zIndex)}""")
                point=page.evaluate("""()=>{for(let y=80;y<innerHeight-60;y+=20)for(let x=20;x<innerWidth-20;x+=20){const e=document.elementFromPoint(x,y);if(e&&!e.closest('a,button,input,select,textarea,label,form,summary,details,.auth-card,.sv-auth-preview,[role=button],.v8-card,.v8-screen,.v8-header,.v8-footer,.sv-demo-layout,.v8-roi-controls,.v8-roi-result,.checkout-pending,.v8-journey > *'))return {x,y}}return null}""")
                assert point, "No empty background available"
                page.mouse.click(point["x"],point["y"])
                page.wait_for_function("""p=>{const c=document.querySelector('#sv-sky'),ctx=c.getContext('2d'),d=ctx.getImageData(Math.max(0,p.x-16),Math.max(0,p.y-16),32,32).data;let n=0;for(let i=3;i<d.length;i+=4)if(d[i]>80)n++;return n>35}""",arg=point,timeout=2500)
            if full:
                assert_stars()
                page.wait_for_selector('.sv-shine',state='attached',timeout=4500)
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
            if full:
                page.wait_for_selector("#sv-auth-transition",state="attached")
                page.wait_for_selector(".sv-auth-welcome")
                assert page.locator(".layout").evaluate("el=>getComputedStyle(el).visibility")=="hidden"
            page.wait_for_selector(".layout .content h1")
            page.wait_for_selector("#sv-auth-transition",state="detached")
            page.wait_for_selector(".sv-dock")
            page.wait_for_function("!document.querySelector('.sv-auth-welcome,[data-sv-ghost]')")
            page.wait_for_selector('#sv-tour',timeout=7000)
            page.locator('#sv-tour .sv-tour-next').click()
            page.locator('#sv-tour .sv-tour-skip').click()
            assert page.evaluate("Object.keys(localStorage).some(k=>k.endsWith(':tour-v759'))")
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
                if route=="leads":
                    page.evaluate("""()=>{sv758Test.delays['/api/team']=1000;sv758Test.counts['/api/team']=0}""")
                    # Click twice synchronously, before any asynchronous callback can run.
                    assert page.evaluate("""()=>{const b=document.querySelector('.page-head [data-act=new]');b.click();b.click();return !!document.querySelector('#record-form [name=name]')}""")
                    page.wait_for_function("document.querySelector('#record-form [name=name]').closest('label').classList.contains('sv-fl')")
                    def form_geometry():
                        return page.evaluate('''()=>['.modal-box','#record-form [name=name]','#record-form [name=address]'].map(s=>{const r=document.querySelector(s).getBoundingClientRect();return [r.width,r.height,r.top]})''')
                    initial_geometry=form_geometry()
                    page.locator('#record-form [name=name]').fill('Teste de resposta imediata')
                    page.wait_for_function("!document.querySelector('#record-form [type=submit]').disabled")
                    assert page.locator('#record-form [name=name]').input_value()=='Teste de resposta imediata'
                    assert page.evaluate("sv758Test.counts['/api/team']")==1
                    assert form_geometry()==initial_geometry,(initial_geometry,form_geometry())
                    assert page.locator('#modal .modal-box').count()==1
                    if full and page.locator('#sv-silk').count():
                        # Rendering must be stable while modal is open, including keystrokes and hover.
                        def silk_pixels():
                            return page.evaluate("""()=>{let c=document.querySelector('#sv-silk');return c&&c.toDataURL()}""")
                        page.wait_for_timeout(200);before=silk_pixels()
                        page.locator('#record-form [name=name]').press('End')
                        page.locator('#record-form [name=name]').press('A')
                        page.mouse.move(300,300);page.wait_for_timeout(250)
                        assert silk_pixels()==before
                    page.locator('#modal [data-act=close]').first.click()
                    page.evaluate("sv758Test.delays['/api/team']=0")
                if route=="proposals":
                    page.evaluate("""()=>{sv758Test.delays['/api/v23/quote-rules']=1000;sv758Test.counts['/api/v23/quote-rules']=0;sv758Test.counts['/api/fortlev/surfaces']=0}""")
                    assert page.evaluate("""()=>{const b=document.querySelector('[data-v18=new-quote]');b.click();b.click();return !!document.querySelector('[data-sv-form-pending=quote]')}""")
                    page.wait_for_selector('#v17-quote')
                    assert page.evaluate("sv758Test.counts['/api/v23/quote-rules']")==1
                    assert page.evaluate("sv758Test.counts['/api/fortlev/surfaces']")==0
                    assert page.locator('#modal .modal-box').count()==1
                    assert page.evaluate("""()=>{const b=document.querySelector('.v18-quote-steps');return getComputedStyle(b,'::before').content==='none'&&getComputedStyle(b,'::after').content==='none'}""")
                    page.locator('#v17-quote [name=quickName]').fill('Proposta teste')
                    page.locator('#modal [data-act=close]').first.click()
                    # Cancel during loading; the late network response must not resurrect the modal.
                    page.locator('[data-v18=new-quote]').click()
                    page.wait_for_selector('[data-sv-form-pending=quote]')
                    page.locator('#modal [data-act=close]').first.click()
                    page.wait_for_timeout(1300)
                    assert page.locator('#modal .modal-box').count()==0
                    page.evaluate("sv758Test.delays['/api/v23/quote-rules']=0")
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
                    assert page.locator('[data-sv-ap=sounds]').get_attribute('aria-checked')=='true'
                    assert page.locator('[data-sv-ap=motion]').get_attribute('aria-checked')==str(full).lower()
                    if full:
                        page.locator('[data-sv-ap=sounds]').click()
                        page.wait_for_function("localStorage.getItem('sv-sounds')==='off'")
                        page.locator('[data-sv-ap=sounds]').click()
                        page.wait_for_function("localStorage.getItem('sv-sounds')==='on'")
                        page.locator('[data-sv-ap=motion]').click()
                        page.wait_for_function("document.documentElement.classList.contains('sv-motion-reduced')")
                        page.locator('[data-sv-ap=motion]').click()
                        page.wait_for_function("!document.documentElement.classList.contains('sv-motion-reduced')")
                    compact=page.locator('[data-sv-ap=density][data-v=compact]')
                    row=page.locator('.sv-ap-row').first
                    page.wait_for_function("document.querySelector('[data-sv-ap=motion]').getAttribute('aria-checked')===String(!document.documentElement.classList.contains('sv-motion-reduced'))")
                    normal=row.evaluate('e=>e.offsetHeight')
                    compact.click()
                    page.wait_for_selector('[data-sv-ap=density][data-v=compact][aria-checked=true]',timeout=3000)
                    assert row.evaluate('e=>e.offsetHeight')<normal
                    page.locator('[data-sv-ap=density][data-v=comfortable]').click()
                    assert not page.locator('[data-v=daynight]').count()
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
            if full:
                page.set_viewport_size({"width":1440,"height":1000})
                page.locator(".sv-account-trigger").click()
                page.locator("#sv-account-menu [data-act=logout]").click()
                page.wait_for_selector(".v8-landing")
                page.wait_for_function("document.documentElement.classList.contains('sv-public-on')")
                assert_stars()
                page.evaluate("location.hash='/entrar'")
                page.wait_for_selector("#auth-form")
                assert_stars()
                page.locator("#auth-form [name=email]").fill("glass@example.com")
                page.locator("#auth-form [name=password]").fill("S3nhasupersegura2026!")
                page.locator("#auth-form [type=submit]").click()
                page.wait_for_selector(".sv-auth-welcome")
                assert page.locator(".layout").evaluate("el=>getComputedStyle(el).visibility")=="hidden"
                page.wait_for_selector("#sv-auth-transition",state="detached")
                page.wait_for_selector(".layout .content h1")
            page.wait_for_timeout(800)
            assert not page.locator('#sv-tour').count()
            assert not errors,errors
            browser.close()
        print("Glass CRM: authentication, existing records, routes, appearance, calendar and mobile verified")
    finally:
        uv.should_exit=True;thread.join(timeout=6)
