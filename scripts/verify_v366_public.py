import hashlib,json,urllib.request,urllib.error,time
from pathlib import Path
BASE='https://solarviewer.com.br'
def get(path):
    request=urllib.request.Request(BASE+path,headers={'Cache-Control':'no-cache','Accept-Encoding':'identity','User-Agent':'SolarViewer-release-verification/1.0'})
    with urllib.request.urlopen(request,timeout=12) as r:
        return r.read()
ready=json.loads(get('/api/ready'))
print('Readiness:',ready.get('status'),flush=True)
assert ready.get('status')=='ok'
for page,asset in [('/','app.js'),('/administracao','admin.js')]:
    asset_url='/static/'+asset+'?v=366-modules'
    html=get(page+'?release_probe=366')
    print(page,'new release marker:',asset_url.encode() in html,flush=True)
    assert asset_url.encode() in html, 'Release missing from '+page
    actual=hashlib.sha256(get(asset_url)).hexdigest()
    expected=hashlib.sha256(Path('static',asset).read_bytes()).hexdigest()
    print(asset,'actual',actual,'expected',expected,flush=True)
    assert actual==expected,'Different public asset'
print('PRODUCTION_V366_ASSETS_VERIFIED',flush=True)
