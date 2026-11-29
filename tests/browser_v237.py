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
 browser=p.chromium.launch(executable_path='/usr/bin/chromium',headless=True,args=['--no-sandbox','--disable-dev-shm-usage'])
 page=mount(browser.new_page(viewport={'width':1440,'height':1000}));page.locator('#auth-form [name=email]').fill('test@example.com');page.locator('#auth-form [name=password]').fill('S3nhasupersegura2026!');page.locator('#auth-form [type=submit]').click();page.wait_for_selector('.layout .content h1');page.on('dialog',lambda d:d.accept())
 page.evaluate("location.hash='/settings'");page.wait_for_selector('[data-v236=rules]');page.locator('[data-v236=rules]').click();page.wait_for_selector('#v236-rules');page.locator('#v236-rules [name=labor]').fill('1000');page.locator('#v236-rules [name=marginPct]').fill('20');page.locator('#v236-rules [name=cashDiscount]').fill('10');page.locator('#v236-rules button[type=submit]').click();page.wait_for_selector('#v236-rules',state='detached')
 page.evaluate("location.hash='/proposals'");page.wait_for_selector('[data-v18=new-quote]');assert page.locator('#module-summary .module-stat small').all_text_contents()==['Total de propostas','Enviadas','Visualizadas','Vencidas','Vendidas'];assert page.locator('.head-actions [data-v18=manual-quote],.head-actions [data-v23=new-client]').count()==0;assert page.locator('.module-summary-proposals .module-summary-grid').evaluate('e=>getComputedStyle(e).gridTemplateColumns.split(" ").length')==5;page.locator('[data-v18=new-quote]').click();page.wait_for_selector('#v17-quote');f=page.locator('#v17-quote');assert f.locator('[data-qstep]').count()==2
 f.locator('[name=leadId]').select_option(label='Cliente antigo V22');f.locator('[name=sizingMode]').select_option('kwh');assert float(f.locator('[name=kwp]').input_value())>0;f.locator('[name=sizingMode]').select_option('kwp');f.locator('[name=kwp]').fill('5.5');f.locator('[name=phases]').select_option('Monofásico');f.locator('[name=roofType]').select_option('Cerâmico');assert f.locator('[name=deliveryCity]').input_value()=='Recife - PE';page.screenshot(path=str(root/'test-previews/v237_stage1.png'));f.locator('[data-v18=quote-next]').click();f.locator('[data-v21=kits]').wait_for();page.wait_for_function("document.querySelector('[data-v21-kits]').innerText.includes('Não há combinações')");f.locator('[data-v237-demo]').click();f.locator('[data-v21=apply-kit]').first.wait_for();assert f.locator('[data-v237-catalog] .v17-product').count()==16;assert f.locator('[name=leadId] option:checked').inner_text()=='Cliente antigo V22';assert f.locator('[name=pricingMode]').input_value()=='cash';f.locator('[data-v237-demo]').click();page.wait_for_function("document.querySelector('#toast').innerText.includes('16 já existentes')");assert f.locator('[data-v237-catalog] .v17-product').count()==16;f.locator('[data-v21=apply-kit]').first.wait_for();f.locator('[data-v21=apply-kit]').first.click();assert 'R$' in f.locator('#v17-total').inner_text();f.locator('[name=pricingMode]').select_option('finance');assert '60x' in f.locator('#v236-payment-summary').inner_text();f.locator('[name=pricingMode]').select_option('cash');page.screenshot(path=str(root/'test-previews/v237_stage2.png'));f.locator('[type=submit]').click();page.wait_for_selector('.v17-eyebrow:has-text("COTAÇÃO CONGELADA")');page.locator('#modal [data-act=close]').first.click();page.wait_for_selector('.v236-proposal');assert page.locator('#module-summary .module-stat strong').first.inner_text()=='1';assert page.locator('.v236-valid-ring').count()==1;assert page.locator('.v236-thermometer').count()==1;page.locator('[data-v18=new-quote]').click();page.locator('[data-v236=new-lead]').click();page.wait_for_selector('.v231-lead-form');page.locator('#record-form [name=name]').fill('Novo cliente proposta');page.locator('[data-v231=today]').click();page.locator('#record-form [name=consumption]').fill('700');page.locator('#record-form [type=submit]').click();page.wait_for_selector('#v17-quote');assert page.locator('#v17-quote [name=leadId] option:checked').inner_text()=='Novo cliente proposta';assert page.locator('#v17-quote [name=consumption]').input_value()=='700';page.locator('#modal [data-act=close]').first.click();page.evaluate("location.hash='/dashboard'");page.wait_for_selector('.dashboard-grid');assert not errors,errors;print('Five summary cards, no duplicate buttons, 16 demo items, idempotent import, proposal save, new lead and dashboard OK',flush=True);browser.close()
