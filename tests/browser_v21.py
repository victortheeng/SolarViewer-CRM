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
 page=mount(browser.new_page(viewport={'width':1440,'height':1000}));page.locator('#auth-form [name=email]').fill('test@example.com');page.locator('#auth-form [name=password]').fill('S3nhasupersegura2026!');page.locator('#auth-form [type=submit]').click();page.wait_for_selector('.layout .content h1');page.on('dialog',lambda d:d.accept())
 page.evaluate("location.hash='/leads'");page.wait_for_selector('[data-act=new]');page.locator('[data-act=new]').click();page.wait_for_selector('#record-form');page.locator('#record-form details.v21-assist summary').click();page.locator('#record-form [data-v21-bill-text]').fill('Titular: Cliente V21\nConsumo faturado: 650 kWh');page.locator('[data-v21=bill]').click();page.wait_for_selector('[data-v21-candidate=name]');page.locator('[data-v21-candidate=name]').select_option('Cliente V21');page.locator('[data-v21-candidate=consumption]').select_option('650');page.locator('[data-v21=apply-bill]').click();assert page.locator('#record-form [name=name]').input_value()=='Cliente V21';assert page.locator('#record-form [name=consumption]').input_value()=='650';page.locator('#record-form details.v21-assist summary').click()
 while page.locator('[data-v16=wizard-next]').is_visible():page.locator('[data-v16=wizard-next]').click()
 page.locator('#record-form [type=submit]').click();page.wait_for_selector('text=Cliente V21');print('Bill -> lead form OK',flush=True)
 page.evaluate("location.hash='/marketplace'");page.wait_for_selector('[data-demo-catalog]');page.locator('[data-demo-catalog]').click();page.get_by_text('[DEMO] Módulo monocristalino 550 W',exact=True).wait_for();print('Demo catalog OK',flush=True)
 card=page.locator('.v17-product').filter(has_text='[DEMO] Módulo monocristalino 550 W');card.locator('[data-v21=stock]').click();page.wait_for_selector('#v21-stock');page.locator('#v21-stock [name=quantity]').fill('2');page.locator('#v21-stock [name=reason]').fill('Recebimento teste');page.locator('#v21-stock [type=submit]').click();page.wait_for_function("document.querySelector('#toast').textContent.includes('Movimento registrado')");page.wait_for_selector('[data-v21=stock]');print('Stock movement OK',flush=True)
 page.evaluate("location.hash='/proposals'");page.wait_for_selector('[data-v18=new-quote]');page.locator('[data-v18=new-quote]').click();page.wait_for_selector('#v17-quote');page.locator('#v17-quote [name=leadId]').select_option(label='Cliente V21');page.locator('[data-v18=quote-next]').click();page.locator('#v17-quote [name=kwp]').fill('5.5');page.locator('[data-v18=quote-next]').click();page.locator('[data-v21=kits]').click();page.wait_for_selector('[data-v21=apply-kit]');page.screenshot(path=str(root/'test-previews'/'v21_kit.png'));page.locator('[data-v21=apply-kit]').first.click();assert page.locator('#v17-cart [data-v17-qty]').count()==2;page.locator('[data-v18=quote-next]').click();page.locator('[data-v18=quote-next]').click();page.locator('[data-v18=quote-next]').click();page.locator('#v17-quote [type=submit]').click();page.wait_for_selector('[data-v21=revise]');page.locator('[data-v21=revise]').click();page.wait_for_selector('#v17-quote');assert page.locator('#v17-quote').get_attribute('data-revises-id');page.locator('#modal [data-act=close]').first.click();print('Kit and revision OK',flush=True)
 page.evaluate("location.hash='/solarcalc'");page.wait_for_selector('#v21-finance');page.locator('#v21-finance [type=submit]').click();page.wait_for_selector('#v21-finance-result .v15-summary');page.screenshot(path=str(root/'test-previews'/'v21_finance.png'),full_page=True);print('Finance OK',flush=True)
 page.evaluate("location.hash='/insights'");page.wait_for_selector('#v21-report');page.locator('#v21-report [type=submit]').click();page.wait_for_selector('#v21-report-result .v15-summary');assert not errors,errors;print('Report OK; no JS errors',flush=True);browser.close()
