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
 page=mount(browser.new_page(viewport={'width':1440,'height':1000}));page.locator('#auth-form [name=email]').fill('test@example.com');page.locator('#auth-form [name=password]').fill('S3nhasupersegura2026!');page.locator('#auth-form [type=submit]').click();page.wait_for_selector('.layout .content h1')
 page.evaluate("location.hash='/leads'");page.wait_for_selector('[data-v22-page=next]');assert page.locator('.data-table tbody tr').count()==100;page.locator('[data-v22-page=next]').click();page.wait_for_function("document.querySelector('.v22-pager').textContent.includes('Página 2')");assert page.locator('.data-table tbody tr').count()==21
 page.locator('#table-search').fill('antigo V22');page.wait_for_function("document.querySelector('.data-table tbody').textContent.includes('Cliente antigo V22') && document.querySelectorAll('.data-table tbody tr').length===1");print('Pagination and complete search OK',flush=True)
 page.evaluate("location.hash='/solarcalc'");page.wait_for_selector('.v22-location');page.locator('.v22-location > summary').click();page.locator('[data-v22-uf]').select_option('PE');page.locator('[data-v22-city]').fill('Recife');page.wait_for_selector('datalist option[value=Recife]',state='attached');page.locator('[data-v21=city-irr]').click();page.wait_for_function("document.querySelector('[data-v21-irr-result]').textContent.includes('Recife / PE')");assert page.locator('#solar-form [name=hsp]').input_value()=='5.20';page.screenshot(path=str(root/'test-previews'/'v22_location.png'));print('City search -> irradiation OK (stubbed NASA)',flush=True)
 page.locator('#v20-solar-lead').select_option(label='Cliente antigo V22');assert page.locator('[data-v22-city]').input_value()=='Recife';assert page.locator('[data-v22-uf]').input_value()=='PE';print('Customer location autofill OK',flush=True)
 # Check every visible module route independently, with the new pagination enabled.
 routes=page.locator('.side [data-nav]').evaluate_all('(els)=>[...new Set(els.map(e=>e.dataset.nav))]')
 for target in routes:
  page.evaluate("target=>location.hash='/'+target",target);page.wait_for_timeout(150);page.wait_for_function("()=>document.querySelector('.content h1') || document.querySelector('.content .notice.error')",timeout=6000);assert not page.locator('.content .notice.error').count(),(target,page.locator('.content').inner_text());assert not errors,(target,errors)
 print('V22 navigation checked:',len(routes),'routes',flush=True)
 admin=mount(browser.new_page(viewport={'width':1440,'height':1000}),True);admin.locator('#login [name=email]').fill('admin@example.com');admin.locator('#login [name=password]').fill('Admin-seguro-teste-2026!');admin.locator('#login [type=submit]').click();admin.wait_for_selector('[data-tab=diagnostics]');admin.locator('[data-tab=diagnostics]').click();admin.wait_for_selector('text=Central de diagnóstico');assert admin.get_by_text('2 municípios',exact=True).is_visible();admin.screenshot(path=str(root/'test-previews'/'v22_diag.png'));assert not errors,errors;print('Admin diagnostics OK; no JS errors',flush=True);browser.close()
