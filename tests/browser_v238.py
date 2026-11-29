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
 page.evaluate("location.hash='/proposals'");page.wait_for_selector('[data-v18=new-quote]');assert page.locator('.content h1').inner_text()=='Propostas';page.locator('[data-v18=new-quote]').click();f=page.locator('#v17-quote');f.wait_for();f.locator('[name=leadId]').select_option(label='Cliente antigo V22');f.locator('[name=kwp]').fill('5.5');f.locator('[name=phases]').select_option('Monofásico 220 V');f.locator('[name=roofType]').select_option('Cerâmico');f.locator('[data-v18=quote-next]').click();f.locator('[data-v237-demo]').click();f.locator('[data-v21=apply-kit]').first.wait_for();f.locator('[data-v21=apply-kit]').first.click();f.locator('[type=submit]').click();page.wait_for_selector('.v238-detail');page.screenshot(path=str(root/'test-previews/v238_detail.png'))
 page.locator('.v238-detail [data-v23=share]').click();page.wait_for_selector('#v23-share-url');link=page.locator('#v23-share-url').input_value();token=link.split('#')[1];rid=page.locator('[data-v23=delivered]').get_attribute('data-id');page.locator('#modal [data-act=close]').first.click();page.locator('.v236-proposal [data-v23=qdetail]').click();page.locator('.v238-detail [data-v17=approve]').click();page.wait_for_selector('.v238-lock');assert page.locator('.v238-detail [data-v21=revise]').count()==0;page.locator('#modal [data-act=close]').first.click();assert page.locator('.v236-proposal [data-act=edit], .v236-proposal [data-act=delete], .v236-proposal [data-v23=discount]').count()==0;page.locator('.v236-proposal [data-v23=sold]').click();page.wait_for_function("document.querySelector('.v236-proposal')?.innerText.includes('Vendida')");assert page.locator('.v236-proposal [data-v23=sold]').count()==0
 # Use the same real API bridge for public PDF fetches. The native browser viewer is not asserted in headless Chromium.
 public=browser.new_page(viewport={'width':1100,'height':850});public.on('pageerror',lambda e:errors.append(str(e)));client=TestClient(server.app,base_url='http://testserver')
 def pubbridge(path,method,headers):
  r=client.request(method,path,headers=headers);binary=r.headers.get('content-type')=='application/pdf';return {'status':r.status_code,'body':base64.b64encode(r.content).decode() if binary else r.text,'type':r.headers.get('content-type'),'binary':binary}
 public.expose_function('pubbridge',pubbridge);public.evaluate("""()=>{window.fetch=async(path,opts={})=>{const r=await pubbridge(path,opts.method||'GET',opts.headers||{});return new Response(r.binary?Uint8Array.from(atob(r.body),c=>c.charCodeAt(0)):r.body,{status:r.status,headers:{'Content-Type':r.type}})}}""");public.evaluate('(t)=>location.hash=t',token)
 from bs4 import BeautifulSoup
 soup=BeautifulSoup((root/'static/quote.html').read_text(),'html.parser');soup.script.decompose();soup.link.decompose();public.set_content(str(soup));public.add_style_tag(content=(root/'static/quote-view.css').read_text());public.add_script_tag(content=(root/'static/quote.js').read_text());public.wait_for_selector('#tools:visible');assert public.locator('form').count()==0;assert public.locator('#pdf').get_attribute('src').startswith('blob:');assert public.locator('#download').get_attribute('href').startswith('blob:');assert client.get('/api/v17/public/quote/pdf',headers={'x-quote-token':token}).status_code==200
 (root/'test-previews/v238_sample.pdf').write_bytes(client.get('/api/v17/public/quote/pdf',headers={'x-quote-token':token}).content)
 page.evaluate("location.hash='/dashboard'");page.wait_for_selector('.dashboard-grid');assert not errors,errors;print('Propostas, tensão, compartilhamento PDF, bloqueio, vendido e dashboard: OK',flush=True);browser.close()
