"""Temporary external production verification; this branch is not for deployment."""
import json, urllib.request, time
from playwright.sync_api import sync_playwright
base = 'https://solarviewer.com.br'
def get(path):
    request = urllib.request.Request(base+path, headers={'Cache-Control':'no-cache','User-Agent':'SolarViewer-release-verification/1.0'})
    with urllib.request.urlopen(request, timeout=20) as response:
        return response.read().decode('utf-8')
for attempt in range(1,5):
    try:
        ready=json.loads(get('/api/ready'))
        assert ready.get('status')=='ok', 'API not ready'
        html=get('/?release_probe=365')
        assert '/static/auth-v365.css?v=1' in html, 'New stylesheet absent from production index'
        assert '/static/app.js?v=365-auth' in html, 'New script absent from production index'
        assert '.sv-auth365' in get('/static/auth-v365.css?v=1'), 'Unexpected stylesheet'
        assert 'Bem-vindo de volta' in get('/static/app.js?v=365-auth'), 'Unexpected script'
        with sync_playwright() as p:
            browser=p.chromium.launch(headless=True,args=['--no-sandbox'])
            for width,height in [(1440,900),(375,812)]:
                page=browser.new_page(viewport={'width':width,'height':height})
                page.goto(base+'/#/entrar',wait_until='domcontentloaded',timeout=30000)
                page.locator('.sv-auth365 #auth-form').wait_for(timeout=20000)
                assert page.get_by_role('heading',name='Bem-vindo de volta').is_visible()
                assert page.locator('#auth-form [type=submit]').is_visible()
                pw=page.locator('#auth-form [name=password]')
                pw.fill('local-visual-probe-not-a-credential')
                page.locator('[data-act=auth-password-toggle]').click()
                assert pw.get_attribute('type')=='text'
                page.locator('[data-act=auth-password-toggle]').click()
                assert pw.get_attribute('type')=='password'
                assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
                page.close()
            browser.close()
        print('PRODUCTION_V365_VERIFIED: readiness, release assets, desktop, mobile and password visibility OK',flush=True)
        break
    except Exception as error:
        print(f'PRODUCTION_PROBE_ATTEMPT_{attempt}: {type(error).__name__}: {error}',flush=True)
        if attempt==4: raise
        time.sleep(30)
