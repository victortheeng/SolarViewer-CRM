"""Isolated external release probe; never merge this branch."""
import hashlib,json,time,urllib.request,urllib.error
from pathlib import Path
from playwright.sync_api import sync_playwright
BASE='https://solarviewer.com.br'
def get(path):
    sep='&' if '?' in path else '?'
    req=urllib.request.Request(BASE+path+sep+'release_probe='+str(time.time_ns()),headers={'Cache-Control':'no-cache','Accept-Encoding':'identity'})
    with urllib.request.urlopen(req,timeout=20) as r:
        return r.read()
def verify():
    assert json.loads(get('/api/ready')).get('status')=='ok','API not ready'
    for page,asset in [('/','app.js'),('/administracao','admin.js')]:
        path='/static/'+asset+'?v=366-modules'
        assert path.encode() in get(page),'Expected release missing from '+page
        assert hashlib.sha256(get(path)).digest()==hashlib.sha256(Path('static',asset).read_bytes()).digest(),'Asset differs: '+asset
    # An unauthenticated, empty request must be rejected before any mutation.
    req=urllib.request.Request(BASE+'/api/platform/companies/00000000-0000-0000-0000-000000000000/modules',data=b'{}',headers={'Content-Type':'application/json'},method='PUT')
    try:
        with urllib.request.urlopen(req,timeout=15) as r:
            raise AssertionError('Unexpected unauthenticated response: '+str(r.status))
    except urllib.error.HTTPError as e:
        assert e.code==401,'New backend route not confirmed: '+str(e.code)
    with sync_playwright() as p:
        b=p.chromium.launch(headless=True,args=['--no-sandbox'])
        for width,height in [(1440,900),(375,812)]:
            page=b.new_page(viewport={'width':width,'height':height})
            page.goto(BASE+'/#/entrar',wait_until='domcontentloaded')
            page.locator('.sv-auth365 #auth-form').wait_for()
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
            page.close()
        page=b.new_page()
        page.goto(BASE+'/administracao',wait_until='domcontentloaded')
        page.locator('#login').wait_for()
        b.close()
    print('PRODUCTION_V366_VERIFIED: exact frontend assets, readiness, unauthenticated backend module route, public login and admin login',flush=True)
for attempt in range(10):
    try:
        verify()
        break
    except Exception as e:
        print(f'PRODUCTION_V366_ATTEMPT {attempt+1}: {type(e).__name__}: {e}',flush=True)
        if attempt==9:raise
        time.sleep(30)
