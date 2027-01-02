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
import municipios_v21,v21,regional_grid
regional_grid.distributor_candidates=lambda code:['Neoenergia Pernambuco']
municipios_v21.ROOT=Path(tmp.name);(Path(tmp.name)/'data').mkdir();(Path(tmp.name)/'data'/'municipios.csv').write_text('codigo_ibge,nome,latitude,longitude,capital,codigo_uf\n2611606,Recife,-8.05,-34.9,1,26\n2609600,Olinda,-8.01,-34.85,0,26\n2602308,Bonito,-8.47,-35.73,0,26\n5002209,Bonito,-21.12,-56.48,0,50\n',encoding='utf-8')
v21.fetch_power=lambda lat,lon:{'ANN':5.2,**{m:5 for m in v21.MONTHS}}
with server.SessionLocal() as d:
 oid=d.query(server.Org).filter_by(slug='v16-browser').one().id
 from datetime import timedelta
 d.add(server.Record(org_id=oid,kind='leads',body=json.dumps({'name':'Cliente antigo V22','city':'Recife','state':'PE','consumption':500,'source':'Tráfego pago'}),updated=server.utc()-timedelta(days=10),created=server.utc()-timedelta(days=10)))
 d.add_all([server.Record(org_id=oid,kind='leads',body=json.dumps({'name':f'Cliente comum {i:03d}','source':'Tráfego pago',**({'address':'Recife'} if i==1 else {})})) for i in range(120)]);d.commit()

errors=[]
def mount(page,admin=False):
 client=TestClient(server.app,base_url='http://testserver');page.set_default_timeout(6000);page.on('pageerror',lambda e:errors.append(str(e)))
 def bridge(path,method,headers,body):
  if isinstance(body,dict) and body.get('__multipart__'):
   entries=body['__multipart__'];fields={};files={}
   for entry in entries:
    if entry['file']:files[entry['key']]=(entry['name'],base64.b64decode(entry['data']),entry['mime'])
    else:fields[entry['key']]=entry['value']
   r=client.request(method,path,headers=headers,data=fields,files=files)
  else:r=client.request(method,path,headers=headers,content=body)
  mime=r.headers.get('content-type','application/json')
  binary=mime.startswith('application/pdf')
  return {'status':r.status_code,'body':base64.b64encode(r.content).decode() if binary else r.text,'type':mime,'binary':binary}
 page.expose_function('svTestBridge',bridge)
 page.evaluate("""()=>{const store={'sv-motion':'reduced'};Object.defineProperty(window,'localStorage',{value:{getItem:k=>store[k]??null,setItem:(k,v)=>store[k]=String(v),removeItem:k=>delete store[k]}});const nativeFetch=window.fetch.bind(window);window.fetch=async(path,opts={})=>{if(String(path).startsWith('blob:'))return nativeFetch(path,opts);let body=opts.body||null;if(body instanceof FormData){const entries=[];for(const [key,value] of body.entries()){if(value instanceof File){const bytes=new Uint8Array(await value.arrayBuffer());let binary='';for(const byte of bytes)binary+=String.fromCharCode(byte);entries.push({key,file:true,name:value.name,mime:value.type||'application/octet-stream',data:btoa(binary)})}else entries.push({key,file:false,value})}body={__multipart__:entries}}const r=await window.svTestBridge(String(path),opts.method||'GET',opts.headers||{},body);return new Response(r.binary?Uint8Array.from(atob(r.body),c=>c.charCodeAt(0)):r.body,{status:r.status,headers:{'Content-Type':r.type}})}}""")
 if not admin:page.evaluate("location.hash='/entrar'")
 from bs4 import BeautifulSoup
 soup=BeautifulSoup((root/'static'/('admin.html' if admin else 'index.html')).read_text(),'html.parser')
 scripts=[]
 for script in soup.find_all('script'):
  if script.get('src'):scripts.append((root/script['src'].split('?')[0].lstrip('/')).read_text())
  else:scripts.append(script.string or '')
  script.decompose()
 for link in soup.find_all('link'):
  if link.get('rel')==['stylesheet'] and link.get('href','').startswith('/static/'):
   style=soup.new_tag('style');style.string=(root/link['href'].split('?')[0].lstrip('/')).read_text().replace('/static/noise-v18.png','data:image/png;base64,'+base64.b64encode((root/'static/noise-v18.png').read_bytes()).decode());link.replace_with(style)
  else:link.decompose()
 page.set_content(str(soup),wait_until="domcontentloaded")
 # This suite exercises other workflows. Onboarding is tested in browser_glass.
 page.evaluate('''()=>{const get=localStorage.getItem;localStorage.getItem=k=>k.endsWith(':tour-v759')?'1':get(k)}''')
 for script in scripts:page.add_script_tag(content=script)
 return page
def capture_themes(page, name):
 themes=page.evaluate("()=>[document.documentElement.dataset.theme,document.documentElement.dataset.sidebarTheme]")
 for theme in ('light','dark'):
  page.evaluate("theme=>{document.documentElement.dataset.theme=theme;document.documentElement.dataset.sidebarTheme=theme}",theme)
  page.screenshot(path=str(root/'test-previews'/f'v437-{name}-{theme}.png'),animations='disabled')
 page.evaluate("themes=>{document.documentElement.dataset.theme=themes[0];document.documentElement.dataset.sidebarTheme=themes[1]}",themes)

with sync_playwright() as p:
 browser=p.chromium.launch(executable_path=os.environ.get('CHROMIUM_PATH') or None,headless=True,args=['--no-sandbox','--disable-dev-shm-usage'])
 # Public landing: CTA contrast, no predefined plans, legacy links and mobile layout.
 public=mount(browser.new_page(reduced_motion='reduce',viewport={'width':1440,'height':1000}))
 public.wait_for_selector('#auth-form')
 assert public.locator('.sv-auth-preview').is_visible()
 assert not public.locator('.auth-art').count()
 pw=public.locator('#auth-form [name=password]')
 pw.fill('example-password')
 toggle=public.locator('[data-act=auth-password-toggle]')
 toggle.click()
 assert pw.get_attribute('type')=='text' and toggle.get_attribute('aria-pressed')=='true'
 toggle.click()
 assert pw.get_attribute('type')=='password' and pw.input_value()=='example-password'
 assert public.locator('#auth-form [name=company]').count()==0
 assert public.locator('.sv-auth-company').count()==0
 assert public.locator('.sv-auth368').count()==1
 assert public.locator('.sv-auth367-landscape,.sv-auth367-ribbon').count()==0
 assert public.locator('.sv-auth-preview-metrics>div').count()==2
 assert public.locator('.sv-auth-preview-nav svg').count()==4
 assert public.locator('.sv-auth-preview').evaluate("el=>getComputedStyle(el).transform")=='none'
 assert public.locator('.sv-auth-preview').evaluate("el=>getComputedStyle(el).filter")=='none'
 assert public.locator('.sv-auth-preview-metrics b').first.evaluate("el=>parseFloat(getComputedStyle(el).fontSize)")>=14
 assert public.locator('.auth-card').evaluate("el=>el.getBoundingClientRect().width")<=510
 assert public.locator('.sv-auth-preview').evaluate("el=>el.getBoundingClientRect().width")<=550
 assert public.evaluate("""()=>[...document.querySelectorAll('.sv-auth368,.sv-auth368 *')].every(el=>!getComputedStyle(el).backgroundImage.includes('url('))""")
 public.screenshot(path=str(root/'test-previews/login-v368-desktop.png'))
 for width,height in [(1024,768),(1366,768),(1920,1080),(2560,1440)]:
  public.set_viewport_size({'width':width,'height':height})
  assert public.locator('.sv-auth-preview').is_visible()
  assert public.locator('#auth-form [type=submit]').is_visible()
  assert public.evaluate("document.documentElement.scrollWidth<=innerWidth")
 public.set_viewport_size({'width':1440,'height':1000})
 assert public.locator('.auth-card').evaluate("el=>getComputedStyle(el).backdropFilter!=='none'")
 assert public.locator('#auth-form input[name=email]').get_attribute('placeholder')=='voce@email.com'
 assert public.evaluate("document.documentElement.scrollWidth<=innerWidth")
 public.set_viewport_size({'width':375,'height':812})
 assert public.locator('.sv-auth-mobile-brand').is_visible()
 assert not public.locator('.auth-panel').is_visible()
 assert public.locator('#auth-form [type=submit]').is_visible()
 assert public.evaluate("document.documentElement.scrollWidth<=innerWidth")
 public.screenshot(path=str(root/'test-previews/login-v368-mobile.png'))
 public.set_viewport_size({'width':1440,'height':1000})
 public.evaluate("location.hash='/cadastro?convite=12345678901234567890123456789012'")
 public.wait_for_selector('#auth-form [name=invite]')
 assert public.locator('#auth-form [name=invite]').input_value()=='12345678901234567890123456789012'
 assert public.locator('#auth-form [name=password]').get_attribute('minlength')=='12'
 assert public.locator('#auth-form [name=name]').is_visible()
 public.evaluate("location.hash='/'")
 public.wait_for_selector('#inicio')
 cta=public.locator('#inicio .v8-hero-actions .btn.primary')
 assert cta.inner_text()=='Falar com a gente'
 public.wait_for_function("document.documentElement.classList.contains('sv-public-on')")
 assert cta.evaluate("el=>getComputedStyle(el).backgroundImage.includes('gradient')")
 assert cta.is_visible()
 plans=public.locator('#planos')
 assert plans.get_by_role('heading',name='Montaremos o plano ideal para você.').count()==1
 assert plans.get_by_role('link',name='Conversar com a gente').count()==1
 assert not any(x in plans.inner_text() for x in ('Starter','Business','Até 3 usuários','Até 12 usuários','Até 60 usuários'))
 assert plans.locator('a[href*="plano="]').count()==0
 public.set_viewport_size({'width':375,'height':812})
 assert cta.is_visible()
 assert cta.evaluate("el=>el.getBoundingClientRect().right<=innerWidth")
 cta.click()
 public.wait_for_selector('.checkout-heading h1')
 assert public.locator('.checkout-heading h1').inner_text()=='Vamos montar o plano ideal para você.'
 public.evaluate("location.hash='/contratar?plano=starter'")
 public.wait_for_function("document.querySelector('.checkout-heading h1')?.textContent==='Vamos montar o plano ideal para você.'")
 assert not public.locator('.checkout-heading').get_by_text('starter',exact=False).count()
 public.close()
 assert not errors,errors
 print('Public landing: CTA contrast, custom plan, contact route and mobile OK',flush=True)
 page=mount(browser.new_page(reduced_motion='reduce',viewport={'width':1440,'height':1000}));page.locator('#auth-form [name=email]').fill('test@example.com');page.locator('#auth-form [name=password]').fill('S3nhasupersegura2026!');page.locator('#auth-form [type=submit]').click();page.wait_for_selector('.layout .content h1')
 page.wait_for_selector('.sv409-overview-tabs')
 assert page.locator('#side details[data-navgroup="0"] [data-nav]').count()==0
 assert page.locator('#side [data-sv424-overview] .sv410-group-chevron').count()==0
 assert page.locator('#side [data-sv424-overview]').get_attribute('aria-current')=='page'
 assert page.locator('.sv409-overview-tabs a').all_inner_texts()==['Dashboard','Relatórios']
 assert page.locator('.sv409-overview-tabs a[aria-current]').get_attribute('href')=='#/dashboard'
 page.locator('.sv409-overview-tabs a[href="#/insights"]').click()
 page.wait_for_selector('#v21-report')
 assert page.locator('.sv439-report-metrics .sv439-report-kpi').count()==4
 assert page.locator('.sv439-report-panel').count()>=3
 page.locator('#v21-report [type=submit]').click()
 page.locator('#v21-report-result .sv439-period-metrics').wait_for()
 assert page.locator('#v21-report-result .sv439-period-progress').count()==2
 capture_themes(page,'reports-v439')
 assert page.locator('#side [data-sv424-overview]').get_attribute('aria-current')=='page'
 assert page.locator('.sv409-overview-tabs a[aria-current]').get_attribute('href')=='#/insights'
 assert page.locator('.sv409-overview-tabs').evaluate("el=>!!(el.compareDocumentPosition(document.querySelector('#v21-period'))&Node.DOCUMENT_POSITION_FOLLOWING)")
 for width in (1440,390):
  page.set_viewport_size({'width':width,'height':900})
  assert page.locator('.sv409-overview-tabs a[href="#/dashboard"]').is_visible()
  assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+2")
 page.set_viewport_size({'width':1440,'height':1000})
 page.locator('.sv409-overview-tabs a[href="#/dashboard"]').click()
 page.wait_for_selector('.sv-nova-hero')
 assert page.locator('.sv409-overview-tabs a[aria-current]').get_attribute('href')=='#/dashboard'
 page.evaluate("location.hash='/proposals'");page.wait_for_selector('.v23-cards')
 overview=page.locator('#side details[data-navgroup="0"]')
 overview.locator('summary').click()
 page.wait_for_selector('.sv-nova-hero')
 assert page.locator('.sv409-overview-tabs a[aria-current]').get_attribute('href')=='#/dashboard'
 print('Overview: expand and collapse without navigation, explicit dashboard click, reports and mobile OK',flush=True)
 accept_native_dialog=lambda d:d.accept()
 page.on('dialog',accept_native_dialog)
 # V434: reference dashboard and independent powers route.
 page.evaluate("location.hash='/dashboard'")
 page.wait_for_selector('.sv434-chart')
 page.wait_for_selector('[data-sv434-chart] svg')
 page.locator('[data-sv434-period]').select_option('3')
 assert page.locator('[data-sv434-period-label]').inner_text()=='3 meses'
 assert page.locator('.sv434-funnel-step').count()==6
 assert page.locator('.sv435-funnel-bg path').count()==6
 assert page.locator('.sv435-period').count()==2
 assert page.locator('.sv435-stat-icon').count()==2
 for width in (1440,390):
  page.set_viewport_size({'width':width,'height':900})
  for header in page.locator('.sv434-chart>header,.sv434-funnel>header').all():
   assert header.evaluate("e=>{const a=e.querySelector('h3').getBoundingClientRect(),b=e.querySelector('.sv435-head-actions').getBoundingClientRect();return a.right<=b.left+1||a.bottom<=b.top+1}")
   assert header.evaluate('e=>e.scrollWidth<=e.clientWidth+2')
 page.set_viewport_size({'width':1440,'height':1000})
 page.locator('#side').evaluate("e=>document.documentElement.dataset.sidebarTheme='dark'")
 page.evaluate("document.documentElement.dataset.theme='dark'")
 assert page.locator('#side').is_visible() and page.locator('.topbar').is_visible()
 assert page.locator('#side').evaluate("e=>!getComputedStyle(e).backgroundImage.includes('rgb(71, 39, 106)')")
 page.evaluate("document.documentElement.dataset.theme='light'")

 assert page.locator('.sv434-recent').count()==2
 page.evaluate("location.hash='/adminops'")
 page.wait_for_selector('.sv-admin-summary')
 assert not page.locator('[data-sv433-admin-tab]').count()
 assert page.locator('.sv-admin-summary button').first.evaluate("e=>getComputedStyle(e).flexDirection==='row'")
 assert page.locator('.sv-admin-summary strong').first.inner_text()=='0'
 page.evaluate("location.hash='/powers'")
 page.wait_for_selector('.sv434-power-board')
 assert page.locator('.sv434-power-column').count()==3
 search=page.locator('[data-sv434-power-query]')
 search.focus()
 assert search.evaluate("e=>getComputedStyle(e).outlineStyle==='none'"), search.evaluate("e=>[getComputedStyle(e).outline,e.outerHTML]")
 assert search.locator('..').evaluate("e=>getComputedStyle(e).outlineStyle!=='none'")
 page.locator('[data-sv433-power=new]').click()
 page.wait_for_selector('#sv433-power-form')
 assert page.locator('.sv434-power-section').count()==4
 assert page.locator('[name=modelMode]').input_value()=='standard'
 assert page.locator('[data-power-intent=preview]').is_visible()
 assert page.get_by_role('heading', name='Procurações', exact=True).is_visible()
 assert page.locator('#sv433-power-form [name=cep]').count()==1
 assert page.locator('#sv433-power-form select[name=estado]').count()==1
 assert page.locator('#sv433-power-form [name=concessionaria],[name=unidade_consumidora]').count()==0
 page.locator('#sv433-power-form [name=cidade]').fill('Recife')
 page.locator('#sv433-power-form [name=cidade]').press('Tab')
 page.wait_for_function("document.querySelector('#sv433-power-form [name=estado]')?.value==='PE'")
 page.locator('[data-power-intent=save]').click()
 page.wait_for_selector('#sv433-power-form',state='detached')
 page.locator('.sv434-power-column').first.get_by_text('Procuração sem nome').wait_for()
 page.locator('[data-sv433-power=new]').click()
 page.wait_for_selector('#sv433-power-form')
 for field,value in {'nome':'Cliente de Teste','cpf':'52998224725','endereco':'Rua A, 100',
                     'cidade':'Recife','procurador':'Empresa de Teste','documento_procurador':'12345678000199'}.items():
  page.locator('#sv433-power-form [name='+field+']').fill(value)
 page.locator('#sv433-power-form [name=estado]').select_option('PE')
 page.locator('[data-power-intent=preview]').click()
 preview=page.locator('.sv-power-preview')
 preview.wait_for()
 assert preview.get_attribute('src').startswith('blob:')
 assert page.locator('[data-power-download]').evaluate("async e=>(await (await fetch(e.href)).text()).startsWith('%PDF-')")
 page.locator('#modal [data-act=close]').click()
 for width in (1440,390):
  page.set_viewport_size({'width':width,'height':900})
  assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+2"),width
 page.set_viewport_size({'width':1440,'height':1000})
 page.evaluate("location.hash='/solar-financing'")
 page.wait_for_selector('.sv434-metrics')
 assert not page.locator('[data-sv433-finance-settings]').count()
 page.evaluate("location.hash='/settings'")
 page.wait_for_selector('[data-sv434-power-config]')
 assert page.locator('[data-sv433-finance-settings]').count()==1
 page.locator('[data-sv433-finance-settings]').click()
 page.locator('#sv433-finance-settings-form .sv439-finance-timing').wait_for()
 assert page.locator('#sv433-finance-settings-form [name=greenColor]').is_visible()
 assert page.locator('#sv433-finance-settings-form [name=yellow]').is_visible()
 page.locator('#modal [data-act=close]').click()
 models=page.locator('.settings-grid section').filter(has=page.get_by_role('heading',name='Modelos e identidades',exact=True))
 for title in ('Identidade do CRM','Modelo e configuração de financiamento solar','Modelo de procurações','Identidade dos PDFs','Modelos de propostas'):
  assert models.get_by_text(title,exact=True).count()==1,title
 models.get_by_text('Modelos de propostas',exact=True).click()
 page.wait_for_selector('#v16-brand')
 assert page.locator('#v16-brand [name=pdfTitle]').is_visible()
 assert not page.locator('#v16-brand [name=displayName]').is_visible()
 page.evaluate("location.hash='/branding?pdf=1'")
 page.wait_for_selector('#v16-brand [name=displayName]')
 assert not page.locator('#v16-brand [name=pdfTitle]').is_visible()
 page.evaluate("location.hash='/solarcalc'")
 page.wait_for_selector('#v240-calc')
 calc=page.locator('#v240-calc')
 assert page.locator('.page-head a[href="#/proposals"]').is_visible()
 calc.locator('[name=consumption]').fill('500')
 assert calc.locator('[name=panels]').input_value()=='7'
 calc.locator('[name=consumption]').fill('800')
 assert calc.locator('[name=panels]').input_value()=='10'
 assert '800,0 kWh' in calc.locator('[data-v240-system]').inner_text()
 # The commercial reference is 80 kWh per panel even for a company configured with 550 Wp modules.
 for watts in (550, 620, 700):
  calc.locator('[name=moduleWatts]').evaluate('(el,w)=>{el.value=String(w);el.dispatchEvent(new Event("input",{bubbles:true}))}',watts)
  assert calc.locator('[name=panels]').input_value()=='10'
  assert '800,0 kWh' in calc.locator('[data-v240-system]').inner_text()
  assert f'{watts/100:.3f}'.replace('.',',')+' kWp' in calc.locator('[data-v240-system]').inner_text()
 calc.locator('[name=moduleWatts]').evaluate('(el)=>{el.value="620";el.dispatchEvent(new Event("input",{bubbles:true}))}')
 calc.locator('[name=consumption]').fill('500')
 for mode in ('consumption','panels','area'):
  calc.locator('[name=mode][value='+mode+']').check()
  assert calc.locator('[data-v240-system]').get_by_text('Área necessária',exact=True).count()==1
  assert calc.locator('[data-sv-area-section]').is_visible()
  assert calc.locator('[data-v240-finance] .sv-econ-graph').count()==1
  assert calc.locator('.v240-inputs [name=simTariff]').count()==1
  assert calc.locator('.v240-finance [name=simTariff]').count()==0
  assert calc.locator('[data-sv-inv-result]').get_by_text('Máximo estimado',exact=True).count()==1
 calc.locator('[name=mode][value=consumption]').check()
 calc.locator('[name=panels]').fill('10')
 assert '6,200 kWp' in calc.locator('[data-v240-system]').inner_text()
 calc.locator('.sv-inverter-section summary').click()
 calc.locator('.sv-inverter-specs summary').click()
 for key,value in {'dc':8,'mppts':2,'mpptMin':160,'mpptMax':480,'dcVoltage':600,'current':18,
                   'shortCurrent':21,'voc':52,'vmpLow':38,'vmpHigh':45,'imp':14,'isc':16}.items():
  calc.locator('[data-sv-spec='+key+']').fill(str(value))
 assert calc.locator('[data-sv-inverter-note]').inner_text().startswith('Quantidade dentro'),calc.locator('[data-sv-inverter-note]').inner_text()
 assert calc.locator('[data-sv-inv-result]').get_by_text('Máximo pelos limites informados',exact=True).count()==1
 calc.locator('[data-sv-spec=current]').fill('13')
 assert calc.locator('[data-sv-inverter-note]').inner_text().startswith('Quantidade fora')
 calc.locator('[data-sv-spec=current]').fill('')
 assert calc.locator('[data-sv-inverter-note]').inner_text().startswith('Estimativa')
 for path,selector in [('dashboard','.sv434-dashboard'),('powers','.sv434-power-board'),
                       ('settings','[data-model-settings]'),('solarcalc','#v240-calc'),
                       ('adminops','.sv-admin-summary'),('proposals','.sv432-proposal-tools')]:
  page.evaluate("(target)=>location.hash='/'+target",path)
  page.wait_for_selector(selector)
  for width,height in [(1920,1080),(1366,768),(1440,900),(1280,720),(768,1024),(390,844)]:
   page.set_viewport_size({'width':width,'height':height})
   assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+2"),(path,width)
  page.set_viewport_size({'width':1440,'height':1000})
  capture_themes(page,path)
 page.evaluate("location.hash='/powers'")
 page.locator('[data-sv433-power=new]').click()
 page.wait_for_selector('.sv-power-fields-scroll')
 for width,height in [(1366,768),(1280,720),(390,844)]:
  page.set_viewport_size({'width':width,'height':height})
  page.wait_for_function('h=>innerHeight===h',arg=height)
  # Chromium's dynamic viewport unit can settle after innerHeight changes.
  # Wait for the same geometry we assert below, never relax its bounds.
  page.wait_for_function("""h=>{const e=document.querySelector('.sv434-power-footer');if(!e)return false;const a=e.getBoundingClientRect(),b=e.previousElementSibling.getBoundingClientRect();return a.top>=b.bottom-1&&a.bottom<=h}""",arg=height)
  geometry=page.locator('.sv434-power-footer').evaluate(
   "e=>[e,e.previousElementSibling,e.parentElement,e.closest('.modal-body'),e.closest('.modal-box')].map(n=>{const r=n.getBoundingClientRect(),s=getComputedStyle(n);return {top:r.top,bottom:r.bottom,display:s.display,maxHeight:s.maxHeight,overflow:s.overflow,flex:s.flex}})"
  )
  assert geometry[0]['top']>=geometry[1]['bottom']-1 and geometry[0]['bottom']<=height,(width,geometry)
 page.set_viewport_size({'width':1440,'height':1000})
 capture_themes(page,'power-form')
 page.locator('#modal [data-act=close]').click()
 print('V434 independent powers, dashboard, central settings and responsive layout OK',flush=True)
 # Exercise the actual DOM event and API persistence, not merely the modal markup.
 with server.SessionLocal() as d:
  oid=d.query(server.Org).filter_by(slug='v16-browser').one().id
  supervisor=server.User(org_id=oid,name='Supervisor navegador',email='supervisor-browser@example.com',password=server.PH.hash('S3nhasupersegura2026!'),role='manager')
  seller=server.User(org_id=oid,name='Vendedor navegador',email='seller-browser@example.com',password=server.PH.hash('S3nhasupersegura2026!'),role='seller')
  d.add_all([supervisor,seller]);d.commit();mid,sid=supervisor.id,seller.id
 page.evaluate("location.hash='/team'")
 row=page.locator('tr:has-text("Vendedor navegador")')
 row.locator('[data-sv351-assign]').click()
 page.wait_for_selector('#sv351-assign-form')
 page.locator('#sv351-assign-form [name=supervisorId]').select_option(mid)
 page.locator('#sv351-assign-form [type=submit]').click()
 page.wait_for_selector('#sv351-assign-form',state='detached')
 page.wait_for_selector('tr:has-text("Vendedor navegador"):has-text("Supervisor navegador")')
 page.evaluate("location.hash='/dashboard'");page.wait_for_selector('.sv434-dashboard')
 page.evaluate("location.hash='/team'");page.wait_for_selector('tr:has-text("Vendedor navegador"):has-text("Supervisor navegador")')
 row.locator('[data-sv351-assign]').click();page.wait_for_selector('#sv351-assign-form')
 assert page.locator('#sv351-assign-form [name=supervisorId]').input_value()==mid
 page.locator('#sv351-assign-form [name=supervisorId]').select_option('')
 page.locator('#sv351-assign-form [type=submit]').click();page.wait_for_selector('#sv351-assign-form',state='detached')
 page.wait_for_selector('tr:has-text("Vendedor navegador"):has-text("Sem supervisor")')
 assert not errors,errors
 print('Supervisor assignment: actual click, save, reopen and unlink OK',flush=True)
 with server.SessionLocal() as d:
  d.add(server.Record(org_id=oid,kind='tasks',body=json.dumps({'title':'Pendência do navegador','due':server.business_day(),'assignedTo':'Vendedor navegador'})));d.commit()
 page.locator('.topbar .logged [data-act=notif]').click();page.wait_for_selector('.sv354-inbox');assert page.locator('.sv354-filters').is_visible();assert 'Toda a empresa' in page.locator('.sv354-inbox-head').text_content();page.wait_for_selector('.sv354-notice:has-text("Pendência do navegador")');assert '1 pendência' in page.locator('.topbar .logged [data-sv273-notif]').text_content()
 # Delay the actual read request so closing the dialog races with its completion.
 page.evaluate("""()=>{const original=window.fetch;window.__svReadRefreshed=false;window.fetch=(...args)=>{const url=String(args[0]?.url||args[0]);if(url==='/api/notifications/read'){return new Promise((resolve,reject)=>{window.__svReleaseRead=()=>original(...args).then(resolve,reject)})}if(url==='/api/notifications'&&window.__svReleaseRead){return original(...args).then(response=>{const json=response.json.bind(response);response.json=async()=>{const data=await json();if(data.items?.some(x=>x.title==='Pendência do navegador'&&x.read)){window.fetch=original;requestAnimationFrame(()=>requestAnimationFrame(()=>{window.__svReadRefreshed=true}))}return data};return response})}return original(...args)}}""")
 page.locator('.sv354-notice:has-text("Pendência do navegador") [data-sv354-read]').click()
 page.wait_for_function("typeof window.__svReleaseRead==='function'")
 page.locator('#modal [data-act=close]').click()
 page.evaluate("window.__svReleaseRead()")
 page.wait_for_function("window.__svReadRefreshed===true")
 assert '1 pendência' in page.locator('.topbar .logged [data-sv273-notif]').text_content()
 assert page.locator('.sv354-inbox').count()==0
 page.locator('.topbar .logged [data-act=notif]').click()
 page.wait_for_selector('.sv354-notice:not(.unread):has-text("Pendência do navegador")')
 assert '1 pendência' in page.locator('.topbar .logged [data-sv273-notif]').text_content()
 page.locator('#modal [data-act=close]').click()
 assert page.locator('.sv354-inbox').count()==0
 page.evaluate("location.hash='/settings'");page.wait_for_selector('.settings-grid');assert not page.get_by_text('Testar e ativar confetes',exact=False).count()
 assert page.locator('[data-act=set-accent]').count()==0
 assert page.locator('[data-v16=favorite],.v16-favlabel').count()==0
 page.locator('[data-act=set-theme][data-value=dark]').click()
 page.locator('[data-act=set-sidebar-theme][data-value=dark]').click()
 assert page.locator('html').get_attribute('data-theme')=='dark'
 assert page.locator('html').get_attribute('data-sidebar-theme')=='dark'
 dark_sidebar=page.locator('#side').evaluate("(el)=>getComputedStyle(el).backgroundColor")
 page.locator('[data-act=set-theme][data-value=light]').click()
 assert page.locator('html').get_attribute('data-theme')=='light'
 assert page.locator('html').get_attribute('data-sidebar-theme')=='light'
 assert page.locator('#side').evaluate("(el)=>getComputedStyle(el).backgroundColor")!=dark_sidebar
 page.evaluate("document.querySelector('#toast').className=''")
 page.locator('[data-act=set-sidebar-theme][data-value=light]').click()
 assert page.locator('[data-act=set-sidebar-theme][data-value=light]').get_attribute('aria-pressed')=='true'
 assert page.locator('[data-act=set-sidebar-theme][data-value=dark]').get_attribute('aria-pressed')=='false'
 assert page.locator('[data-act=set-sidebar-theme].is-active').count()==1
 assert page.locator('#toast.show.bad').count()==0
 assert page.locator('html').get_attribute('data-sidebar-theme')=='light'
 assert page.locator('#side').evaluate("(el)=>getComputedStyle(el).backgroundColor")!=dark_sidebar
 assert page.locator('#modal [data-act=close]').count()==0
 page.locator('[data-act=set-theme][data-value=dark]').click()
 assert page.locator('html').get_attribute('data-sidebar-theme')=='dark'
 page.locator('[data-act=set-sidebar-theme][data-value=dark]').click()
 assert page.locator('[data-act=set-sidebar-theme][data-value=dark]').get_attribute('aria-pressed')=='true'
 assert page.locator('[data-act=set-sidebar-theme][data-value=light]').get_attribute('aria-pressed')=='false'
 assert page.locator('[data-act=set-sidebar-theme].is-active').count()==1
 assert page.locator('#toast.show.bad').count()==0
 assert page.locator('#side').evaluate("(el)=>getComputedStyle(el).backgroundColor")==dark_sidebar
 assert page.locator('.settings-grid .sv-setting-actions').count()>0
 assert page.locator('.sv-side-art').count()==1
 assert page.locator('#side .sv-product-signature').count()==1
 assert page.locator('#side .sv-product-name').inner_text()=='SolarViewer'
 assert page.locator('#side .sv-product-crm').inner_text()=='CRM'
 assert page.locator('#side .sv412-energy-copy').count()==1
 assert page.locator('#side .sv-product-crm').evaluate('el=>parseFloat(getComputedStyle(el).fontSize)')>=11
 page.screenshot(path=str(root/'test-previews/sidebar-v412-default.png'))
 assert page.locator('#side .v16-navbox>summary .sv410-group-icon').count()==page.locator('#side .v16-navbox').count()
 assert page.locator('#side .v16-navbox').first.evaluate('el=>getComputedStyle(el).borderTopWidth')=='0px'
 assert page.locator('#side .v16-navbox>summary .sv410-group-label').first.inner_text()=='VISÃO GERAL'
 # Artwork must not introduce additional scrolling, even with every group open.
 for width,height in [(1440,1000),(1366,768),(1366,620)]:
  page.set_viewport_size({'width':width,'height':height})
  assert page.locator('#side .side-bottom,#side [data-act=logout]').count()==0
  assert page.locator('.logged.sv356-user b').inner_text().strip()
  page.locator('.sv-account-trigger').click()
  assert page.locator('#sv-account-menu [data-act=logout]').is_visible()
  page.keyboard.press('Escape')
  assert not page.locator('#sv-account-menu').is_visible()
  geometry=page.evaluate("""()=>{const side=document.querySelector('#side'),nav=side.querySelector('.side-scroll'),art=side.querySelector('.sv-side-art'),groups=[...nav.querySelectorAll('details')],previous=groups.map(g=>g.open);groups.forEach(g=>g.open=true);const overflow=()=>Math.max(0,nav.scrollHeight-nav.clientHeight);const before=overflow();const availableArt=art.getBoundingClientRect().height;art.style.setProperty('display','none','important');const without=overflow();art.style.removeProperty('display');groups.forEach((g,i)=>g.open=previous[i]);return {before,without,availableArt}}""")
  assert geometry['before']<=geometry['without']+1,geometry
  if geometry['before']>1:assert geometry['availableArt']<=1,geometry
 page.set_viewport_size({'width':1440,'height':1000})
 old_texture=page.locator('.layout').get_attribute('data-texture')
 page.locator('.layout').evaluate("(el)=>el.dataset.texture='grid'")
 grid_bg=page.locator('#side').evaluate("(el)=>({size:getComputedStyle(el).backgroundSize,repeat:getComputedStyle(el).backgroundRepeat,image:getComputedStyle(el).backgroundImage})")
 assert grid_bg['size']=='22px 22px',grid_bg
 assert grid_bg['repeat']=='repeat',grid_bg
 assert 'data:image/svg+xml' in grid_bg['image'],grid_bg
 for texture,size,kind in [('dots','12px 12px','data:image/svg+xml'),('lines','12px 12px','data:image/svg+xml')]:
  page.locator('.layout').evaluate("(el,value)=>el.dataset.texture=value",texture)
  actual=page.locator('#side').evaluate("(el)=>({size:getComputedStyle(el).backgroundSize,repeat:getComputedStyle(el).backgroundRepeat,image:getComputedStyle(el).backgroundImage})")
  assert actual['size']==size,(texture,actual['size'])
  assert actual['repeat']=='repeat',(texture,actual['repeat'])
  assert kind in actual['image'] and 'linear-gradient' not in actual['image'],texture
 for texture in ('noise','none'):
  page.locator('.layout').evaluate("(el,value)=>el.dataset.texture=value",texture)
  assert page.locator('#side').evaluate("el=>getComputedStyle(el).backgroundImage")=='none'
 page.locator('.layout').evaluate("(el,value)=>el.dataset.texture=value",old_texture)
 # V400: settings are reached from the account menu, not the sidebar.
 assert page.locator('#side [data-nav=settings]').count()==0
 page.evaluate("location.hash='/dashboard'");page.wait_for_selector('.sv434-dashboard')
 page.locator('.sv-account-trigger').click()
 settings_entry=page.locator('#sv-account-menu [data-sv-account-action=settings]')
 assert settings_entry.is_visible()
 settings_entry.click();page.wait_for_selector('.settings-grid')
 assert not page.locator('#sv-account-menu').is_visible()
 assert page.locator('.sv-management-compact').bounding_box()['height'] < 180
 page.locator('[data-v236=rules]').click();page.wait_for_selector('#v236-rules')
 assert not page.locator('#v236-rules [name=laborMode]').is_visible()
 page.locator('#v236-rules [data-sv433-price-choice=perPanel]').click()
 assert page.locator('#v236-rules [name=laborMode]').input_value()=='perPanel'
 assert not page.locator('#v236-rules [name=taxBase]').is_visible()
 page.locator('#v236-rules [data-sv433-price-choice=sale]').click()
 assert page.locator('#v236-rules [name=taxBase]').input_value()=='sale'
 assert page.locator('#v236-rules [data-sv433-price-choice=sale]').get_attribute('aria-pressed')=='true'
 capture_themes(page,'pricing-v439')
 assert page.locator('#v236-rules [name=laborSmallBelow]').is_visible()
 assert page.locator('#v236-rules [name=laborBelowRate]').is_visible()
 assert page.locator('#v236-rules [name=financeServicePct]').is_visible()
 assert page.locator('#v236-rules [name=laborSmallRate]').count()==0
 page.locator('#modal [data-act=close]').click()

 page.evaluate("location.hash='/proposals'");page.wait_for_selector('.v23-cards');assert not page.locator('[data-sv270-demo]').count()
 # Serve controlled proposal/activity responses through the existing test browser bridge.
 page.evaluate("""()=>{const original=window.fetch,now=new Date().toISOString();
 const quotes=['hot','warm','unseen'].map((kind,i)=>({id:'v439-test-'+i,clientName:'Cliente '+i,price:15000,cost:10000,kwp:6.2,created:now,status:'Enviada'}));
 const activity=quotes.map((q,i)=>({id:q.id,heat:['hot','warm','unseen'][i],views:i===2?0:2,lastView:i===2?null:now,deliveredAt:i===1?now:null,expires:new Date(Date.now()+864000000).toISOString()}));
 window.sv439OriginalFetch=original;window.fetch=(path,opts)=>{const p=String(path);const response=p.startsWith('/api/r/proposals?')?quotes:p==='/api/v23/proposal-activity'?activity:null;return response?Promise.resolve(new Response(JSON.stringify(response),{status:200,headers:{'Content-Type':'application/json'}})):original(path,opts)};
 }""")
 page.evaluate("location.hash='/dashboard'");page.wait_for_selector('.sv434-dashboard')
 page.evaluate("location.hash='/proposals'");page.wait_for_selector('[data-proposal-heat=hot] [data-id=v439-test-0]')
 heat=page.locator('.v23-cards').evaluate("""fixture=>{const cards=[...fixture.querySelectorAll('article')],heights=cards.map(e=>e.getBoundingClientRect().height),fire=fixture.querySelector('.sv270-fire'),warm=fixture.querySelector('.sv440-warm');const anchored=el=>el&&Math.abs(el.getBoundingClientRect().bottom-(el.closest('article').getBoundingClientRect().bottom-parseFloat(getComputedStyle(el.closest('article')).borderBottomWidth)))<=1;return {heights,fire:!!fire&&fire.getBoundingClientRect().height>=20,flames:fixture.querySelectorAll('.sv270-tongue').length,warm:!!warm&&warm.querySelectorAll('path').length>=3,anchored:anchored(fire)&&anchored(warm),icons:fixture.querySelectorAll('.sv439-heat-icon').length}}""")
 assert heat['fire'] and heat['flames']>0 and heat['warm'] and heat['anchored'] and heat['icons']==2,heat
 assert max(heat['heights'])-min(heat['heights'])<=2,heat
 page.wait_for_function("document.querySelector('[data-proposal-heat=hot]').classList.contains('sv440-weather-visible')")
 page.set_viewport_size({'width':390,'height':500})
 page.locator('[data-proposal-heat=warm]').scroll_into_view_if_needed()
 page.wait_for_function("document.querySelector('[data-proposal-heat=warm]').classList.contains('sv440-weather-visible')")
 assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+2")
 page.locator('[data-proposal-heat=unseen]').scroll_into_view_if_needed()
 page.wait_for_function("!document.querySelector('[data-proposal-heat=hot]').classList.contains('sv440-weather-visible')")
 assert page.locator('[data-proposal-heat=hot] .sv270-tongue-motion').first.evaluate("el=>getComputedStyle(el).animationPlayState")=='paused'
 page.set_viewport_size({'width':1440,'height':900})
 page.evaluate("window.scrollTo(0,0)")
 capture_themes(page,'weather-v440')
 page.evaluate("()=>{window.fetch=window.sv439OriginalFetch;delete window.sv439OriginalFetch}")
 page.evaluate("location.hash='/dashboard'");page.wait_for_selector('.sv434-dashboard')
 page.evaluate("location.hash='/proposals'");page.wait_for_selector('.v23-cards')

 for width,height in [(1440,900),(1366,768),(1024,768),(768,800),(390,844)]:
  page.set_viewport_size({'width':width,'height':height})
  assert page.locator('.module-summary-proposals .module-stat').count()==4
  # Resize observers can update the toolbar on the next frame. Require the
  # final geometry to fit, with diagnostics if it remains outside the viewport.
  try:page.wait_for_function("document.documentElement.scrollWidth<=innerWidth+2",timeout=4000)
  except Exception:
   print(page.evaluate("""()=>[...document.querySelectorAll('#app *')].filter(e=>e.getBoundingClientRect().right>innerWidth+2).slice(0,15).map(e=>({tag:e.tagName,cls:String(e.className).slice(0,160),right:e.getBoundingClientRect().right}))"""),flush=True)
   raise
  assert page.locator('.page-head [data-sv407-standalone]').count()==0
  assert page.locator('.page-head [data-sv-service-quote]').is_visible()
 page.locator('.page-head [data-sv-service-quote]').click();page.wait_for_selector('#sv-service-quote');assert page.locator('#sv-service-quote [name=name]').is_visible();assert page.locator('#sv-service-quote [name=phone]').is_visible();page.locator('#sv-service-quote [name=phone]').fill('(81) 99999-9999');assert not page.locator('#sv-service-quote [name=kwp]').count();assert page.locator('[data-sv422-service]').count()==9;page.locator('[data-sv422-service]').first.check();page.locator('[data-sv422-value] [data-qty]').fill('10');page.locator('[data-sv422-value] [data-price]').fill('100');assert '1.000,00' in page.locator('[data-service-quote-total]').inner_text();assert page.locator('.sv424-service-footer button[type=submit]').is_visible();assert page.locator('.sv422-service-modal').evaluate('el=>{const r=el.getBoundingClientRect();return r.top>=0&&r.bottom<=innerHeight+1}');page.locator('#modal .modal-head [data-act=close]').click()
 page.set_viewport_size({'width':1440,'height':1000})

 print('Personal pending indicator under user, read persistence and test controls removed OK',flush=True)

 # Regression: Fortlev handlers must share the CRM application scope.
 from unittest.mock import patch
 from fortlev_catalog import PartnerAPI
 def mock_login(self):
  self.token='browser-mock';self.city={'distribution_center':'cd'}
 def mock_pages(self,path,params=None):
  if path=='/manufacturer/':return [{'id':'maker-a','name':'Fabricante oficial teste'}]
  if path=='/component/all':return [{'id':'ft-browser-a','name':'Módulo Fortlev teste','manufacturer':'maker-a','image':{'key':'panel.png','path':'https://cdn.example.com/fortlev-panel.png'},'tech_data':{'stc':{'p_max':620}},'family':'module'}]
  return [{'id':'ft-browser-a','name':'Módulo Fortlev teste','code':'FT-A','family':'module','erp_infos':{'single_price':300,'available_to_reserve':40}},{'id':'ft-browser-b','name':'Inversor Fortlev teste','code':'FT-B','family':'inverter','erp_infos':[{'distribution_center':'cd','single_price':2500,'available_to_reserve':2,'is_active':True}]},{'id':'ft-browser-c','name':'Bateria Fortlev teste','code':'FT-C','family':'battery','erp_infos':{'single_price':4000,'available_to_reserve':1}},{'id':'ft-browser-d','name':'Parafuso Fortlev teste','code':'FT-D','family':'dependency','erp_infos':{'single_price':1,'available_to_reserve':999}},{'id':'ft-browser-e','name':'Estrutura Fortlev teste','code':'FT-E','family':'structure','erp_infos':{'single_price':50,'available_to_reserve':500}},{'id':'ft-browser-f','name':'BOMBA SOLAR SUBMERSA teste','code':'FT-F','family':'inverter','erp_infos':{'single_price':1000,'available_to_reserve':10}},{'id':'ft-browser-g','name':'BOARD PS2 MAIN BOARD','code':'FT-G','family':'inverter','erp_infos':{'single_price':200,'available_to_reserve':10}},{'id':'ft-browser-h','name':'Inversor sem preço teste','code':'FT-H','family':'inverter'},{'id':'ft-browser-i','name':'Inversor preço sem estoque teste','code':'FT-I','family':'inverter','erp_infos':{'single_price':5000}}]
 page.route('https://cdn.example.com/fortlev-panel.png',lambda r:r.fulfill(status=200,content_type='image/png',body=base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jK5sAAAAASUVORK5CYII=')))
 page.evaluate("location.hash='/marketplace'")
 page.wait_for_selector('.v17-product:has-text("Módulo teste 550 W")')
 assert page.locator('[data-ft=connect]').count()==0
 page.evaluate("location.hash='/settings'")
 page.wait_for_selector('[data-ft=connect]')
 page.locator('[data-ft=connect]').click()
 page.wait_for_selector('#ft-connect')
 with patch.object(PartnerAPI,'login',mock_login),patch.object(PartnerAPI,'pages',mock_pages):
  page.locator('#ft-connect [name=username]').fill('mock@example.com')
  page.locator('#ft-connect [name=password]').fill('browser-test-not-real')
  page.locator('#ft-connect [type=submit]').click()
  page.wait_for_selector('#ft-connect',state='detached')
  page.evaluate("location.hash='/marketplace'")
  page.wait_for_selector('.v17-product:has-text("Módulo Fortlev teste")')
  product=page.locator('.v17-product:has-text("Módulo Fortlev teste")')
  assert 'Fabricante oficial teste' in product.text_content()
  assert '620 W' in product.text_content() and '40 un. disponíveis' in product.text_content()
  assert '300,00' not in product.text_content()
  assert product.locator('img').get_attribute('src')=='https://cdn.example.com/fortlev-panel.png'
  assert page.locator('#ft-available').count()==0
  assert 'preço comercial' not in page.locator('.ft-catalog-banner').text_content()
  assert page.locator('.v17-product:has-text("BOMBA SOLAR SUBMERSA teste")').count()==0
  assert page.locator('.v17-product:has-text("BOARD PS2 MAIN BOARD")').count()==0
  assert page.locator('.v17-product:has-text("Inversor sem preço teste")').count()==1
  assert 'Estoque sob consulta' in page.locator('.v17-product:has-text("Inversor preço sem estoque teste")').text_content()
  assert page.locator('.v17-product:has-text("BOMBA SOLAR SUBMERSA teste")').count()==0
  assert page.locator('.v17-product:has-text("Bateria Fortlev teste")').count()==1
  assert page.locator('.v17-product:has-text("Parafuso Fortlev teste")').count()==0
  assert page.locator('.v17-product:has-text("Estrutura Fortlev teste")').count()==0
  assert page.locator('#ft-category option').all_text_contents()==['Todas','Módulo','Inversor','Bateria']
  page.locator('#ft-category').select_option(label='Bateria')
  assert page.locator('.v17-product h3').all_text_contents()==['Bateria Fortlev teste']
  page.locator('#ft-category').select_option('')
  page.locator('#ft-category').select_option(label='Módulo')
  assert page.locator('.v17-product:has-text("Inversor Fortlev teste")').count()==0
  page.locator('#ft-category').select_option('')

  page.locator('#v17-filter').select_option(label='Fortlev Solar')
  assert 'price' not in page.locator('#v17-sort option').evaluate_all('(els)=>els.map(e=>e.value)')
  page.locator('#v17-sort').select_option('name')
  assert page.locator('.v17-product h3').first.text_content()=='Módulo Fortlev teste'
  page.locator('#v17-sort').select_option('stock')
  assert page.locator('.v17-product h3').first.text_content()=='Módulo Fortlev teste'
  page.locator('[data-ft=refresh]').click()
  page.wait_for_selector('.v17-product:has-text("Inversor Fortlev teste")')
  page.evaluate("location.hash='/settings'");page.wait_for_selector('[data-sv-proposal-policy]')
  page.locator('[data-sv-proposal-policy]').click();page.wait_for_selector('[data-sv-brand-search]');page.locator('[data-sv-brand-search]').fill('FABRICANTE');page.wait_for_selector('[data-sv-brand-option="module::fabricante oficial teste"]');assert page.locator('[data-sv-region-add]').count()==0
  option=page.locator('[data-sv-brand-option="module::fabricante oficial teste"]')
  page.locator('[data-sv-brand-search]').fill('não existe')
  assert page.locator('[data-sv-brand-option]').count()==0
  page.locator('[data-sv-brand-search]').fill('FABRICANTE')
  option.click();assert option.get_attribute('aria-pressed')=='true'
  assert '1 bloqueio' in page.locator('[data-sv-brand-count]').text_content()
  page.locator('#sv-policy-form [type=submit]').click();page.wait_for_selector('#sv-policy-form',state='detached')
  page.locator('[data-sv-proposal-policy]').click();page.wait_for_selector('[data-sv-brand-remove="module::fabricante oficial teste"]')
  page.locator('[data-sv-brand-remove="module::fabricante oficial teste"]').click()
  assert '0 bloqueio' in page.locator('[data-sv-brand-count]').text_content()
  page.locator('#sv-policy-form [type=submit]').click();page.wait_for_selector('#sv-policy-form',state='detached')
  page.evaluate("location.hash='/marketplace'");page.wait_for_selector('.v17-product:has-text("Módulo Fortlev teste")')
  print('Searchable brand picker, selection and persistence OK',flush=True)
  def mock_candidates(self,*args,**kwargs):
   return [{"final_price":5000,"freight_value":100,"expiring_date":"2026-12-03","pv_kits":[{"power":5.58,"pv_kit_components":[{"component":{"id":"ft-browser-a","name":"Módulo Fortlev teste","family":"module","image":{"path":"https://cdn.example.com/fortlev-panel.png"}},"quantity":9},{"component":{"id":"ft-browser-b","name":"Inversor Fortlev teste","family":"inverter"},"quantity":1},{"component":{"id":"rail","name":"Trilho teste","family":"structure"},"quantity":2}]}]}]
  with patch.object(PartnerAPI,'candidates',mock_candidates):
   page.evaluate("location.hash='/kits'")
   page.wait_for_selector('#ft-kit-search')
   assert page.locator('#ft-kit-filter').evaluate("e=>e.clientHeight>=36 && parseFloat(getComputedStyle(e).borderTopLeftRadius)>=8")
   page.locator('#ft-kit-search [name=kwp]').fill('5.5')
   page.locator('#ft-kit-search [type=submit]').click()
   page.wait_for_selector('.ft-kit-card')
   assert page.locator('.ft-kit-card').count()==1
   assert '5.000,00' in page.locator('.ft-kit-card').text_content()
   assert '9 módulos' in page.locator('.ft-kit-card').text_content()
   assert 'Melhor preço' in page.locator('.ft-kit-card').text_content()
   assert page.locator('.ft-kit-card img').get_attribute('src')=='https://cdn.example.com/fortlev-panel.png'
   page.locator('[data-ft-kit-detail]').click()
   page.wait_for_selector('.ft-kit-component-list:has-text("Trilho teste")')
   page.locator('#modal [data-act=close]').click()
   page.locator('[data-ft-kit-select]').click()
   page.wait_for_selector('.ft-kit-selected')
   page.locator('#modal [data-act=close]').click()
   page.locator('#ft-kit-filter').fill('não existe')
   assert page.locator('.ft-kit-card').count()==0
   page.locator('#ft-kit-filter').fill('')
   assert page.locator('.ft-kit-card').count()==1
   assert page.locator('#ft-standalone-sort').input_value()=='price'
   page.locator('#ft-kit-search [name=sizingMode]').select_option('kwh')
   page.locator('#ft-kit-search [name=consumption]').fill('350')
   assert page.locator('#ft-kit-search [name=kwp]').is_editable();assert float(page.locator('#ft-kit-search [name=kwp]').input_value())>0
   page.locator('#ft-kit-search [type=submit]').click()
   page.wait_for_selector('.ft-kit-card')

  page.evaluate("location.hash='/settings'")
  page.wait_for_selector('[data-ft=connect]')
  page.locator('[data-ft=connect]').click()
  page.wait_for_selector('[data-ft=disconnect]')
  page.locator('[data-ft=disconnect]').click()
  confirmation=page.get_by_role('dialog',name='Confirmar ação')
  assert 'Desconectar a Fortlev' in confirmation.inner_text()
  confirmation.get_by_role('button',name='Cancelar').click()
  assert page.locator('[data-ft=disconnect]').is_visible()
  page.locator('[data-ft=disconnect]').click()
  confirmation.get_by_role('button',name='Confirmar',exact=True).click()
  page.wait_for_selector('#ft-connect',state='detached')
  page.evaluate("location.hash='/marketplace'")
  page.wait_for_selector('#v17-filter')
  page.locator('#v17-filter').select_option('')
  page.wait_for_selector('.v17-product:has-text("Módulo teste 550 W")')
 assert not any('is not defined' in e for e in errors),errors
 print('Fortlev catalog, connection, filters, refresh and disconnect OK',flush=True)

 # V900: prospecção no mapa. Os mapas públicos ficam fora do teste; o cadastro, a rota e a visita passam pelo servidor de verdade.
 for host in ('**://*.openstreetmap.org/**','**://photon.komoot.io/**','**://overpass.private.coffee/**','**://ovp.dresel.systems/**'):page.route(host,lambda r:r.abort())
 page.evaluate("location.hash='/prospecting'");page.wait_for_selector('#gx[data-r=prospecting] #gx-where')
 page.locator('#gx [data-gx=new]').first.click();page.wait_for_selector('#gx-place')
 page.locator('#gx-place [name=name]').fill('Academia teste');page.locator('#gx-place [name=phone]').fill('81985514873')
 page.locator('#gx-place [name=address]').fill('Rua do Teste, 10');page.locator('#gx-place [name=city]').fill('Paulista');page.locator('#gx-place [name=uf]').fill('PE')
 page.locator('#gx-place [type=submit]').click();page.wait_for_selector('#gx-place',state='detached');page.wait_for_selector('[data-gx-stop]:has-text("Academia teste")')
 page.locator('#gx [data-gx=result]').first.click();page.wait_for_selector('#gx-result')
 page.locator('#gx-result label:has([value=interessado])').click();page.locator('#gx-result [name=note]').fill('Solicitou diagnóstico');page.locator('#gx-result [type=submit]').click()
 page.locator('#modal [data-gx=lead]').click();page.wait_for_selector('#modal:has-text("Academia teste") [data-v23=contact]');page.locator('#modal [data-act=close]').first.click();page.wait_for_selector('#modal .overlay',state='detached')
 with server.SessionLocal() as d:
  oid=d.query(server.Org).filter_by(slug='v16-browser').one().id
  assert any('Academia teste' in r.body and 'Solicitou diagn' in json.dumps(json.loads(r.body),ensure_ascii=False) for r in d.query(server.Record).filter_by(org_id=oid,kind='leads'))
 page.evaluate("location.hash='/api-center'");page.wait_for_selector('.svp-usage');assert not any('staged is not defined' in e for e in errors)
 print('Prospecting map: place, route, visit result and conversion to lead OK',flush=True)
 page.evaluate("location.hash='/leads'");page.wait_for_selector('[data-v22-page=next]');assert page.locator('.v23-card').count()==100
 assert page.locator('[data-sv-dec-agenda]').count()==0
 assert page.locator('.sv-lead-command a[href="#/calendar?from=leads"]').count()==1
 page.locator('.sv-lead-command a[href="#/calendar?from=leads"]').click();page.wait_for_selector('.sv-calendar-panel');assert page.locator('.head-actions [data-act=new]').count()==0;assert page.locator('.head-actions [data-v23=appointment]').count()==1;page.locator('.page-head a[href="#/leads"]').click();page.wait_for_selector('.sv-lead-command')
 page.locator('.sv-map-launch').click();page.wait_for_selector('.v234-map-view');
 assert page.locator('#modal .sv434-map-search .br-date-text').count()==2
 assert page.locator('#modal .sv434-map-search .br-date-text').first.evaluate("e=>e.clientHeight>=36 && parseFloat(getComputedStyle(e).borderTopLeftRadius)>=8")
 page.locator('#modal .sv434-map-search .br-date-text').first.fill('12122026')
 assert page.locator('#modal [data-sv433-map-start]').input_value()=='2026-12-12'
 page.locator('[data-map-offline]').click();page.locator('#modal [data-act=close]').click()
 page.locator('.topbar [data-act=quick-search]').click();page.locator('#global-query').fill('Proposta');page.wait_for_selector('[data-sv417-search-nav][href="#/proposals"]');page.locator('#global-query').fill('Cliente antigo V22');page.wait_for_selector('.global-result[data-kind=leads]');assert page.locator('.global-result[data-kind=leads]').count()==1;page.locator('.global-result[data-kind=leads]').click();page.wait_for_selector('[data-sv417-back-search]');assert 'Registros vinculados' in page.locator('#modal').inner_text();page.locator('[data-sv417-back-search]').click();page.wait_for_selector('#global-query');assert page.locator('#global-query').input_value()=='Cliente antigo V22';page.locator('#modal [data-act=close]').click()
 page.locator('#table-search').fill('antigo V22');page.wait_for_function("document.querySelector('.v23-card-open')?.textContent.includes('Cliente antigo V22') && document.querySelectorAll('.v23-card').length===1")
 page.locator('[data-v23=profile]').click();page.locator('#modal [data-v23=contact]').click();page.locator('#v23-contact [name=situation]').fill('Cliente pediu retorno');page.locator('#v23-contact button').click();page.wait_for_selector('.v23-card-open:has-text("Cliente pediu retorno")');page.wait_for_selector('#modal .overlay',state='detached');assert page.locator('.v23-ring b').text_content()=='0';page.screenshot(path=str(root/'test-previews'/'v23_leads.png'))
 page.locator('[data-v23=profile]').click();page.locator('#modal [data-v23=lost]').click();page.locator('#v23-lost [name=reason]').select_option('Concorrência');page.locator('#v23-lost button').click();page.wait_for_selector('#modal .overlay',state='detached');page.wait_for_selector('[data-board-drop=lost] .v23-card:has-text("Concorrência")');print('Lead contact and loss OK',flush=True)
 page.evaluate("location.hash='/transactions'");page.wait_for_selector('#fn-lanes');page.locator('.fn-lane.in [data-fin=new]').click();page.wait_for_selector('#modal .fn-form [name=amount]')
 page.locator('#modal .fn-form [name=client]').fill('Cliente da conta');page.locator('#modal .fn-form [name=name]').fill('Conta de teste');page.locator('#modal .fn-form [name=amount]').fill('1200,00');page.locator('#modal .fn-form [type=submit]').click()
 page.wait_for_selector('.fn-lane.in [data-id]:has-text("Conta de teste")');page.screenshot(path=str(root/'test-previews'/'v23_finance.png'))
 page.locator('.fn-lane.in').locator('[data-fin=settle]').first.click();page.wait_for_function("!document.querySelector('.fn-lane.in')?.textContent.includes('Conta de teste')")
 page.evaluate("location.hash='/transactions?ver=caixa'");page.wait_for_selector('.fn-mv:has-text("Conta de teste")');assert '1.200,00' in page.locator('.fn-mv:has-text("Conta de teste")').inner_text()
 for target in ('commissions','financings','tasks','goals','plants','maintenance','assistant','campaigns','support'):
  page.evaluate("p=>location.hash='/'+p",target);page.wait_for_function("p=>document.querySelector('.layout')?.dataset.page===p&&!!document.querySelector('.content h1')",arg=target);assert not errors,(target,errors)
 print('Finance new, settle and cash book; after-sales and growth pages OK',flush=True)
 def mock_six_candidates(self,*args,**kwargs):
  import copy
  base=mock_candidates(self,*args,**kwargs)[0]
  choices=[]
  for i in range(8):
   kit=copy.deepcopy(base);kit['final_price']+=i*100
   component=kit['pv_kits'][0]['pv_kit_components'][1]['component']
   component['id']='inv-v402-'+str(i+1)
   # Distinct real nominal powers, rather than indistinguishable unknown-power mocks.
   nominal=4000+i*200
   component['name']='Inversor Fortlev teste '+str(nominal/1000)+' kW'
   component['tech_data']={'output':{'nominal_power':nominal,'ac_phases':[1],'ac_nominal_voltages':[220]}}
   if i==7:
    module=kit['pv_kits'][0]['pv_kit_components'][0]['component']
    module['id']='module-v402-650'
    module['name']='Painel teste 650 Wp'
    module['tech_data']={'stc':{'p_max':650}}
    kit['pv_kits'][0]['power']=5.85
   choices.append(kit)
  return choices
 def mock_v426_pages(self,path,params=None):
  if path=="/surface/":return [{"id":"roof","name":"Fibrocimento Madeira 200 mm","is_active":True}]
  if path=="/brazilian-city/":return [{"id":"recife","name":"Recife","state_abbreviation":"PE","distribution_center":"cd"}]
  if path=="/component/":
   def product(id,name,family,price,tech=None):return {"id":id,"name":name,"family":family,"tech_data":tech or {},"erp_infos":[{"distribution_center":"cd","single_price":price,"available_to_reserve":100,"is_active":True}]}
   return [product("ft-browser-a","Módulo Fortlev teste","module",300,{"stc":{"p_max":620}}),product("rail","Trilho teste","structure",50),product("inv-v426-6","Inversor maior 6 kW","inverter",1800,{"output":{"nominal_power":6000,"ac_phases":[1],"ac_nominal_voltages":[220]}})]+[product("inv-v402-"+str(i+1),"Inversor Fortlev teste "+str((4000+i*200)/1000)+" kW","inverter",1500+i*100,{"output":{"nominal_power":4000+i*200,"ac_phases":[1],"ac_nominal_voltages":[220]}}) for i in range(8)]
  return []
 with patch.object(PartnerAPI,'login',mock_login),patch.object(PartnerAPI,'pages',mock_v426_pages),patch.object(PartnerAPI,'candidates',mock_six_candidates):
  with server.SessionLocal() as d:
   u=d.query(server.User).filter_by(email='test@example.com').one()
   for key,value in [('fortlev_username','mock@example.com'),('fortlev_password','browser-test-not-real')]:
    d.add(server.SecretSetting(org_id=u.org_id,key=key,encrypted_value=server.FERNET.encrypt(value.encode()).decode()))
   d.commit()
  page.evaluate("location.hash='/proposals'");page.wait_for_selector('[data-v18=new-quote]');page.locator('[data-v18=new-quote]').click();page.wait_for_selector('#v17-quote');page.locator('#v17-quote [name=quickName]').fill('Cliente comum 001');page.locator('[data-sv-client-id]').first.click();page.wait_for_function("document.querySelector('#v17-quote [name=deliveryCity]').value==='Recife - PE'");assert page.locator('#side [data-sv424-overview]').get_attribute('aria-current')=='false';assert page.locator('#v17-quote [name=sellerName]').get_attribute('type')=='hidden';assert page.locator('[data-sv-area-width]').count()==0;assert page.locator('#v17-quote [name=sizingMode]').input_value()=='kwh';page.locator('#v17-quote [name=consumption]').fill('1000');assert abs(float(page.locator('#v17-quote [name=kwp]').input_value())-8.06)<1e-6;assert '13 placas' in page.locator('#v236-size').inner_text();page.locator('#v17-quote [name=consumption]').fill('960');assert abs(float(page.locator('#v17-quote [name=kwp]').input_value())-7.44)<1e-6;page.locator('#v17-quote [name=consumption]').fill('500');assert abs(float(page.locator('#v17-quote [name=kwp]').input_value())-4.34)<1e-6;page.locator('#v17-quote [name=sizingMode]').select_option('kwp');page.locator('#v17-quote [name=kwp]').fill('4');assert not page.locator('#v17-quote [name=consumption]').is_visible();assert page.locator('#v17-quote [name=sizingMode]').input_value()=='kwp';page.locator('[data-sv-grid-city]').fill('Bonito');page.wait_for_selector('[data-sv-grid-uf-label]:not([hidden])');assert set(page.locator('[data-sv-grid-uf] option').all_text_contents())=={'Selecione','PE','MS'};page.locator('[data-sv-grid-uf]').select_option('PE');page.wait_for_selector('[data-sv-grid-reference]:has-text("Bonito - PE")');page.locator('[data-sv-grid-city]').fill('Recife');page.wait_for_selector('[data-sv-grid-reference]:has-text("Neoenergia Pernambuco")');assert page.locator('[data-sv-grid-uf]').input_value()=='PE';assert not page.locator('[data-sv-grid-uf-label]').is_visible();assert page.locator('#v17-quote [name=deliveryCity]').input_value()=='Recife - PE';assert page.locator('[data-sv-grid-manual-label]').evaluate("el=>{const a=el.querySelector('input').getBoundingClientRect(),b=el.querySelector('span').getBoundingClientRect();return a.width<=40&&a.height<=24&&a.right<=b.left&&a.top<b.bottom&&a.bottom>b.top}");assert page.locator('#v17-quote [name=phases] option').all_text_contents()==['Selecione','Monofásico 220 V','Trifásico 220/380 V'];page.locator('#v17-quote [name=phases]').select_option('Monofásico 220 V');assert page.locator('#v17-quote [name=fortlevSurface] option').all_text_contents()==['Selecione','Fibrocimento - madeira','Fibrocimento - metal','Laje','Solo','Telhado metálico'];page.locator('#v17-quote [name=fortlevSurface]').select_option('group:fibro-madeira');page.evaluate("""()=>{const original=window.fetch;window.sv441Fetch=original;window.fetch=(path,opts)=>String(path)==='/api/fortlev/kits'?new Promise((resolve,reject)=>{window.sv441Release=()=>original(path,opts).then(resolve,reject)}):original(path,opts)}""");page.locator('[data-v18=quote-next]').click();page.wait_for_selector('#v17-quote[data-step="1"]');assert page.locator('[data-v237-catalog]').count()==0;page.locator('.sv441-kit-loading').wait_for();assert page.locator('.sv441-kit-loading .sv441-kit-brand').is_visible();assert page.locator('.sv441-solar-orbit svg').is_visible();assert page.locator('[data-v21-kits]').get_attribute('aria-busy')=='true';page.wait_for_function("typeof window.sv441Release==='function'");page.evaluate("()=>{window.fetch=window.sv441Fetch;window.sv441Release();delete window.sv441Fetch;delete window.sv441Release}");page.wait_for_selector('.ft-kit-card');assert page.locator('.sv441-kit-loading').count()==0;assert page.locator('[data-v21-kits]').get_attribute('aria-busy') is None;assert not page.locator('#v236-total').is_visible();assert page.locator('[data-sv400-filter=inverterPower]').is_visible();assert page.locator('[data-sv417-manual]').count()==1;assert page.locator('#v17-quote .ft-kit-card').count()==6;assert 'Exibindo 6 de 8 kits' in page.locator('.sv399-compare-head').inner_text();assert page.locator('#v17-quote .ft-kit-card:has-text("650 Wp")').count()==1;page.locator('[data-sv400-filter=power]').select_option('650');assert page.locator('#v17-quote .ft-kit-card').count()==1;assert 'Exibindo 1 de 1 kit' in page.locator('.sv399-compare-head').inner_text();page.locator('[data-sv400-filter=power]').select_option('');assert page.locator('#v17-quote .ft-kit-card').count()==6;assert page.locator('#v17-quote [data-ft-kit-detail]').count()==0;assert page.locator('#v17-quote .ft-kit-card .sv399-kit-pair').count()==6;assert page.locator('#v17-quote .ft-kit-card .ft-kit-image').count()==12;assert page.locator('#v17-quote .ft-kit-image').first.bounding_box()['height']>=100;page.locator('#v17-quote [data-ft-quote-open]').first.click();page.wait_for_selector('.ft-focus-head:has-text("Kit selecionado")');assert page.locator('#v17-quote .ft-kit-card').count()==6;assert page.locator('#v17-quote .ft-kit-card.ft-kit-selected').count()==1;assert 'Preço de venda do projeto' in page.locator('#v17-quote .ft-kit-card').first.inner_text();assert 'Custo do kit' not in page.locator('#v17-quote .ft-kit-card').first.inner_text();page.locator('.ft-quote-focus details summary').click();page.wait_for_selector('.ft-quote-focus .ft-kit-component-list:has-text("Trilho teste")');page.locator('[data-ft-quote-back]').first.click();page.wait_for_selector('#v17-quote .ft-kit-card');assert page.locator('#v17-quote .ft-kit-card').count()==6;page.locator('#v17-quote [data-ft-quote-open]').first.press('Enter');page.wait_for_selector('.ft-focus-head:has-text("Kit selecionado")');assert page.locator('.ft-focus-head').get_by_text('Kit selecionado',exact=True).is_visible();assert page.locator('.sv399-kit-pair-large .sv399-kit-component').count()==2
  page.locator('.ft-quote-focus [data-sv424-edit]').click()
  page.wait_for_selector('[data-sv425-rows] .sv425-line')
  drawer=page.locator('dialog.sv427-drawer[open]');assert drawer.is_visible()
  assert drawer.evaluate("e=>{const r=e.getBoundingClientRect();return Math.abs(r.right-innerWidth)<3&&r.top>=-2&&r.bottom<=innerHeight+2}")
  assert drawer.locator('.sv427-footer [data-sv425-apply]').is_visible()
  page.wait_for_function("document.querySelector('[data-sv427-catalog-status]').textContent.includes('Catálogo regional carregado')")
  assert drawer.locator('.sv427-photo').count()>=3
  assert page.locator('#v17-quote .sv428-info').count()==1
  assert page.locator('#v17-quote .ft-kits').evaluate("el=>Boolean(el.compareDocumentPosition(document.querySelector('#v17-quote .sv419-manual'))&Node.DOCUMENT_POSITION_FOLLOWING)")
  assert drawer.locator('[data-sv425-freight]').count()==0
  assert drawer.locator('[data-sv425-status]').evaluate("el=>el.closest('.sv427-footer')!==null")
  mod=page.locator('.sv425-line:has-text("Módulo Fortlev teste")');assert mod.locator('[data-sv425-qty]').input_value()=='9'
  mod.locator('[data-sv425-qty]').fill('8')
  assert mod.locator('[data-sv425-price]').input_value()=='300'
  mod.locator('[data-sv425-price]').fill('280')
  page.locator('.sv425-line:has-text("Inversor Fortlev teste") [data-sv426-swap]').click()
  page.locator('[data-sv425-search]').fill('6 kW')
  page.locator('[data-sv425-product]').select_option('inv-v426-6')
  page.locator('[data-sv425-add]').click()
  assert mod.locator('[data-sv425-qty]').input_value()=='8'
  assert page.locator('.sv425-line:has-text("Inversor maior 6 kW") [data-sv425-qty]').input_value()=='1'
  assert '8 placas' in page.locator('[data-sv425-total]').inner_text()
  page.locator('[data-sv425-apply]').click()
  page.wait_for_selector('#v17-cart:has-text("8 módulos")')
  assert 'Inversor maior 6 kW' in page.locator('#v17-cart').inner_text()
  assert '4.240,00' in page.locator('#v17-cart').inner_text()
  assert not page.locator('dialog.sv427-drawer[open]').count()
  page.locator('[data-sv425-start]').click()
  page.wait_for_selector('dialog.sv427-drawer[open]')
  page.wait_for_function("document.querySelector('[data-sv427-catalog-status]').textContent.includes('Catálogo regional carregado')")
  assert page.locator('[data-sv425-rows] .sv425-line').count()==0
  page.keyboard.press('Escape')
  assert page.locator('#v17-quote').is_visible() and not page.locator('dialog.sv427-drawer[open]').count()
  assert '8 módulos' in page.locator('#v17-cart').inner_text()
  # Independent free-entry kit: names include nominal wattage; no catalog fetch.
  page.locator('[data-sv429-external]').click()
  page.wait_for_selector('dialog.sv427-drawer[open]')
  page.locator('[data-sv429-name]').fill('Painel próprio 620 Wp')
  page.locator('[data-sv429-qty]').fill('2')
  page.locator('[data-sv429-price]').fill('320')
  page.locator('[data-sv429-add]').click()
  page.locator('[data-sv429-kind]').select_option('Inversor')
  page.locator('[data-sv429-name]').fill('Inversor próprio 5 kW')
  page.locator('[data-sv429-qty]').fill('1')
  page.locator('[data-sv429-price]').fill('1400')
  page.locator('[data-sv429-add]').click()
  assert '2 placas' in page.locator('[data-sv425-total]').inner_text()
  assert 'aviso informativo' in page.locator('[data-sv425-warning]').inner_text()
  page.locator('[data-sv425-apply]').click()
  page.wait_for_selector('#v17-cart:has-text("Inversor próprio 5 kW")')
  assert '2.040,00' in page.locator('#v17-cart').inner_text()
  page.locator('[data-v18=quote-next]').click();page.wait_for_selector('#v17-quote[data-step="2"]')
  page.locator('[data-v18=quote-back]').click();page.wait_for_selector('#v17-quote[data-step="1"]')
  assert not page.locator('dialog.sv427-drawer[open]').count()
  # Keep the existing official kit flow and its assertions independent of this custom-kit test.
  page.locator('#v17-quote [data-v21=kits]').click();page.wait_for_selector('.ft-kit-card')
  page.locator('#v17-quote [data-ft-quote-open]').first.click();page.wait_for_selector('.ft-focus-head:has-text("Kit selecionado")')
  page.locator('[data-v18=quote-next]').click();page.wait_for_selector('#v17-quote[data-step="2"]')
  summary=page.locator('[data-sv400-client-summary]')
  assert summary.is_visible()
  assert summary.locator('small').all_text_contents()==['Cliente','Consumo','Potência','Município']
  assert summary.evaluate(r"""el => {
   const luminance = color => color.match(/\d+(?:\.\d+)?/g).slice(0,3)
     .map(Number).map(c => c/255).map(c => c <= .04045 ? c/12.92 : ((c+.055)/1.055)**2.4)
     .reduce((sum,c,i) => sum + c*[.2126,.7152,.0722][i],0);
   const bg = luminance(getComputedStyle(el).backgroundColor);
   return [...el.querySelectorAll('small,strong')].every(node => {
    const style = getComputedStyle(node), fg = luminance(style.color);
    return Number(style.opacity) === 1 && (Math.max(bg,fg)+.05)/(Math.min(bg,fg)+.05) >= 4.5;
   });
  }""")
  fin=page.locator('#v17-quote #v17-total');assert fin.is_visible()
  assert page.locator('#v17-quote #v17-cost').is_visible()
  assert not page.locator('#v17-quote [data-sv-qfin-preview]').is_visible()
  original=fin.inner_text()
  page.locator('#v17-quote [name=discountPct]').fill('1');assert fin.inner_text()!=original
  assert page.locator('#v17-quote [name=fortlevReference]').count()==0
  page.locator('#v17-quote [name=discountPct]').fill('0');assert fin.inner_text()==original
  assert 'finance' in page.locator('#v17-quote [name=pricingMode] option').evaluate_all('(els)=>els.map(e=>e.value)')
  page.locator('[data-sv400-mode=finance]').click()
  assert page.locator('#v17-quote [name=pricingMode]').input_value()=='finance'
  assert fin.inner_text()==original
  assert not page.locator('#v17-quote [name=bankRate]').is_visible()
  assert page.locator('[data-sv400-mode=finance]').get_attribute('aria-pressed')=='true'
  page.locator('[data-sv400-mode=card]').click()
  page.locator('#v17-quote [name=cardBrand]').select_option('Visa')
  page.locator('#v17-quote [name=cardMonths]').select_option('1')
  first_card_total=fin.inner_text()
  page.locator('#v17-quote [name=cardMonths]').select_option('12')
  assert fin.inner_text()!=first_card_total
  assert not page.locator('#v17-quote [data-sv-card-result]').is_visible()
  page.locator('[data-sv400-mode=cash]').click()
  assert fin.inner_text()==original
  assert page.locator('#v17-quote [name=pricingMode]').input_value()=='cash'
  assert not page.locator('#v17-quote [name=bankRate]').is_visible()
  page.set_viewport_size({'width':390,'height':850});assert fin.is_visible()
  assert fin.evaluate('e=>e.scrollWidth<=e.clientWidth+2'),fin.bounding_box()
  page.screenshot(path=str(root/'test-previews'/'proposal_financial_mobile.png'))
  page.set_viewport_size({'width':1440,'height':1000})
  page.locator('#v17-quote [type=submit]').click();page.wait_for_selector('#modal [data-v21=revise]');assert page.locator('#modal [data-sv-qfin]').is_visible();assert 'Valores registrados' in page.locator('#modal [data-sv-qfin]').inner_text();page.locator('[data-sv299-action=share]').click();page.wait_for_selector('[data-sv299-url]');assert '/proposta/' in page.locator('[data-sv299-url]').input_value() and page.locator('[data-sv299-url]').input_value().endswith('.pdf');page.screenshot(path=str(root/'test-previews'/'v23_proposals.png'));dialogs=[];page.on('dialog',lambda d:dialogs.append(d.message));page.locator('#modal [data-v23=sold]').click();page.wait_for_selector('#modal .overlay',state='detached');assert not dialogs,dialogs;page.wait_for_function("document.body.textContent.includes('Vendida') || document.body.textContent.includes('Aprovada')");print('Proposal wizard, link and sale OK',flush=True)
 # Estudo solar uses the vendored map library even without a tile provider.
 page.add_style_tag(path=str(root/'static/vendor/leaflet/leaflet.css'))
 page.add_script_tag(path=str(root/'static/vendor/leaflet/leaflet.js'))
 page.evaluate('''items=>{
  window.studyFetch=window.fetch
  window.fetch=async(path,opts)=>{
   if(path==='/api/fortlev/status')return Response.json({configured:true})
   if(path==='/api/fortlev/catalog')return Response.json(items)
   return window.studyFetch(path,opts)
  }
 }''',[
  dict(id='ft-abc',externalId='abc',source='fortlev',kind='Módulo',name='FV 620 teste',power=620,studySpecs=dict(voc=51,width=1.134,height=2.382)),
  dict(id='ft-xyz',externalId='xyz',source='fortlev',kind='Inversor',name='INV 10 teste',power=10000,maxPvPower=12000)])
 page.evaluate("location.hash='/solarstudy'")
 page.locator('#ss-content input[type=search]').fill('Cliente comum 055')
 page.locator('#ss-clients a').filter(has_text='Cliente comum 055').first.click()
 page.wait_for_selector('#ss-map.leaflet-container')
 study_hash=page.evaluate("location.hash")
 assert page.locator('#sv-study .ss-steps button').count()==6
 page.locator('#ss-modules').select_option('ft:abc')
 page.locator('#ss-inverters').select_option('ft:xyz')
 assert page.locator('[data-spec=voc]').input_value()=='51'
 assert page.locator('[data-spec=ac]').input_value()=='10'
 assert page.locator('[data-spec=dc]').input_value()=='12'
 page.evaluate('window.fetch=window.studyFetch;void 0')
 page.locator('#sv-study .ss-photo summary').click()
 page.locator('#ss-file').set_input_files({'name':'telhado.png','mimeType':'image/png','buffer':(root/'static/favicon-purple.png').read_bytes()})
 page.locator('#sv-study [data-do=photo]').click()
 page.wait_for_selector('#ss-map .leaflet-image-layer')
 page.locator('#sv-study [data-do=move]').click()
 assert page.locator('#sv-study [data-do=move]').get_attribute('aria-pressed')=='true'
 page.locator('#sv-study [data-do=move]').click()
 page.locator('#sv-study [data-do=rectangle]').click()
 assert '14 de 14' in page.locator('#ss-output').inner_text()
 page.locator('.sd-view summary').click()
 page.wait_for_selector('.sd-view canvas')
 assert 'Verificação pendente' in page.locator('#sd-audit').inner_text()
 page.locator('#sv-study [data-field=consumption]').fill('650')
 page.locator('[data-solar=size]').click()
 assert '11 de 14' in page.locator('#ss-output').inner_text()
 page.locator('[data-solar=all]').click()
 assert not page.locator('[data-spec=voc]').is_visible()
 page.locator('#sv-study .ss-steps button').nth(3).click()
 page.wait_for_selector('[data-spec=voc]')
 page.locator('#sv-study summary').filter(has_text='Editar modelos').click()
 page.locator('#sv-study [data-field=module]').fill('FV teste')
 page.locator('#sv-study [data-field=inverter]').fill('INV teste')
 page.evaluate('''specs=>{
   for(const [key,value] of Object.entries(specs)){
     const input=document.querySelector('[data-spec='+key+']')
     input.value=value
     input.dispatchEvent(new Event('input',{bubbles:true}))
   }
   window.initialPrint=window.print
   window.print=()=>{window.reportMarkup=document.querySelector('#sd-report').innerHTML}
 }''',dict(voc=51,vmp=40,isc=16,imp=15.5,system=1500,bv=-.25,bm=-.3,ai=.05,ac=10,dc=12,max=1000,start=180,lo=150,hi=850,amps=32,short=40,tracks=2,ports=2,cold=10,hot=70,gain=1))
 page.wait_for_selector('#sd-audit svg')
 page.locator('[data-solar=report]').click()
 page.wait_for_function("!!window.reportMarkup")
 assert page.evaluate("['Memorial de cálculo','data:image/png','Unifilar do inversor','<polygon','Materiais'].every(x=>reportMarkup.includes(x))")
 page.evaluate('window.print=window.initialPrint;void 0')
 page.locator('#sv-study [data-do=rotate]').click()
 assert '12 de 12' in page.locator('#ss-output').inner_text()
 page.locator('#sv-study [data-do=undo]').click()
 page.locator('#sv-study [data-field=surface]').select_option('group:laje')
 page.locator('#sv-study [data-do=save]').click()
 page.wait_for_function("document.querySelector('#ss-status').textContent.startsWith('Salvo')")
 page.locator('#ss-actions a').click()
 page.wait_for_selector('#ss-clients a')
 page.set_viewport_size({'width':390,'height':850})
 page.evaluate("v=>location.hash=v",study_hash)
 page.wait_for_selector('#ss-map.leaflet-container')
 assert '14 de 14' in page.locator('#ss-output').inner_text()
 assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+2"),page.evaluate('document.documentElement.scrollWidth')
 assert float(page.locator('[data-spec=voc]').input_value())==51
 assert page.locator('#ss-background').input_value()=='photo'
 page.screenshot(path=str(root/'test-previews'/'study_mobile.png'))
 page.set_viewport_size({'width':1440,'height':1000})
 page.screenshot(path=str(root/'test-previews'/'study_desktop.png'))
 page.locator('#sv-study [data-do=quote]').click()
 page.wait_for_selector('#v17-quote')
 quote_study=page.locator('#v17-quote').evaluate("f=>[f.elements.leadId.value,f.elements.sizingMode.value,+f.elements.kwp.value,f.elements.fortlevSurface.value]")
 assert quote_study==[study_hash.split('lead=')[1],'kwp',8.68,'group:laje'],quote_study
 page.locator('#modal [data-act=close]').first.click()
 page.wait_for_selector('#v17-quote',state='detached')
 print('Solar study, mobile, persistence and quote OK',flush=True)
 page.evaluate("location.hash='/operations'");page.wait_for_function("location.hash==='#/surveys'");page.wait_for_selector('#eng-root')
 for target in ('surveys','engineering','homologations','purchases','deliveries','installations','workorders','field'):
  page.evaluate("p=>location.hash='/'+p",target);page.wait_for_function("p=>document.querySelector('.layout')?.dataset.page===p&&!!document.querySelector('#eng-root h1')",arg=target)
 page.evaluate("location.hash='/surveys'");page.wait_for_function("document.querySelector('.layout')?.dataset.page==='surveys'&&!!document.querySelector('#eng-root')");page.locator('.eng-head .btn.primary').first.click();page.wait_for_selector('#eng-new')
 page.locator('#eng-new [name=name]').fill('Obra do teste');page.locator('#eng-new [name=phone]').fill('81999990000');page.locator('#eng-new [name=city]').fill('Recife - PE');page.locator('#eng-new [type=submit]').click();page.wait_for_selector('#modal .eng-hand-go')
 page.locator('#modal [data-act=close]').first.click();page.wait_for_selector('#eng-root :text("Obra do teste")')
 # Dedicated V943 acceptance: all changes are in this run's disposable SQLite DB.
 import io
 from PIL import Image
 qa_pid=page.evaluate("async()=>{const b=await (await fetch('/api/eng')).json();return b.obras.find(x=>x.name==='Obra do teste').id}")
 qa_url='/api/eng/'+qa_pid
 # The browser fixture mounts a fetch bridge rather than issuing browser network requests.
 # Observe the real TestClient response returned through that bridge.
 page.evaluate('''path=>{const previous=window.fetch;window.fetch=async(p,o={})=>{
  const r=await previous(p,o);
  if(String(p)===path+'/act'&&o.method==='POST'){
   const body=JSON.parse(o.body);
   window.__qaEngResponse={action:body.action,status:r.status,ok:r.ok};
  }
  return r;
 }}''',qa_url)
 def qa_call(path,method='GET',data=None):
  result=page.evaluate("""async ([path,method,data])=>{const me=await (await fetch('/api/auth/me')).json();const r=await fetch(path,{method,headers:{'Content-Type':'application/json','x-csrf-token':me.csrf},...(data===null?{}:{body:JSON.stringify(data)})});return {status:r.status,json:await r.json()}}""",[path,method,data])
  assert result['status']<300,result
  return result['json']
 def qa_state():return qa_call(qa_url)
 def qa_wait(expression):
  page.wait_for_function("async path=>{const x=await (await fetch(path)).json();return "+expression+"}",arg=qa_url,timeout=15000)
 def qa_seed(action,data):return qa_call(qa_url+'/act','POST',{'action':action,'data':data})
 def qa_go(route,tab):
  page.evaluate("r=>location.hash='/'+r",route)
  page.wait_for_selector('#eng-root .eng-head')
  page.evaluate("p=>location.hash=p",'/'+route+'?obra='+qa_pid+'&tab='+tab)
  page.wait_for_selector('#eng-root .eng-obra h1:has-text("Obra do teste")')
  page.wait_for_selector('.eng-tabs [data-id="'+tab+'"][aria-selected=true]')
 def qa_button(act):
  page.locator('.eng-body [data-eng="'+act+'"]').first.click()
 def qa_modal(act,fields={},handoff=False):
  qa_button(act)
  form=page.locator('#eng-ask')
  form.wait_for()
  for name,value in fields.items():
   el=form.locator('[name="'+name+'"]')
   if el.evaluate("e=>e.tagName")== 'SELECT':el.select_option(value)
   else:el.fill(value)
  # Await the action response from the test bridge before the asynchronous confirmation.
  page.evaluate("window.__qaEngResponse=null")
  form.locator('[type=submit]').click()
  page.wait_for_function("a=>window.__qaEngResponse?.action===a",arg=act,timeout=20000)
  response=page.evaluate("window.__qaEngResponse")
  assert response['ok'],(act,response)
  if handoff:
   page.wait_for_selector('#modal .eng-hand',timeout=20000)
   page.locator('#modal .eng-hand button[data-act=close]').click()
  else:form.wait_for(state='detached',timeout=20000)
 def qa_handoff(act):
  qa_button(act)
  page.wait_for_selector('#modal .eng-hand',timeout=20000)
  page.locator('#modal .eng-hand button[data-act=close]').click()
 fixture=io.BytesIO();Image.new('RGB',(100,80),'orange').save(fixture,'JPEG')
 qa_jpg=base64.b64encode(fixture.getvalue()).decode()
 def qa_files(cats):
  for cat in cats:
   result=page.evaluate("""async ([path,cat,photo])=>{const me=await (await fetch('/api/auth/me')).json(),d=new FormData();d.append('cat',cat);d.append('file',new File([Uint8Array.from(atob(photo),c=>c.charCodeAt(0))],cat+'.jpg',{type:'image/jpeg'}));const r=await fetch(path+'/files',{method:'POST',headers:{'x-csrf-token':me.csrf},body:d});return {status:r.status,body:await r.json()}}""",[qa_url,cat,qa_jpg])
   assert result['status']==201,result
 FQA=page.evaluate("ENG_FLOW")
 qa_seed('visit.save',{'fields':{'roof':'Cerâmico','structure':'Madeira','shadow':'Nenhuma','entry':'Bifásico','breaker':50,'cable':10,'distRoof':10,'distPanel':5}})
 qa_files([p['id'] for p in FQA['surveyPhotos']])
 qa_go('surveys','visita')
 # Real field change through the browser and check persisted on the server.
 page.locator('.eng-body input[data-eng-survey="roofWidth"]').fill('10')
 page.locator('.eng-body input[data-eng-survey="roofWidth"]').press('Tab')
 qa_wait("x.state.visit.fields.roofWidth===10")
 qa_handoff('visit.finish')
 qa_wait("x.view.done.visita")
 print('QA943 VISITA: medidas persistidas, fotos e conclusão OK',flush=True)
 # Documentation pending is an open process, not an empty homologation page.
 page.evaluate("location.hash='/homologations'")
 page.wait_for_selector('#eng-root article:has-text("Obra do teste"):has-text("Documentação")')
 assert not page.get_by_text('Nenhum pedido em andamento',exact=True).count()
 print('QA943 DOCUMENTAÇÃO: processo aberto sem estado vazio contraditório OK',flush=True)
 qa_files(['doc_'+d['id'] for d in FQA['projectDocs']])
 qa_go('engineering','projeto')
 qa_handoff('project.approve')
 qa_wait("x.view.done.projeto")
 print('QA943 PROJETO: documentação e aprovação OK',flush=True)
 qa_go('homologations','homologacao')
 qa_modal('grid.send',{'protocol':'QA943-P1','utility':'Neoenergia PE'})
 qa_wait("x.state.grid.protocol==='QA943-P1'")
 qa_modal('grid.reject',{'reason':'Diagrama unifilar','note':'Simulação isolada'})
 qa_wait("x.state.grid.rejected==='Diagrama unifilar'")
 qa_modal('grid.send',{'protocol':'QA943-P2','utility':'Neoenergia PE'})
 qa_wait("x.state.grid.rounds.length===2")
 qa_seed('goods.add',{'name':'Módulo de teste','qty':2})
 qa_go('purchases','materiais')
 qa_modal('goods.order',{'supplier':'Fornecedor fictício','amount':'1000'},handoff=True)
 qa_wait("!!x.state.goods.orderedAt")
 qa_go('deliveries','materiais')
 qa_modal('goods.ship',{'tracking':'QA943-ENVIO'})
 qa_wait("x.state.goods.tracking==='QA943-ENVIO'")
 qa_modal('goods.receive',handoff=True)
 qa_wait("x.view.done.materiais")
 print('QA943 COMPRAS/LOGÍSTICA: pedido, rastreio e recebimento OK',flush=True)
 qa_go('installations','instalacao')
 qa_modal('work.schedule',{'team':'Equipe fictícia'},handoff=True)
 qa_wait("!!x.state.work.date")
 page.wait_for_selector('.eng-body :text("Aguardando parecer aprovado da concessionária.")')
 assert not page.locator('.eng-body [data-eng="work.start"],.eng-body [data-eng="work.route"]').count()
 print('QA943 INSTALAÇÃO: agendamento permitido e início bloqueado sem parecer OK',flush=True)
 qa_go('homologations','homologacao')
 qa_modal('grid.approve',handoff=True)
 qa_wait("x.view.done.parecer")
 print('QA943 HOMOLOGAÇÃO: protocolo, reprovação, reenvio e aprovação OK',flush=True)
 qa_go('installations','instalacao')
 qa_button('work.start')
 qa_wait("!!x.state.work.startedAt")
 for check in FQA['installChecks']:
  page.locator('.eng-body [data-eng="work.check"][data-id="'+check['id']+'"]').click()
  qa_wait("x.state.work.checks.includes("+json.dumps(check['id'])+")")
 qa_files([p['id'] for p in FQA['installPhotos']])
 qa_go('installations','instalacao')
 page.locator('.eng-body input[data-eng-work="serial"]').fill('QA943-SERIAL')
 page.locator('.eng-body input[data-eng-work="serial"]').press('Tab')
 qa_wait("x.state.work.serial==='QA943-SERIAL'")
 qa_handoff('work.finish')
 qa_wait("x.view.done.instalacao")
 print('QA943 INSTALAÇÃO: agendamento, checklist, fotos, série e conclusão OK',flush=True)
 qa_go('homologations','homologacao')
 qa_modal('grid.ask',{'protocol':'QA943-V1'})
 qa_wait("x.state.grid.inspectionProtocol==='QA943-V1'")
 qa_modal('grid.inspect')
 qa_wait("!!x.state.grid.inspectedAt")
 qa_modal('grid.meter',{'meter':'QA943-M1'},handoff=True)
 qa_wait("x.view.phase==='ligada'&&x.view.percent===100&&x.state.grid.meterNumber==='QA943-M1'")
 assert qa_state()['state']['grid']['rounds'][0]['rejectedAt']
 page.evaluate("location.hash='/homologations'")
 page.wait_for_selector('[data-grid-filter]')
 page.locator('[data-grid-filter]').select_option('concluida')
 page.wait_for_selector('#eng-root article:has-text("Obra do teste"):has-text("Concluída")')
 print('QA943 CONCLUSÃO: vistoria, medidor, 100% e filtro concluídas OK',flush=True)
 page.evaluate("location.hash='/files'");page.wait_for_selector('#v16-file');page.locator('#v16-file [name=file]').set_input_files({'name':'documento.txt','mimeType':'text/plain','buffer':b'arquivo de teste'});assert page.locator('#v16-file [name=name]').input_value()=='documento.txt';page.locator('#v16-file [type=submit]').click();page.locator('.ops415-file-row').filter(has_text='documento.txt').wait_for();assert page.locator('.ops415-file-row').filter(has_text='documento.txt').count()==1;print('Engineering pages, new site and file upload OK',flush=True)
 page.evaluate("location.hash='/dashboard'");page.wait_for_selector('.sv434-dashboard');assert not page.locator('.v23-cards').count();assert page.locator('.sv-nova-hero').is_visible();assert not page.locator('.sv354-overview,.v17-float').count();assert page.locator('details:has(> summary:has-text("INTELIGÊNCIA E CRESCIMENTO")) [data-nav=prospecting]').count()==1;assert not page.locator('details:has(> summary:has-text("COMERCIAL")) [data-nav=prospecting]').count();assert page.locator('.topbar [data-act=notif]').is_visible();assert not errors,errors;print('Dashboard restored, navigation and discreet notifications OK',flush=True)
 # Responsive-only regression: existing flows, same navigation and no viewport-wide overflow.
 for width in (360,390,412,768):
  page.set_viewport_size({'width':width,'height':850})
  for target,selector in [('dashboard','.sv434-dashboard'),('pipeline','.sv-stage-switch'),('proposals','.v23-cards'),('marketplace','.v17-productgrid'),('prospecting','#gx[data-r=prospecting] .gm')]:
   page.evaluate("p=>location.hash='/'+p",target);page.wait_for_selector(selector)
   assert page.locator('.topbar .sv356-pending').is_visible(),(width,target)
   assert page.locator('.topbar .mobile-menu').is_visible(),(width,target)
   assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+2"),(width,target,page.evaluate("document.documentElement.scrollWidth"))
  page.locator('.topbar [data-act=notif]').click();page.wait_for_selector('.sv354-inbox')
  assert page.locator('#modal [data-act=close]').is_visible()
  page.locator('#modal [data-act=close]').click()
  print('Mobile layout checked at '+str(width)+'px',flush=True)
 # Header-specific regression: all original controls must be visible and disjoint.
 page.evaluate("location.hash='/dashboard'");page.wait_for_selector('.sv434-dashboard')
 for width in (320,360,390,412,540,541,650,768,900,1000):
  page.set_viewport_size({'width':width,'height':850})
  # Wait for responsive layout and decoration hooks to settle before measuring.
  page.wait_for_timeout(250)
  selectors=['.mobile-menu','.top-search','.logged.sv356-user']+(['.br-time'] if width>370 else [])+(['.sv359-mobile-brand'] if width<=600 else [])
  assert page.locator('.topbar .br-flag').count()==0
  for selector in selectors:
   assert page.locator('.topbar '+selector).is_visible(),(width,selector)
  assert page.locator('.topbar .sv-account-trigger .sv-account-avatar').is_visible(),width
  assert page.locator('.topbar [data-sv-account-toggle]').count()==1,width
  assert page.locator('.sv-account-trigger').bounding_box()['height']>= (39 if width<=600 else 44),width
  assert page.locator('.topbar .sv-account-trigger').evaluate("e=>parseFloat(getComputedStyle(e).borderTopWidth)>0 && parseFloat(getComputedStyle(e).borderTopLeftRadius)>=20"),width
  page.locator('.sv-account-trigger .sv-account-avatar').click()
  assert page.locator('.sv-account-trigger').get_attribute('aria-expanded')=='true',width
  assert page.locator('#sv-account-menu').is_visible(),width
  if width<=600:
   assert page.locator('#sv-account-menu .sv-account-mobile-info').is_visible(),width
   assert page.locator('#sv-account-menu .sv-account-mobile-info strong').inner_text().strip(),width
   assert 'Brasília' in page.locator('#sv-account-menu .sv-account-mobile-info').inner_text(),width
  assert page.locator('#sv-account-menu button').first.evaluate("e=>{const r=e.getBoundingClientRect();return e.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2))}"),width
  page.keyboard.press('Escape')
  assert not page.locator('#sv-account-menu').is_visible(),width
  if width>600:assert page.locator('.topbar .logged small').is_visible(),width
  assert page.locator('.topbar .br-time small').text_content()=='Brasília'
  # At a minute boundary the timer may not have refreshed yet. Require convergence.
  page.wait_for_function("""()=>document.querySelector('#br-clock')?.textContent===new Intl.DateTimeFormat('pt-BR',{hour:'2-digit',minute:'2-digit',timeZone:'America/Sao_Paulo'}).format(new Date())""",timeout=65000)
  rects=[page.locator('.topbar '+s).bounding_box() for s in selectors]
  for i,r in enumerate(rects):
   assert r['x']>=-1 and r['x']+r['width']<=width+1,(width,selectors[i],r)
   for j in range(i):
    q=rects[j]
    assert min(r['x']+r['width'],q['x']+q['width'])-max(r['x'],q['x'])<=1 or min(r['y']+r['height'],q['y']+q['height'])-max(r['y'],q['y'])<=1,(width,selectors[i],selectors[j],r,q)
  if width<=600:
   assert page.locator('.topbar').bounding_box()['height']<=72,width
  if width in (360,390,412,768):page.screenshot(path=str(root/'test-previews'/('mobile_header_'+str(width)+'.png')),clip={'x':0,'y':0,'width':width,'height':160})
  print('Clock, profile and non-overlapping header controls OK at '+str(width)+'px',flush=True)
 page.set_viewport_size({'width':390,'height':850})
 page.locator('.topbar .mobile-menu').click();assert page.locator('#side').evaluate("e=>e.classList.contains('mobile-open')");page.locator('#side .close-mobile').click()
 assert page.locator('.topbar .appearance-top').count()==0;assert page.locator('.side-appearance').count()==0
 page.locator('.topbar .top-search').click();page.wait_for_selector('#modal [role=dialog]');page.locator('#modal [data-act=close]').click()
 page.locator('.topbar .sv356-pending').click();page.wait_for_selector('.sv354-inbox');page.locator('#modal [data-act=close]').click()
 print('Mobile header actions: menu, appearance, search and notifications OK',flush=True)
 assert page.locator('.sv359-mobile-metrics .sv359-kpi').count()==4
 assert page.locator('.sv359-mobile-metrics').is_visible() and page.locator('.sv359-mobile-activities').is_visible()
 assert page.locator('.sv359-mobile-nav').is_visible()
 assert page.locator('.sv359-mobile-options summary').is_visible()
 page.locator('.sv359-mobile-nav [data-sv359-create]').click();page.wait_for_selector('.sv359-create-list');assert page.locator('.sv359-create-list [data-id=proposals]').is_visible();page.locator('#modal [data-act=close]').click()
 page.locator('.sv359-mobile-nav a:has-text("Vendas")').click();page.wait_for_selector('.sv-stage-switch')
 page.locator('.sv359-mobile-nav a:has-text("Início")').click();page.wait_for_selector('.sv359-mobile-metrics')
 page.locator('.sv359-mobile-nav [data-act=notif]').click();page.wait_for_selector('.sv354-inbox');page.locator('#modal [data-act=close]').click()
 page.locator('.sv359-mobile-nav [data-act=menu]').click();assert page.locator('#side').evaluate("e=>e.classList.contains('mobile-open')");page.locator('#side .close-mobile').click()
 page.screenshot(path=str(root/'test-previews'/'mobile_dashboard_reference.png'))
 finance=page.locator('.dashboard-grid>.panel').filter(has=page.locator('.finance-snap'))
 assert finance.locator('h2').first.inner_text().strip()=='Financeiro'
 assert finance.locator('a[href="#/transactions"]').inner_text().strip()=='Financeiro'
 assert finance.locator('.v17-panel-controls').count()==0
 assert finance.locator('.finance-snap strong').count()==3
 print('Finance dashboard: clean labels, no reorder arrows, values preserved',flush=True)
 print('Mobile reference dashboard and bottom navigation OK',flush=True)
 page.set_viewport_size({'width':1440,'height':1000})
 page.evaluate("location.hash='/dashboard'");page.wait_for_selector('.sv434-dashboard')
 assert page.locator('.sv-nova-hero').is_visible();assert page.locator('#br-clock').is_visible();assert not page.locator('.sv359-mobile-nav').is_visible();assert not errors,errors
 # Live entitlement changes: real database settings, same authenticated browser session.
 from account_modules import CATALOG, ModuleSelection, save, allowed_routes
 all_modules=list(CATALOG)
 def select_modules(keys):
  with server.SessionLocal() as d:
   save(d,server.PlatformConfig,oid,ModuleSelection(modules=keys,seatLimit=20));d.commit()
 def without(key):
  keys=set(all_modules)-{key}
  while True:
   reduced={k for k in keys if set(CATALOG[k][2])<=keys}
   if keys==reduced:return [k for k in all_modules if k in keys]
   keys=reduced
 for removed in all_modules:
  keys=without(removed)
  select_modules(keys)
  page.evaluate("window.dispatchEvent(new Event('hashchange'))")
  page.wait_for_function("keys=>document.querySelector('.content[data-sv369-modules]')?.dataset.sv369Modules===keys",arg=','.join(sorted(keys)))
  permitted=set(allowed_routes(keys))
  assert set(page.locator('.content[data-sv369-modules] [data-sv369-widget]').evaluate_all("(els)=>els.map(e=>e.dataset.sv369Widget)"))<=permitted,removed
  assert set(page.locator('.content[data-sv369-modules] a[href^=\"#/\"]').evaluate_all("(els)=>els.map(e=>e.getAttribute('href').slice(2))"))<=permitted,removed
  assert set(page.locator('.side [data-nav]').evaluate_all("(els)=>els.map(e=>e.dataset.nav)"))<=permitted,removed
  assert page.locator('[data-sv369-widget=tasks]').count()>0
  assert not page.locator('.content .notice.error').count(),removed
  assert page.locator('.sv-nova-hero').is_visible(),removed
  assert page.locator('.sv-nova-array i').count()==12,removed
  assert page.locator('.dashboard-heading .v18-options').is_visible(),removed
  assert page.locator('.v18-quick').is_visible(),removed
  assert page.locator('.v18-dashboard').count()==1,removed
  if removed=='finance':
   assert page.locator('.finance-snap').count()==0
   assert page.locator('.metrics .metric').count()==4
   assert page.locator('.sv-nova-data span').count()==3
   assert page.locator('.sv434-funnel').is_visible()
   page.screenshot(path=str(root/'test-previews'/'dashboard-without-finance.png'))
  print('Original dashboard preserved after removing '+removed+' OK',flush=True)
 select_modules([])
 page.evaluate("window.dispatchEvent(new Event('hashchange'))")
 page.wait_for_selector('.sv369-access-note')
 assert not page.locator('[data-sv369-widget=leads],[data-sv369-widget=transactions],[data-sv369-widget=installations]').count()
 page.evaluate("location.hash='/transactions'")
 page.wait_for_function("location.hash==='#/dashboard' && !!document.querySelector('.sv369-access-note')")
 page.set_viewport_size({'width':375,'height':812})
 # Wait for the asynchronous reload after a rejected deep link.
 page.wait_for_selector('.sv359-mobile-metrics',state='visible')
 assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+2")
 assert page.locator('.sv359-mobile-metrics').is_visible()
 assert page.locator('.sv409-overview-tabs a[href="#/insights"]').count()==0
 assert page.locator('.sv-nova-hero').is_visible()
 page.screenshot(path=str(root/'test-previews'/'dashboard-no-modules.png'))
 select_modules(all_modules)
 page.evaluate("window.dispatchEvent(new Event('hashchange'))")
 page.wait_for_function("keys=>document.querySelector('.content')?.dataset.sv369Modules===keys",arg=','.join(sorted(all_modules)))
 assert page.locator('.sv-nova-hero').is_visible()
 assert page.locator('.side [data-nav=transactions]').count()==1
 assert not errors,errors
 print('Live revocation, empty selection, blocked deep link, mobile and restoration OK',flush=True)
 # Actual seller navigation: the generalized route guard must reject restricted deep links.
 seller_page=mount(browser.new_page(reduced_motion='reduce',viewport={'width':1280,'height':800}))
 seller_page.locator('#auth-form [name=email]').fill('seller-browser@example.com')
 seller_page.locator('#auth-form [name=password]').fill('S3nhasupersegura2026!')
 seller_page.locator('#auth-form [type=submit]').click()
 seller_page.wait_for_selector('.sv-nova-hero')
 for blocked in ('operations','transactions','team','settings'):
  seller_page.evaluate("p=>location.hash='/'+p",blocked)
  seller_page.wait_for_function("location.hash==='#/dashboard' && !!document.querySelector('.sv-nova-hero')")
  assert not seller_page.locator('.side [data-nav='+blocked+']').count(),blocked
 seller_page.evaluate("location.hash='/proposals'");seller_page.wait_for_selector('[data-v18=new-quote]');assert seller_page.locator('.sv-qfin-list').count()==0
 seller_page.locator('[data-v18=new-quote]').click();seller_page.wait_for_selector('#v17-quote');assert seller_page.locator('.sv419-manual').count()==0;assert seller_page.locator('#v17-quote [name=discountPct]').get_attribute('type')=='hidden'
 seller_page.locator('#modal .modal-head [data-act=close]').click()
 seller_page.locator('.sv-account-trigger').click()
 assert seller_page.locator('#sv-account-menu [data-sv-account-action=settings]').count()==0
 seller_page.locator('#sv-account-menu [data-sv-account-action=preferences]').click()
 seller_page.locator('#modal [data-v439-texture]').select_option('grid')
 assert seller_page.locator('.layout').get_attribute('data-texture')=='grid'
 seller_page.locator('#modal [data-act=close]').click()
 seller_page.evaluate("location.hash='/dashboard'")
 seller_page.wait_for_selector('.sv-nova-hero')
 assert seller_page.locator('.layout').get_attribute('data-texture')=='grid'
 def sales_client(email):
  client=TestClient(server.app,base_url='http://testserver')
  login=client.post('/api/auth/login',json={'email':email,'password':'S3nhasupersegura2026!'})
  assert login.status_code==200,login.text
  client.headers['x-csrf-token']=login.json()['csrf']
  return client
 sales_owner=sales_client('test@example.com')
 sales_seller=sales_client('seller-browser@example.com')
 catalog='/api/proposal-policy/services'
 services=sales_owner.get(catalog).json()
 saved=sales_owner.put(catalog,json=[*services,{'name':'Visita navegador','unit':'visita','price':300,'active':True}])
 assert saved.status_code==200,saved.text
 def seller_quote(name):
  quote=sales_seller.post('/api/v17/quotes',json={
   'quickClient':{'name':name,'phone':'81999999999'},'kwp':0,'commercialVersion':2,'pricingMode':'cash',
   'deliveryCity':'Recife - PE','services':[{'name':'Visita navegador','quantity':1}],
  })
  assert quote.status_code==201,quote.text
  return quote.json()
 card=seller_quote('Venda pela proposta')
 pipeline=seller_quote('Venda pelo funil')
 seller_page.evaluate("location.hash='/pipeline'")
 seller_page.wait_for_selector('[data-sv-stage=sent]')
 seller_page.evaluate("location.hash='/proposals'")
 sale_button=seller_page.locator(f'[data-v23=sold][data-id="{card["id"]}"]')
 sale_button.click()
 sale_button.wait_for(state='detached')
 assert sales_seller.get('/api/v17/quotes/'+card['id']).json()['status']=='Vendida'
 seller_page.evaluate("location.hash='/pipeline'")
 lead_id=pipeline['leadId']
 seller_page.locator('[data-sv-stage=sent]').click()
 seller_page.locator(f'[data-v23=profile][data-id="{lead_id}"]').click()
 seller_page.locator('#modal').get_by_text('Recife, PE',exact=True).wait_for()
 seller_page.locator('#modal [data-act=close]').click()
 seller_page.locator(f'[data-pipeline-move="{lead_id}"]').click()
 seller_page.locator('[data-pipeline-target=sold]').click()
 seller_page.locator(f'[data-pipeline-quote="{pipeline["id"]}"]').click()
 seller_page.locator(f'[data-pipeline-drop=sold] [data-pipeline-drag="{lead_id}"]').wait_for(state='attached')
 seller_page.locator('[data-sv-stage=sold]').click()
 seller_page.wait_for_selector(f'[data-pipeline-drop=sold] [data-pipeline-drag="{lead_id}"]')
 seller_page.close()
 assert not errors,errors
 print('Seller restricted routes: actual browser navigation OK',flush=True)
 # Verify the actual custom logo and wordmark geometry on a fresh authenticated browser.
 from PIL import Image,ImageDraw
 from io import BytesIO
 logo_buffer=BytesIO()
 logo=Image.new('RGBA',(400,400),(0,0,0,3))
 ImageDraw.Draw(logo).rectangle((65,230,365,295),fill=(225,170,55,255))
 logo.save(logo_buffer,format='PNG')
 branded=mount(browser.new_page(reduced_motion='reduce',viewport={'width':1440,'height':900}))
 branded.locator('#auth-form [name=email]').fill('test@example.com')
 branded.locator('#auth-form [name=password]').fill('S3nhasupersegura2026!')
 branded.locator('#auth-form [type=submit]').click()
 branded.wait_for_selector('.sv-nova-hero')
 response=branded.evaluate("""async logo=>{const me=await (await fetch('/api/auth/me')).json();const r=await fetch('/api/v16/brand',{method:'POST',headers:{'Content-Type':'application/json','x-csrf-token':me.csrf},body:JSON.stringify({useBrandColor:true,crmColor:'#e99b20',crmSecondaryColor:'#4c709b',crmLogo:logo})});return {status:r.status,body:await r.json()}}""",base64.b64encode(logo_buffer.getvalue()).decode())
 assert response['status']==200,response
 branded.evaluate("location.hash='/settings'")
 branded.wait_for_selector('.sv-workspace-logo-img')
 branded.wait_for_function("(()=>{const img=document.querySelector('.sv-workspace-logo-img');return img?.naturalWidth>0 && img.naturalWidth/img.naturalHeight>3})()")
 for width,height in [(1440,900),(1366,768)]:
  branded.set_viewport_size({'width':width,'height':height})
  centers=branded.evaluate("""()=>{const center=el=>{const r=el.getBoundingClientRect();return r.x+r.width/2};return ['#side','.sv-workspace-logo-img','.sv-product-signature'].map(s=>center(document.querySelector(s)))}""")
  assert max(centers)-min(centers)<=1.5,centers
  assert branded.locator('.sv-workspace-logo-img').evaluate("el=>getComputedStyle(el).transform")=='none'
 branded.evaluate("location.hash='/branding'")
 branded.wait_for_selector('#sv-crm-brand-form')
 assert branded.locator('#sv-crm-brand-form [name=crmDisplayName]').count()==0
 assert branded.locator('#sv-crm-brand-form [name=crmLogo]').is_visible()
 branded.locator('#sv-crm-brand-form button[type=submit]').click()
 branded.wait_for_function("(()=>{const img=document.querySelector('.sv-workspace-logo-img');return img?.naturalWidth>0 && img.naturalWidth/img.naturalHeight>3})()")
 assert branded.locator('#side .sv412-company .sv-product-name').inner_text()=='SolarViewer'
 branded.wait_for_function("(()=>{const el=document.querySelector('#side .sv412-company .sv-product-crm');return !!el && parseFloat(getComputedStyle(el).fontSize)>=11})()")
 assert branded.locator('#side .sv412-energy-scene svg').count()==1
 branded.screenshot(path=str(root/'test-previews/sidebar-v387.png'))
 for width,height in ((1440,900),(390,844)):
  branded.set_viewport_size({'width':width,'height':height})
  if width==390:
   branded.locator('.mobile-menu').click()
  assert branded.locator('#side .sv410-group-icon').first.is_visible()
  assert branded.locator('#side .v16-navbox').first.evaluate('el=>getComputedStyle(el).borderTopWidth')=='0px'
  assert branded.locator('#side').evaluate('el=>el.scrollWidth<=el.clientWidth+2')
  branded.screenshot(path=str(root/'test-previews'/('sidebar-v412-company-'+str(width)+'.png')))
  if width==390:
   branded.locator('#side .close-mobile').click()
 branded.set_viewport_size({'width':1440,'height':900})
 branded.evaluate("location.hash='/proposals'")
 branded.wait_for_selector('.page-head [data-sv-service-quote]')
 for mode in ('light','dark'):
  branded.evaluate("location.hash='/settings'")
  branded.wait_for_selector('[data-act=set-theme][data-value='+mode+']')
  branded.locator('[data-act=set-theme][data-value='+mode+']').click()
  assert branded.locator('html').get_attribute('data-theme')==mode
  branded.locator('[data-act=set-sidebar-theme][data-value='+mode+']').click()
  assert branded.locator('html').get_attribute('data-sidebar-theme')==mode
  assert branded.locator('#toast.show.bad').count()==0
  assert branded.locator('[data-act=set-sidebar-theme].is-active').count()==1
  assert branded.locator('#side').evaluate("el=>!getComputedStyle(el).backgroundImage.includes('linear-gradient')")
  assert branded.locator('#side').evaluate("el=>{const c=getComputedStyle(el),v=document.createElement('i');v.style.backgroundColor=c.getPropertyValue('--g-chrome');el.append(v);const expected=getComputedStyle(v).backgroundColor;v.remove();return c.backgroundColor===expected && c.backdropFilter.includes('blur')}")
  assert branded.locator('.topbar .br-flag').count()==0
  assert branded.locator('.topbar .sv-account-trigger').evaluate("el=>getComputedStyle(el).borderTopColor!==getComputedStyle(el).backgroundColor")
  branded.evaluate("location.hash='/proposals'")
  branded.wait_for_selector('.page-head [data-sv-service-quote]')
  branded.locator('.page-head [data-sv-service-quote]').click();branded.wait_for_selector('#sv-service-quote')
  for width in (1440,390):
   branded.set_viewport_size({'width':width,'height':844})
   assert branded.locator('#sv-service-quote').evaluate('el=>el.scrollWidth<=el.clientWidth+2')
  branded.locator('#modal [data-act=close]').first.click()
  branded.set_viewport_size({'width':1440,'height':900})
 branded.evaluate("location.hash='/dashboard'");branded.wait_for_selector('.sv-nova-hero')
 assert branded.locator('.layout .content .page-head>div').first.evaluate("el=>getComputedStyle(el).borderLeftWidth")=='3px'
 branded.evaluate("location.hash='/proposals'");branded.wait_for_selector('.page-head .section-hint')
 assert branded.locator('.layout .content .page-head .section-hint').first.evaluate("el=>getComputedStyle(el).color")==branded.locator('html').evaluate("el=>{const p=document.createElement('span');p.style.color='var(--accent)';el.appendChild(p);const color=getComputedStyle(p).color;p.remove();return color}")
 branded.close()
 assert not errors,errors
 print('Company logo and product signature centered at both desktop sizes',flush=True)
 page.evaluate("location.hash='/proposals'")
 page.wait_for_selector('[data-sv433-tab=map]')
 page.locator('[data-sv433-tab=map]').click()
 page.locator('.sv434-map-search input[type=search]').wait_for()
 assert not page.locator('#module-summary').is_visible()
 assert page.locator('.sv434-map-search input[type=date]').count()==2
 assert page.locator('.sv434-map-search .br-date-text').count()==2
 assert page.locator('.sv434-map-search .br-date-text').first.evaluate("e=>e.clientHeight>=36 && parseFloat(getComputedStyle(e).borderTopLeftRadius)>=8")
 capture_themes(page,'commercial-map')
 page.locator('[data-sv433-tab=list]').click()
 page.locator('#table-search').wait_for()
 assert not page.locator('[data-sv433-map-mount]').is_visible()

 finance_client=TestClient(server.app,base_url='http://testserver')
 login=finance_client.post('/api/auth/login',json={'email':'test@example.com','password':'S3nhasupersegura2026!'})
 assert login.status_code==200
 finance_client.headers['x-csrf-token']=login.json()['csrf']
 lead=finance_client.post('/api/r/leads',json={'data':{'name':'Cliente financiamento navegador','phone':'81999999999'}})
 assert lead.status_code==201,lead.text
 equipment=next(item for item in finance_client.get('/api/r/equipment').json() if item['name']=='Módulo teste 550 W')
 quote=finance_client.post('/api/v17/quotes',json={
  'leadId':lead.json()['id'],'kwp':4.5,'items':[{'equipmentId':equipment['id'],'quantity':8}],
  'commercialVersion':2,'pricingMode':'finance','deferredFinance':True,'customerPricing':True,
  'systemType':'Híbrido','sizingMode':'kwp','roofType':'Cerâmico','deliveryCity':'Recife - PE','phases':'Monofásico 220 V',
 })
 assert quote.status_code==201,quote.text
 finance_id=quote.json()['id']
 service=finance_client.post('/api/v17/service-proposals',json={'name':'Contato de teste V441','phone':'(81) 99999-9999','services':[{'name':'Instalação','unit':'placa','quantity':2,'saleUnitPrice':100}]})
 assert service.status_code==201,service.text
 assert finance_client.get('/api/v17/quotes/'+service.json()['id']).json()['recipientPhone']=='(81) 99999-9999'
 points=finance_client.get('/api/v23/lead-map?scope=proposals').json()['leads']
 located=next(p for p in points if p['id']==lead.json()['id'])
 assert located['point']==[-8.05,-34.9],located
 page.evaluate("location.hash='/dashboard'")
 page.wait_for_selector('.sv434-dashboard')
 page.evaluate("location.hash='/proposals'")
 page.wait_for_selector('[data-sv433-tab=map]')
 page.locator('[data-sv433-tab=map]').click()
 page.locator('.sv434-map-search').wait_for()
 page.locator('[data-map-select="'+lead.json()['id']+'"]').click()
 marker=page.locator('[data-map-lead="'+lead.json()['id']+'"]')
 marker.wait_for()
 marker.scroll_into_view_if_needed()
 assert marker.evaluate("el=>{const r=el.getBoundingClientRect(),hit=document.elementFromPoint(r.x+r.width/2,r.y+r.height/2);return r.width>=24&&r.height>=24&&el.contains(hit)}")
 page.locator('[data-sv433-tab=list]').click()
 finance_path='/api/solar-financing/'+finance_id
 item=finance_client.post(finance_path,json={'applicants':[{'cpf':'52998224725','birthDate':'1985-01-15'}]})
 assert item.status_code==201,item.text
 page.evaluate("location.hash='/dashboard'");page.wait_for_selector('.sv434-dashboard')
 page.evaluate("location.hash='/proposals'");page.wait_for_selector('[data-sv-dec-credit="'+finance_id+'"]')
 card=page.locator('article').filter(has=page.locator('[data-sv-dec-credit="'+finance_id+'"]'))
 assert card.locator('.sv443-finance-status.pending').inner_text()=='Em análise'
 card.locator('[data-sv-dec-credit]').click()
 page.wait_for_selector('#sv431-intake')
 intake=page.locator('#sv431-intake')
 assert intake.locator('.sv446-status strong').inner_text()=='Em análise'
 assert 'Os registros anteriores serão preservados.' in intake.locator('.sv446-status').inner_text()
 assert intake.locator('.sv446-status').evaluate("el=>el.getBoundingClientRect().top-el.previousElementSibling.getBoundingClientRect().bottom>=14")
 for width in (390,1440):
  page.set_viewport_size({'width':width,'height':900})
  assert intake.evaluate("el=>el.scrollWidth<=el.clientWidth+2")
 capture_themes(page,'financing-intake-v446')
 page.locator('#sv431-intake [data-sv431-cpf]').fill('11144477735')
 page.locator('#sv431-intake .br-date-text').fill('01011990')
 assert page.locator('#sv431-intake [data-sv432-birth]').input_value()=='1990-01-01'
 page.locator('#sv431-intake button[type=submit]').click()
 page.locator('#sv431-intake').wait_for(state='detached')
 assert finance_client.get(finance_path).json()['applicantCount']==2
 page.evaluate("location.hash='/solar-financing'")
 page.locator('[data-sv431-review="'+finance_id+'"]').click()
 review=page.locator('#sv431-review')
 review.locator('select[name=status]').select_option('Aprovado')
 review.locator('[data-sv444-add="Banco BV"]').click()
 bv=review.locator('[data-sv444-bank="Banco BV"]')
 bv.locator('[data-sv444-term="60"]').fill('299')
 bv.locator('[data-sv444-term="84"]').fill('249')
 bv.locator('.sv444-grace label:has(input[value="60"])').click()
 review.locator('[data-sv444-add="Santander"]').click()
 san=review.locator('[data-sv444-bank="Santander"]')
 san.locator('[data-sv444-term="48"]').fill('320')
 san.locator('.sv444-grace label:has(input[value="90"])').click()
 review.locator('[data-sv444-add="Banco BV"]').click()
 assert bv.locator('[data-sv444-term="60"]').input_value()=='299'
 assert review.locator('input[name=approvedName]').count()==0
 for width in (1440,390):
  page.set_viewport_size({'width':width,'height':900})
  assert review.evaluate('el=>el.scrollWidth<=el.clientWidth+2')
 page.set_viewport_size({'width':1440,'height':900})
 capture_themes(page,'financing-editor')
 review.locator('button[type=submit]').click()
 review.locator('.sv444-approved').wait_for()
 approved=finance_client.get(finance_path).json()
 assert approved['status']=='Aprovado' and len(approved['offers'])==2
 assert review.get_by_role('link',name='Relatório PDF').is_visible()
 page.locator('#modal [data-act=close]').first.click()
 page.evaluate("location.hash='/proposals'")
 page.wait_for_selector('[data-sv-dec-credit="'+finance_id+'"]')
 assert card.locator('.sv443-finance-status.approved').inner_text()=='Aprovado'
 card.locator('[data-sv-dec-credit]').click()
 approved_view=page.locator('[data-sv444-view]')
 approved_view.locator('.sv445-hero .sv444-facts').wait_for(state='visible')
 assert approved_view.locator('.sv445-hero .sv444-facts').count()==1
 assert approved_view.locator('.sv445-hero').evaluate("el=>el.getBoundingClientRect().bottom<el.parentElement.querySelector('.sv444-docs').getBoundingClientRect().top-12")
 assert approved_view.locator('.sv444-terms').first.evaluate("el=>getComputedStyle(el).gridTemplateColumns.split(' ').length")==3
 page.set_viewport_size({'width':390,'height':900})
 assert approved_view.locator('.sv444-terms').first.evaluate("el=>getComputedStyle(el).gridTemplateColumns.split(' ').length")==2
 page.set_viewport_size({'width':1440,'height':900})
 page.locator('[data-sv444-choice][data-bank="Banco BV"][data-term="84"]').click()
 # A server conflict must release the confirm button and preserve the selected option.
 page.evaluate("""()=>{const old=window.fetch;window.sv445TestFetch=old;window.fetch=async(p,o)=>String(p).endsWith('/choose')?new Response(JSON.stringify({detail:'A confirmação está ocupada. Tente novamente em instantes.'}),{status:409,headers:{'Content-Type':'application/json'}}):old(p,o)}""")
 page.locator('[data-sv444-confirm]').click()
 page.wait_for_function("document.querySelector('[data-sv445-choice-error]')?.textContent === 'A confirmação está ocupada. Tente novamente em instantes.'")
 assert approved_view.locator('[data-sv444-confirm]').is_enabled()
 assert approved_view.locator('[data-sv444-confirm]').get_attribute('aria-busy') is None
 page.evaluate("()=>{window.fetch=window.sv445TestFetch;delete window.sv445TestFetch}")
 page.locator('[data-sv444-confirm]').click()
 page.locator('[data-sv444-choice][data-bank="Banco BV"][data-term="84"]').get_by_text('por mês · Selecionado',exact=True).wait_for()
 assert finance_client.get(finance_path).json()['selectedOffer']=={'bank':'Banco BV','installments':84}
 assert approved_view.locator('[data-sv444-confirm]').is_disabled()
 assert approved_view.locator('[data-sv445-choice-state]').inner_text()=='Condição confirmada'
 assert approved_view.locator('[data-sv444-confirm]').get_attribute('aria-busy') is None
 page.locator('#modal [data-act=close]').first.click()
 page.evaluate("location.hash='/solar-financing'")
 page.locator('[data-sv431-filter=Aprovado]').click()
 page.locator('[data-sv431-review="'+finance_id+'"]').click()
 review=page.locator('#sv431-review')
 review.get_by_text('Banco BV',exact=True).wait_for(state='visible')
 assert review.get_by_text('84 parcelas',exact=True).is_visible()
 assert review.get_by_role('link',name='Relatório PDF').is_visible()
 capture_themes(page,'financing')
 native_dialogs=[]
 def record_native_dialog(dialog):
  native_dialogs.append(dialog.type)
  dialog.dismiss()
 page.remove_listener('dialog',accept_native_dialog)
 page.on('dialog',record_native_dialog)
 review.get_by_role('button',name='Vendido',exact=True).click()
 review.wait_for(state='detached')
 assert not native_dialogs
 assert finance_client.get(finance_path).json()['saleCompleted']
 page.remove_listener('dialog',record_native_dialog)
 page.set_viewport_size({'width':1440,'height':900})
 page.evaluate("location.hash='/proposals'")
 page.locator('[data-sv295-sale-docs="'+lead.json()['id']+'"]').click()
 work=page.locator('.sv272-work')
 work.wait_for()
 assert work.locator('..').locator('..').evaluate("e=>e.clientWidth>Math.min(1000, innerWidth-35)")
 assert work.locator('.sv-contract-columns:visible').first.evaluate("e=>getComputedStyle(e).gridTemplateColumns.split(' ').length===2")
 capture_themes(page,'contract-form')
 page.set_viewport_size({'width':390,'height':844})
 assert work.locator('.sv-contract-columns:visible').first.evaluate("e=>getComputedStyle(e).gridTemplateColumns.split(' ').length===1")
 page.set_viewport_size({'width':1440,'height':900})
 page.locator('#modal [data-act=close]').click()

 for kind,data in (
  ('tasks',{'title':'Visita de revisão','priority':'Normal','due':'2026-12-20','done':False}),
  ('goals',{'name':'Meta do mês','period':'Dezembro','target':20,'achieved':5,'unit':'vendas'}),
 ):
  created=finance_client.post('/api/r/'+kind,json={'data':data})
  assert created.status_code==201,created.text
  page.evaluate("(target)=>location.hash='/'+target",kind)
  page.wait_for_selector('#pos-root :text("'+data.get('name',data.get('title'))+'")')
  if kind=='goals':
   card=page.locator('#pos-root .g-track').filter(has_text='Meta do mês')
   assert '5 de 20' in card.inner_text() and card.get_by_role('button',name='Editar').is_visible()
   assert card.locator('.g-rail i').get_attribute('style')=='width:25%'
  capture_themes(page,kind)
 print('Commercial map filters, financing cards and direct sale OK',flush=True)

 browser.close()
