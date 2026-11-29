import os,sys,tempfile,json,base64
from pathlib import Path
from datetime import date,timedelta
from urllib.parse import urlsplit
from cryptography.fernet import Fernet
from playwright.sync_api import sync_playwright
from fastapi.testclient import TestClient
root=Path(__file__).resolve().parents[1];os.chdir(root);tmp=tempfile.TemporaryDirectory();os.environ['DATABASE_URL']='sqlite:///'+tmp.name+'/test.db';os.environ['COOKIE_SECURE']='false';os.environ['APP_ENCRYPTION_KEY']=Fernet.generate_key().decode();sys.path.insert(0,str(root));import server
with server.SessionLocal() as d:
 o=server.Org(name='Empresa de teste',slug='v16-browser',plan='starter');d.add(o);d.flush();d.add(server.User(org_id=o.id,name='Cliente teste',email='test@example.com',password=server.PH.hash('S3nhasupersegura2026!'),role='owner'));d.add(server.ManualSubscription(org_id=o.id,plan='starter',status='ACTIVE',valid_until=(date.today()+timedelta(days=90)).isoformat()));d.add(server.PlatformAdmin(email='admin@example.com',password=server.PH.hash('Admin-seguro-teste-2026!')));d.add(server.Record(org_id=o.id,kind='equipment',body=json.dumps({'name':'Módulo teste 550 W','price':500,'stock':20,'kind':'Módulo','power':550})));d.commit()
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
  r=client.request(method,path,headers=headers,content=body);return {'status':r.status_code,'body':r.text,'type':r.headers.get('content-type','application/json')}
 page.expose_function('svTestBridge',bridge)
 page.evaluate("""()=>{const store={};Object.defineProperty(window,'localStorage',{value:{getItem:k=>store[k]??null,setItem:(k,v)=>store[k]=String(v),removeItem:k=>delete store[k]}});window.fetch=async(path,opts={})=>{const r=await window.svTestBridge(String(path),opts.method||'GET',opts.headers||{},opts.body||null);return new Response(r.body,{status:r.status,headers:{'Content-Type':r.type}})}}""")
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
 browser=p.chromium.launch(executable_path=os.environ.get('CHROMIUM_PATH') or None,headless=True,args=['--no-sandbox','--disable-dev-shm-usage'])
 page=mount(browser.new_page(viewport={'width':1440,'height':1000}));page.locator('#auth-form [name=email]').fill('test@example.com');page.locator('#auth-form [name=password]').fill('S3nhasupersegura2026!');page.locator('#auth-form [type=submit]').click();page.wait_for_selector('.layout .content h1');page.on('dialog',lambda d:d.accept())
 page.evaluate("location.hash='/leads'");page.wait_for_selector('.v231-board');assert page.locator('.v231-column').count()==4;assert not page.locator('.v18-subtabs').count();assert not page.locator('[data-v23=prefs]').count();assert not page.locator('[data-act=import-csv]').count()
 page.locator('.head-actions [data-act=new]').click();page.wait_for_selector('.v231-lead-form');f=page.locator('#record-form');assert f.locator('.v231-form-section').count()==2;assert not f.locator('[name=notes]').count();f.locator('[name=name]').fill('Lead teste V231');f.locator('[name=source]').select_option('Internet');f.locator('[data-v231=today]').click();assert f.locator('[data-v231-date]').input_value()==date.fromisoformat(server.business_day()).strftime('%d/%m/%Y');past=date.fromisoformat(server.business_day())-timedelta(days=6);f.locator('[data-v231-date]').fill(past.strftime('%d/%m/%Y'));f.locator('[name=cep]').fill('53400000');page.wait_for_function("document.querySelector('[name=address]')?.value.includes('Rua Teste')");f.locator('[name=address]').fill('Rua Teste, 10, Centro, Paulista - PE');f.locator('[name=consumption]').fill('600');page.screenshot(path=str(root/'test-previews'/'v232_lead_form.png'));f.locator('[type=submit]').click();page.wait_for_selector('.v231-board .v23-card:has-text("Lead teste V231")');card=page.locator('.v23-card:has-text("Lead teste V231")');assert card.locator('.v23-ring b').text_content()=='6'
 for theme in ('light','dark'):
  page.evaluate("t=>{document.documentElement.dataset.theme=t;document.querySelector('.layout').dataset.visual='glass'}",theme)
  colors=card.evaluate("c=>{let s=getComputedStyle(c);return [s.borderTopColor,s.borderRightColor,s.borderBottomColor,s.borderLeftColor,getComputedStyle(c.querySelector('.v23-ring span')).color]}")
  assert len(set(colors))==1,colors
  assert page.locator('#module-summary .module-summary-grid').evaluate("g=>getComputedStyle(g).gridTemplateColumns.split(' ').length")==3
  print(theme,colors,flush=True)
  page.screenshot(path=str(root/'test-previews'/f'v233_leads_{theme}.png'))
 page.set_viewport_size({'width':390,'height':844});assert page.locator('#module-summary .module-summary-grid').evaluate("g=>getComputedStyle(g).gridTemplateColumns.split(' ').length")==1
 page.set_viewport_size({'width':1440,'height':1000})

 card.locator('[data-act=edit]').click();page.wait_for_selector('.v231-lead-form');assert f.locator('[name=address]').input_value()=='Rua Teste, 10, Centro, Paulista - PE';assert not f.locator('[name=street]').count();assert f.locator('[data-v231-date]').input_value()==past.strftime('%d/%m/%Y');assert f.locator('.v231-form-section').count()==2;page.locator('.modal-head [data-act=close]').click();page.locator('#table-search').fill('Lead teste V231');page.wait_for_function("document.querySelectorAll('.v231-board .v23-card').length===1");card.drag_to(page.locator('[data-board-drop=scheduled]'));page.wait_for_selector('#record-form[data-kind=appointments]');assert f.locator('[data-v231-br=date]').count()==1
 assert not f.locator('.v16-wizard').count();assert f.locator('.v231-form-section').count()==2;page.screenshot(path=str(root/'test-previews'/'v232_agenda.png'))
 f.locator('[type=submit]').click();page.wait_for_selector('[data-board-drop=scheduled] .v23-card:has-text("Lead teste V231")');print('Scheduled board, unified form, first meeting and mocked CEP OK',flush=True)
 card.locator('.v23-card-actions [data-v23=lost]').click();page.wait_for_selector('#v23-lost');page.locator('#v23-lost [name=reason]').select_option('Outros');page.locator('[data-v232-other]').fill('Mudança de planos');page.locator('#v23-lost button').click();page.wait_for_selector('[data-board-drop=lost] .v23-card:has-text("Lead teste V231")');card.drag_to(page.locator('[data-board-drop=active]'));page.wait_for_selector('[data-board-drop=active] .v23-card:has-text("Lead teste V231")');card.locator('[data-v23=profile]').click();page.locator('[data-v23=contact]').click();page.locator('#v23-contact [name=situation]').fill('Retorno realizado');page.locator('#v23-contact button').click();page.wait_for_selector('.v23-card:has-text("Retorno realizado")');assert card.locator('.v23-ring b').text_content()=='0';assert card.evaluate("c=>getComputedStyle(c).borderTopColor===getComputedStyle(c.querySelector('.v23-ring span')).color");page.screenshot(path=str(root/'test-previews'/'v232_board.png'));print('Lost, reactivated and contact reset OK',flush=True)
 page.locator('#table-search').fill('');page.wait_for_function("document.querySelectorAll('.v231-board .v23-card').length>1")
 assert page.locator('#table-search').get_attribute('placeholder')=='Buscar lead…'
 # Simulate raster tiles; never load the public service during automation.
 page.route('https://tile.openstreetmap.org/**',lambda r:r.fulfill(status=200,content_type='image/png',body=base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+a6XcAAAAASUVORK5CYII=')))
 page.locator('[data-v23=map]').click();page.wait_for_selector('.v234-map-view');page.wait_for_selector('.v234-map-tile');assert page.locator('.v234-map-tile').count()>0
 assert page.locator('[data-map-lead]').count()>=1
 page.locator('[data-map-select]').filter(has_text='Cliente antigo V22').click();assert 'Centro do município' in page.locator('[data-map-detail]').inner_text();assert int(page.locator('.v234-map-view').get_attribute('data-zoom'))>=11
 z=int(page.locator('.v234-map-view').get_attribute('data-zoom'));page.locator('[data-map-zoom=in]').click();page.wait_for_function(f"document.querySelector('.v234-map-view').dataset.zoom==='{z+1}'")
 page.locator('[data-map-zoom=reset]').click();assert int(page.locator('.v234-map-view').get_attribute('data-zoom'))<z
 page.locator('[data-map-search]').fill('Cliente comum 000');assert page.locator('[data-map-select]').count()==1;page.locator('[data-map-select]').click();page.locator('[data-map-pin]').click();page.locator('.v234-map-view').click();page.wait_for_function("document.querySelector('[data-map-detail]')?.textContent.includes('Coordenadas registradas')");print('Map search, zoom, location update OK',flush=True)
 page.locator('[data-map-offline]').click();page.wait_for_selector('.v232-map-svg');page.locator('.modal-head [data-act=close]').click();page.evaluate("location.hash='/dashboard'");page.wait_for_selector('.dashboard-grid');assert not page.locator('.v231-board').count();assert not errors,errors;print('Fallback and dashboard OK',flush=True);browser.close()
