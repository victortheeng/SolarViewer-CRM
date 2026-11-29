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
 page.evaluate("location.hash='/branding'");page.wait_for_selector('#v16-brand');page.locator('[name=displayName]').fill('Energia Aurora');page.locator('[name=color]').fill('#00695c');page.locator('[name=secondaryColor]').fill('#efb32e');page.locator('[name=useBrandColor]').check();page.locator('[name=pdfStyle]').select_option('classic');page.locator('[name=pdfTitle]').fill('Sua energia, seu futuro');page.locator('[name=intro]').fill('Soluções solares para sua empresa.');page.locator('[name=showGeneration]').uncheck();assert page.locator('#brand-preview-name').inner_text()=='Energia Aurora';assert not page.locator('[data-brand-section=showGeneration]').is_visible()
 from PIL import Image
 import io
 raw=io.BytesIO();Image.new('RGB',(80,40),'teal').save(raw,format='PNG');page.locator('[name=logoFile]').set_input_files({'name':'logo.png','mimeType':'image/png','buffer':raw.getvalue()})
 page.locator('#v16-brand [type=submit]').click();page.wait_for_selector('.company-workspace-brand');assert page.locator('.company-workspace-brand strong').inner_text()=='Energia Aurora';assert page.locator('.company-workspace-brand img').count()==1;assert page.locator('html').get_attribute('data-company-brand')=='true';page.wait_for_selector('#v16-brand');assert page.locator('[name=pdfStyle]').input_value()=='classic';page.evaluate('window.scrollTo(0,0)');page.wait_for_timeout(200);page.screenshot(path=str(root/'test-previews'/'brand_identity.png'))
 page.evaluate("location.hash='/proposals'");page.wait_for_selector('a[href="#/branding"].btn');page.evaluate("location.hash='/dashboard'");page.wait_for_selector('.dashboard-heading');assert page.locator('.company-workspace-brand strong').inner_text()=='Energia Aurora';page.screenshot(path=str(root/'test-previews'/'brand_dashboard.png'))
 page.evaluate("location.hash='/branding'");page.wait_for_selector('#v16-brand');page.set_viewport_size({'width':390,'height':844});page.wait_for_timeout(200);assert page.evaluate('document.documentElement.scrollWidth <= innerWidth+1');page.screenshot(path=str(root/'test-previews'/'brand_mobile.png'),full_page=True);assert not errors,errors
 page.set_viewport_size({'width':1440,'height':1000});page.locator('[data-act=logout]').click();page.wait_for_selector('.v8-landing');assert page.locator('html').get_attribute('data-company-brand') is None;assert not page.locator('.company-workspace-brand').count();print('Brand preview, save, logo, company color, proposals link, mobile, logout isolation: OK')
 browser.close()
