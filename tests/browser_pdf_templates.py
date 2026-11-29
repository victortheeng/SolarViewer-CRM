"""Chromium with API bridge, isolated disposable database (no external APIs)."""
import os,sys,tempfile,json,io,base64
from pathlib import Path
from datetime import date,timedelta
from reportlab.pdfgen import canvas
from playwright.sync_api import sync_playwright
from fastapi.testclient import TestClient
from bs4 import BeautifulSoup
root=Path(__file__).resolve().parents[1];sys.path.insert(0,str(root));os.chdir(root)
with tempfile.TemporaryDirectory() as td:
 os.environ.update(DATABASE_URL='sqlite:///'+str(Path(td)/'test.db'),COOKIE_SECURE='false',SV_PRODUCTION_MODE='false')
 import server
 with server.SessionLocal() as d:
  org=server.Org(name='Empresa teste',slug='pdf-test',plan='starter');d.add(org);d.flush();user=server.User(org_id=org.id,name='Vendedor Teste',email='test@example.com',password=server.PH.hash('S3nhasupersegura2026!'),role='owner');d.add(user);d.flush();d.add(server.ManualSubscription(org_id=org.id,plan='starter',status='ACTIVE',valid_until=(date.today()+timedelta(days=90)).isoformat()));lead=server.Record(org_id=org.id,kind='leads',body=json.dumps({'name':'Cliente teste','owner':user.id}));d.add(lead);d.flush();d.add(server.Record(org_id=org.id,kind='proposals',body=json.dumps({'leadId':lead.id,'kwp':5.5,'price':25000,'consumption':600})));d.commit()
 b=io.BytesIO();c=canvas.Canvas(b);c.drawString(50,800,'Layout institucional de teste');c.showPage();c.save()
 client=TestClient(server.app);last_pdf=[];errors=[]
 def bridge(path,method,headers,body,multipart):
  if multipart is not None:
   data={};files={}
   for entry in multipart:
    k,v=entry
    if isinstance(v,dict):
     if v['name']:files[k]=(v['name'],base64.b64decode(v['data']),v['type'])
    else:data[k]=v
   r=client.request(method,path,headers=headers,data=data,files=files)
  else:r=client.request(method,path,headers=headers,content=body)
  if r.headers.get('content-type')=='application/pdf':last_pdf.append(r.content)
  return {'status':r.status_code,'body':base64.b64encode(r.content).decode(),'type':r.headers.get('content-type','application/json')}
 with sync_playwright() as p:
  browser=p.chromium.launch(executable_path=os.getenv('CHROMIUM_PATH') or '/usr/bin/chromium',args=['--no-sandbox','--disable-dev-shm-usage']);page=browser.new_page(viewport={'width':1440,'height':1000},accept_downloads=True);page.set_default_timeout(10000);page.on('pageerror',lambda e:errors.append(str(e)))
  page.expose_function('svTestBridge',bridge)
  page.evaluate('''()=>{const store={};Object.defineProperty(window,'localStorage',{value:{getItem:k=>store[k]??null,setItem:(k,v)=>store[k]=String(v),removeItem:k=>delete store[k]}});window.fetch=async(path,opts={})=>{let multipart=null,body=opts.body||null;if(body instanceof FormData){multipart=[];for(const [k,v] of body){if(v instanceof File){const buf=new Uint8Array(await v.arrayBuffer());let s='';for(let i=0;i<buf.length;i++)s+=String.fromCharCode(buf[i]);multipart.push([k,{name:v.name,type:v.type,data:btoa(s)}])}else multipart.push([k,v])}body=null}const r=await window.svTestBridge(String(path),opts.method||'GET',opts.headers||{},body,multipart);return new Response(Uint8Array.from(atob(r.body),c=>c.charCodeAt(0)),{status:r.status,headers:{'Content-Type':r.type}})}}''');page.evaluate("location.hash='/entrar'")
  soup=BeautifulSoup((root/'static/index.html').read_text(),'html.parser');scripts=[]
  for script in soup.find_all('script'):
   scripts.append((root/script['src'].split('?')[0].lstrip('/')).read_text() if script.get('src') else script.string or '');script.decompose()
  for link in soup.find_all('link'):
   if link.get('rel')==['stylesheet']:
    style=soup.new_tag('style');style.string=(root/link['href'].split('?')[0].lstrip('/')).read_text();link.replace_with(style)
   else:link.decompose()
  page.set_content(str(soup),wait_until="domcontentloaded");
  for script in scripts:page.add_script_tag(content=script)
  page.locator('#auth-form [name=email]').fill('test@example.com');page.locator('#auth-form [name=password]').fill('S3nhasupersegura2026!');page.locator('#auth-form [type=submit]').click();page.wait_for_selector('.layout');page.evaluate("location.hash='/proposals'");page.wait_for_selector('[data-pdt=list]');page.locator('[data-pdt=list]').click();page.locator('#pdt-upload [name=name]').fill('Modelo teste');page.locator('#pdt-upload [name=file]').set_input_files({'name':'modelo.pdf','mimeType':'application/pdf','buffer':b.getvalue()});page.locator('#pdt-upload input[type=checkbox]').check();page.locator('#pdt-upload [type=submit]').click();page.wait_for_selector('#pdt-sheet img[src]');page.locator('#pdt-sheet img').evaluate('(img)=>img.decode()');overlay=page.locator('#pdt-overlay');box=overlay.bounding_box();page.mouse.move(box['x']+box['width']*.1,box['y']+box['height']*.1);page.mouse.down();page.mouse.move(box['x']+box['width']*.7,box['y']+box['height']*.17,steps=10);page.mouse.up();page.wait_for_selector('#pdt-field');page.locator('#pdt-field [name=key]').select_option('price');page.locator('#pdt-field [type=submit]').click();page.locator('[data-pdt=save]').click();page.wait_for_timeout(350);assert page.locator('#pdt-slots').inner_text().strip()=='Valor da proposta';page.locator('[data-act=close]').click();page.locator('[data-pdt=choose]').first.click();page.wait_for_selector('[data-pdt=generate]');page.locator('[data-pdt=generate]').click();page.wait_for_selector('#pdt-generate');page.locator('#pdt-generate [type=submit]').click();page.wait_for_timeout(500)
  from pypdf import PdfReader
  assert last_pdf and 'R$ 25.000,00' in PdfReader(io.BytesIO(last_pdf[-1])).pages[0].extract_text();assert not errors,errors;browser.close();print('Chromium com ponte de API: login, upload, arraste, edição, salvar, selecionar modelo, gerar PDF e conferir valor: OK')
