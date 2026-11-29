import os,sys,tempfile,json,base64
from pathlib import Path
from datetime import date,timedelta
from urllib.parse import urlsplit
from cryptography.fernet import Fernet
from playwright.sync_api import sync_playwright
from fastapi.testclient import TestClient
root=Path(__file__).resolve().parents[1];os.chdir(root);tmp=tempfile.TemporaryDirectory();os.environ['DATABASE_URL']='sqlite:///'+tmp.name+'/test.db';os.environ['COOKIE_SECURE']='false';os.environ['APP_ENCRYPTION_KEY']=Fernet.generate_key().decode();sys.path.insert(0,str(root));import server
with server.SessionLocal() as d:
 o=server.Org(name='Empresa de teste',slug='v16-browser',plan='starter');d.add(o);d.flush();d.add(server.User(org_id=o.id,name='Cliente teste',email='test@example.com',password=server.PH.hash('S3nhasupersegura2026!'),role='owner'));d.add(server.ManualSubscription(org_id=o.id,plan='starter',status='ACTIVE',valid_until=(date.today()+timedelta(days=90)).isoformat()));d.add(server.PlatformAdmin(email='admin@example.com',password=server.PH.hash('Admin-seguro-teste-2026!')));d.commit()
(root/"test-previews").mkdir(exist_ok=True)
import municipios_v21,v21
municipios_v21.ROOT=Path(tmp.name);(Path(tmp.name)/'data').mkdir();(Path(tmp.name)/'data'/'municipios.csv').write_text('codigo_ibge,nome,latitude,longitude,capital,codigo_uf\n2611606,Recife,-8.05,-34.9,1,26\n2609600,Olinda,-8.01,-34.85,0,26\n',encoding='utf-8')
v21.fetch_power=lambda lat,lon:{'ANN':5.2,**{m:5 for m in v21.MONTHS}}
with server.SessionLocal() as d:
 oid=d.query(server.Org).filter_by(slug='v16-browser').one().id
 from datetime import timedelta
 d.add(server.Record(org_id=oid,kind='leads',body=json.dumps({'name':'Cliente antigo V22','city':'Recife','state':'PE','consumption':500}),updated=server.utc()-timedelta(days=10),created=server.utc()-timedelta(days=10)))
 d.add_all([server.Record(org_id=oid,kind='leads',body=json.dumps({'name':f'Cliente comum {i:03d}'})) for i in range(120)]);d.commit()

errors=[]
def mount(page,admin=False):
 client=TestClient(server.app,base_url='http://testserver');page.set_default_timeout(6000);page.on('pageerror',lambda e:errors.append(str(e)))
 def bridge(path,method,headers,body):
  if path=='/api/v16/lookup/cep/53400000':return {'status':200,'body':json.dumps({'logradouro':'Rua Teste','bairro':'Centro','localidade':'Paulista','uf':'PE'}),'type':'application/json'}
  r=client.request(method,path,headers=headers,content=body);return {'status':r.status_code,'body':base64.b64encode(r.content).decode() if r.headers.get('content-type')=='application/pdf' else r.text,'binary':r.headers.get('content-type')=='application/pdf','type':r.headers.get('content-type','application/json')}
 page.expose_function('svTestBridge',bridge)
 page.evaluate("""()=>{const store={};Object.defineProperty(window,'localStorage',{value:{getItem:k=>store[k]??null,setItem:(k,v)=>store[k]=String(v),removeItem:k=>delete store[k]}});window.fetch=async(path,opts={})=>{const r=await window.svTestBridge(String(path),opts.method||'GET',opts.headers||{},opts.body||null);return new Response(r.binary?Uint8Array.from(atob(r.body),c=>c.charCodeAt(0)):r.body,{status:r.status,headers:{'Content-Type':r.type}})}}""")
 if not admin:page.evaluate("location.hash='/entrar'")
 from bs4 import BeautifulSoup
 soup=BeautifulSoup((root/'static'/('admin.html' if admin else 'index.html')).read_text(),'html.parser')
 scripts=[]
 for script in soup.find_all('script'):
  if script.get('src'):scripts.append((root/script['src'].split('?')[0].lstrip('/')).read_text())
  else:scripts.append(script.string or '')
  script.decompose()
 for link in soup.find_all('link'):
  if link.get('rel')==['stylesheet']:
   style=soup.new_tag('style');style.string=(root/link['href'].split('?')[0].lstrip('/')).read_text().replace('/static/noise-v18.png','data:image/png;base64,'+base64.b64encode((root/'static/noise-v18.png').read_bytes()).decode());link.replace_with(style)
  else:link.decompose()
 page.set_content(str(soup),wait_until="domcontentloaded")
 for script in scripts:page.add_script_tag(content=script)
 return page
with sync_playwright() as p:
 browser=p.chromium.launch(executable_path='/usr/bin/chromium',headless=True,args=['--no-sandbox','--disable-dev-shm-usage'])
 page=mount(browser.new_page(viewport={'width':1440,'height':1000}));page.locator('#auth-form [name=email]').fill('test@example.com');page.locator('#auth-form [name=password]').fill('S3nhasupersegura2026!');page.locator('#auth-form [type=submit]').click();page.wait_for_selector('.layout .content h1');page.on('dialog',lambda d:d.accept())

 page.wait_for_selector('.dashboard-grid')
 page.wait_for_selector('.v240-setup');assert page.locator('.side-scroll [data-nav=automations]').count()==0
 page.evaluate("location.hash='/settings'");page.wait_for_selector('[data-v236=rules]');assert page.locator('.v18-subtabs a[href="#/webhooks"],.v18-subtabs a[href="#/customfields"]').count()==0
 page.locator('[data-v236=rules]').click();page.wait_for_selector('#v236-rules');page.locator('#v236-rules [name=tariff]').fill('1');page.locator('#v236-rules [name=moduleWatts]').fill('550');page.locator('#v236-rules [name=hsp]').fill('5');page.locator('#v236-rules button[type=submit]').click();page.wait_for_selector('#v236-rules',state='detached');page.wait_for_selector('[data-v23=prefs]');page.locator('[data-v23=prefs]').click();page.wait_for_selector('#v23-prefs');assert 'Atenção (dias)' in page.locator('#v23-prefs').inner_text() and 'Atrasado (dias)' in page.locator('#v23-prefs').inner_text();page.locator('#v23-prefs button').click();page.wait_for_selector('#v23-prefs',state='detached')
 page.evaluate("location.hash='/dashboard'");page.wait_for_selector('.dashboard-grid');assert page.locator('.v240-setup').count()==0
 page.route('https://tile.openstreetmap.org/**',lambda route:route.fulfill(status=200,content_type='image/png',body=base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+j3X8AAAAASUVORK5CYII=')))
 page.evaluate("location.hash='/solarcalc'");page.wait_for_selector('#v240-calc');f=page.locator('#v240-calc');assert f.locator('[name=panels]').input_value()=='8';f.locator('[name=investment]').fill('12000');assert 'R$' in f.locator('[data-v240-finance]').inner_text();assert '30 meses' in f.locator('[data-v240-finance]').inner_text() or '31 meses' in f.locator('[data-v240-finance]').inner_text(),f.locator('[data-v240-finance]').inner_text()
 f.locator('[name=mode][value=panels]').check();f.locator('[name=panels]').fill('10');assert f.locator('[name=consumption]').input_value()=='660.00';assert '4,40 kW' in f.locator('[data-v240-system]').inner_text()
 f.locator('[data-v22-uf]').select_option('PE');f.locator('[data-v22-city]').fill('Recife');f.locator('[data-v21=city-irr]').click();page.wait_for_function("document.querySelector('[data-v240-hsp]')?.textContent.includes('5,20')");assert f.locator('[name=consumption]').input_value()=='686.40';assert 'NASA POWER. Local consultado: Recife / PE' in f.locator('[data-v240-hsp]').inner_text()
 f.locator('[data-v240-map=in]').click();f.locator('.v240-map').click(position={'x':120,'y':100});assert f.locator('[data-v240-map-query]').is_enabled();f.locator('[data-v240-map-query]').click();page.wait_for_function("document.querySelector('[data-v240-hsp]')?.textContent.includes('NASA POWER. Local consultado:') && !document.querySelector('[data-v240-hsp]').textContent.includes('Recife / PE')");assert f.locator('.v240-map-pin').count()==1
 page.screenshot(path=str(root/'test-previews'/'v240_calculator.png'),full_page=True)
 page.set_viewport_size({'width':390,'height':844});page.wait_for_timeout(200);assert page.locator('.v240-calc').evaluate('(e)=>e.scrollWidth<=e.clientWidth+2');
 assert not errors,errors
 print('Setup alert, retired menu, settings labels, solar calculation, payback, NASA city/map, mobile: OK',flush=True);browser.close()
