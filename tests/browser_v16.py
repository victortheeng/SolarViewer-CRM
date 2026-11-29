import os,sys,tempfile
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
   style=soup.new_tag('style');style.string=(root/link['href'].split('?')[0].lstrip('/')).read_text();link.replace_with(style)
  else:link.decompose()
 page.set_content(str(soup),wait_until="domcontentloaded")
 for script in scripts:page.add_script_tag(content=script)
 return page
with sync_playwright() as p:
 browser=p.chromium.launch(executable_path=os.environ.get('CHROMIUM_PATH') or None,headless=True,args=['--no-sandbox','--disable-dev-shm-usage']);print('chromium launched',flush=True)
 page=mount(browser.new_page(viewport={'width':1440,'height':1000}));page.locator('#auth-form [name=email]').fill('test@example.com');page.locator('#auth-form [name=password]').fill('S3nhasupersegura2026!');page.locator('#auth-form [type=submit]').click();page.wait_for_selector('.layout .content h1');page.wait_for_timeout(300);print('login ok',flush=True)
 page.locator('details[data-navgroup="0"] summary').click();assert not page.locator('details[data-navgroup="0"]').evaluate('(el)=>el.open');page.locator('details[data-navgroup="0"] summary').click();print('nav ok',flush=True)
 page.evaluate("location.hash='/leads'");page.wait_for_selector('[data-act=new]');page.locator('[data-act=new]').click();page.wait_for_selector('.v16-wizard');page.locator('[data-v16=wizard-next]').click();assert page.locator('.v16-wizard').get_attribute('data-wizard-step')=='0';page.locator('#record-form [name=name]').fill('Lead browser');page.locator('#record-form [name=email]').fill('lead@example.com');page.locator('[data-v16=wizard-next]').click();assert page.locator('.v16-wizard').get_attribute('data-wizard-step')=='1';page.locator('[data-v16=wizard-back]').click();assert page.locator('#record-form [name=name]').input_value()=='Lead browser';page.locator('[data-v16=wizard-next]').click();page.locator('[data-v16=wizard-next]').click();page.locator('[data-v16=wizard-next]').click();page.locator('[data-v16=wizard-next]').click();assert page.locator('.v16-review').is_visible();page.wait_for_timeout(300);page.screenshot(path=str(root/'test-previews'/'v16_cadastro.png'));page.locator('#record-form [type=submit]').click();page.wait_for_selector('text=Lead browser');print('wizard ok',flush=True)
 page.evaluate("location.hash='/assistant'");page.wait_for_selector('#v16-chat');page.screenshot(path=str(root/'test-previews'/'v16_ia.png'));page.locator('[data-v16=chat-prompt]').first.click();assert page.locator('#v16-chat textarea').input_value();page.evaluate("location.hash='/calendar'");page.wait_for_selector('.v16-calendar');page.locator('[data-v16=calendar-next]').click();page.evaluate("location.hash='/deye'");page.wait_for_selector('text=Conexão Deye');page.evaluate("location.hash='/support'");page.wait_for_selector('#v16-support');page.locator('#v16-support [name=subject]').fill('Teste browser');page.locator('#v16-support [name=message]').fill('Mensagem de teste');page.locator('#v16-support [type=submit]').click();page.wait_for_selector('text=Teste browser');page.evaluate("location.hash='/dashboard'");page.wait_for_selector('[data-v16=dash-custom]');page.screenshot(path=str(root/'test-previews'/'v16_dashboard.png'));page.locator('[data-v16=dash-custom]').click();page.locator('#v16-dashboard input').first.uncheck();page.locator('#v16-dashboard [type=submit]').click();assert not page.locator('.metrics').is_visible();print('CRM pages ok',flush=True)
 admin=mount(browser.new_page(viewport={'width':1440,'height':1000}),True);admin.locator('#login [name=email]').fill('admin@example.com');admin.locator('#login [name=password]').fill('Admin-seguro-teste-2026!');admin.locator('#login [type=submit]').click();admin.wait_for_selector('[data-tab=integrations]');admin.locator('[data-tab=integrations]').click();admin.wait_for_selector('#v16-integrations');admin.screenshot(path=str(root/'test-previews'/'v16_admin.png'));admin.locator('#v16-integrations [name=deyeEnabled]').check();admin.locator('#v16-integrations [type=submit]').click();admin.wait_for_selector('text=Aplicação principal ainda não configurada · Disponível');admin.locator('[data-tab=finance]').click();admin.wait_for_selector('#v16-expense');admin.locator('#v16-expense [name=name]').fill('Teste');admin.locator('#v16-expense [name=amount]').fill('20.50');admin.locator('#v16-expense [type=submit]').click();admin.wait_for_selector('text=R$ 20,50');admin.locator('[data-tab=support]').click();admin.wait_for_selector('#v16-reply');assert not errors,errors;print('admin ok, no page errors',flush=True);browser.close()
