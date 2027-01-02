"""Extensão Solfácil de verdade + CRM local + loja simulada. Nada sai para a internet."""
import os, sys, tempfile, threading, time, socket, json
from pathlib import Path
from datetime import date, timedelta
from cryptography.fernet import Fernet
from playwright.sync_api import sync_playwright
import uvicorn, httpx

root=Path(__file__).resolve().parents[1];sys.path.insert(0,str(root));sys.path.insert(0,str(root/'tests'))
CRM='https://solarviewer.com.br';shots=os.environ.get('SHOTS')
with tempfile.TemporaryDirectory(prefix='sv-sf-') as temp:
    os.environ.update(DATABASE_URL='sqlite:///'+temp+'/t.db',COOKIE_SECURE='false',SV_PRODUCTION_MODE='false',APP_ENCRYPTION_KEY=Fernet.generate_key().decode())
    import server
    from test_solfacil_kits import offer
    with server.SessionLocal() as db:
        org=server.Org(name='Teste',slug='sf',plan='starter');db.add(org);db.flush()
        db.add(server.User(org_id=org.id,name='Dono',email='sf@example.com',password=server.PH.hash('S3nhasupersegura2026!'),role='owner'))
        db.add(server.ManualSubscription(org_id=org.id,plan='starter',status='ACTIVE',valid_until=(date.today()+timedelta(days=90)).isoformat()))
        db.add(server.Record(org_id=org.id,kind='leads',body=json.dumps({'name':'Maria Teste','phone':'81999990000','city':'Recife','state':'PE','consumption':700})));db.commit()
    sock=socket.socket();sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
    uv=uvicorn.Server(uvicorn.Config(server.app,log_level='error',access_log=False))
    threading.Thread(target=uv.run,kwargs={'sockets':[sock]},daemon=True).start()
    while not uv.started:time.sleep(.05)
    state={'login':True};queries=[];local=httpx.Client(base_url=f'http://127.0.0.1:{port}',timeout=30)
    def raw(o,total):
        return {'inverter_manufacturer':o['inverter'],'module_manufacturer':o['module'],'description':o['description'],'total_value':total,'items':o['items'],'request':{'items':o['skus']},'payment_conditions':[{'enabled':True,'payment_name':'Pix','final_price':o['pix']}]}
    def route(r):
        u=r.request.url
        if u.startswith(CRM):
            h={k:v for k,v in r.request.headers.items() if k not in ('host','content-length','accept-encoding')}
            c='; '.join(f"{x['name']}={x['value']}" for x in ctx.cookies(CRM))
            if c:h['cookie']=c
            local.cookies.clear()
            x=local.request(r.request.method,u[len(CRM):] or '/',headers=h,content=r.request.post_data_buffer)
            return r.fulfill(status=x.status_code,headers={k:v for k,v in x.headers.items() if k not in ('content-encoding','content-length','transfer-encoding')},body=x.content)
        if u.startswith('https://loja.solfacil.com.br/api/auth/refresh'):
            return r.fulfill(status=200 if state['login'] else 401,json={'access_token':'tok'} if state['login'] else {})
        if u.startswith('https://loja.solfacil.com.br'):return r.fulfill(content_type='text/html',body='<title>Loja</title>ok')
        if 'prd-bff-store' in u:
            cors={'access-control-allow-origin':'*','access-control-allow-headers':'*'}
            if r.request.method=='OPTIONS':return r.fulfill(status=204,headers=cors)
            b=r.request.post_data_json;v=b['variables'];queries.append(b)
            assert r.request.headers['authorization']=='Bearer tok' and 'mutation' not in b['query']
            if b['operationName']=='searchProductsAssembleKit':
                d={'searchProductsAssembleKit':{'dc_id':0,'facets':[{'filter_name':'inverter_manufacturer','options':[{'value':x} for x in ('GOODWE','SOLIS','HUAWEI - HÍBRIDO')]},{'filter_name':'inverter_nominal_power','options':[{'value':x} for x in ('3.3kW','5.0kW','6.0kW','10.0kW')]}]}}
            else:
                d={'getCustomKitOffersV2':{'offers':[raw(offer(module_w='620 W',panels='11'),'R$ 10.980,39'),raw(offer('GOODWE','GW5K-DNS-G40',module_w='620 W',panels='12',inv_sku='600664'),'R$ 10.906,90')]}}
            return r.fulfill(json={'data':d},headers=cors)
        return r.abort()
    with sync_playwright() as p:
        ext=str(root/'extensao-solfacil')
        ctx=p.chromium.launch_persistent_context(temp+'/prof',channel='chromium',headless=True,viewport={'width':1280,'height':1000},args=['--no-sandbox',f'--disable-extensions-except={ext}',f'--load-extension={ext}'])
        ctx.route('**/*',route)
        loja=ctx.new_page();loja.goto('https://loja.solfacil.com.br/')
        page=ctx.new_page();errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
        x=local.post('/api/auth/login',json={'email':'sf@example.com','password':'S3nhasupersegura2026!'});assert x.status_code==200,x.text
        ctx.add_cookies([{'name':'sv_session','value':x.cookies['sv_session'],'url':CRM}])
        page.goto(CRM+'/')
        page.wait_for_function("location.hash==='#/dashboard'",timeout=20000);page.evaluate("location.hash='#/proposals'")
        # Proposta avulsa
        page.wait_for_timeout(1500);page.evaluate("()=>{const b=document.createElement('button');b.dataset.sv407Standalone='';document.body.append(b);b.click();b.remove()}");page.wait_for_selector('#sv407-quote [data-sf-supplier=solfacil]')
        page.evaluate("""()=>{const f=document.querySelector('#sv407-quote'),e=f.elements;e.sizingMode.value='kwp';e.kwp.value=6.5;e.deliveryCity.value='Recife - PE';
          if(![...e.phases.options].some(o=>o.value==='Monofásico 220 V'))e.phases.add(new Option('Monofásico 220 V','Monofásico 220 V'));e.phases.value='Monofásico 220 V';e.fortlevSurface.value='group:fibro-madeira';
          const c=f.querySelector('[data-sv-grid-city]');if(c)c.required=false;f.querySelectorAll('[data-sv407-sizing] [required]').forEach(x=>{if(!x.value)x.required=false});e.fortlevSurface.dispatchEvent(new Event('change',{bubbles:true}))}""")
        page.click('#sv407-quote [data-sf-supplier=solfacil]');page.click('#sv407-quote [data-sv407-search]')
        try:page.wait_for_selector('#sv407-quote [name=kitId]',timeout=30000)
        except Exception:print(page.inner_text('[data-sv407-kits]'),queries[:1]);raise
        opts=page.locator('#sv407-quote [name=kitId] option').all_inner_texts();print(opts);assert len(opts)==3
        assert all(q['variables']['network_type']=='Monofásico' and q['variables']['structure_installation']=='Fibrocimento' for q in queries)
        if shots:page.locator('#sv407-quote [data-sv407-select]').screenshot(path=shots+'/avulsa.png')
        # Sem login na loja
        state['login']=False;page.click('#sv407-quote [data-sv407-search]');page.wait_for_function("document.querySelector('[data-sv407-kits]').innerText.includes('Entre na sua conta')",timeout=30000);state['login']=True
        # Construtor de propostas
        page.bring_to_front();page.click('#sv407-quote [data-act=close]')
        page.wait_for_timeout(300);page.evaluate("()=>{const b=document.createElement('button');b.dataset.v18='new-quote';document.body.append(b);b.click();b.remove()}")
        page.wait_for_selector('#v17-quote [data-sf-picker]',state='attached')
        assert page.get_attribute('#v17-quote [data-sf-picker]','data-value')=='solfacil'
        page.evaluate("""()=>{const f=document.querySelector('#v17-quote'),e=f.elements;e.sizingMode.value='kwp';e.kwp.value=6.5;e.deliveryCity.value='Recife - PE';
          if(![...e.phases.options].some(o=>o.value==='Monofásico 220 V'))e.phases.add(new Option('Monofásico 220 V','Monofásico 220 V'));e.phases.value='Monofásico 220 V';e.fortlevSurface.value='group:fibro-madeira';const j=f.querySelector('[data-v18=quote-jump][data-index="1"]');j.disabled=false;j.click()}""")
        page.wait_for_timeout(500)
        if not page.locator('#v17-quote [data-ft-quote-open]').count():page.click('#v17-quote [data-v21=kits]')
        page.wait_for_selector('#v17-quote [data-ft-quote-open]',timeout=30000)
        assert page.locator('#v17-quote [data-ft-quote-open]').count()==2
        if shots:(page.locator('#v17-quote [data-sf-picker]').scroll_into_view_if_needed(),page.screenshot(path=shots+'/construtor.png'))
        page.locator('#v17-quote [data-ft-quote-open]').first.click();page.wait_for_function("document.querySelector('#v17-cart').innerText.includes('Solfácil')")
        page.click('#v17-quote [data-sf-supplier=fortlev]');page.wait_for_function("!document.querySelector('#v17-cart').innerText.includes('Solfácil')")
        page.wait_for_function("!document.querySelector('#v17-quote [data-ft-quote-open]')&&!document.querySelector('.sv441-kit-loading')",timeout=30000)
        print('fortlev:',page.inner_text('#v17-quote [data-v21-kits]')[:160])
        # Sem a extensão: o CRM ensina a instalar e oferece o arquivo
        page.evaluate("delete document.documentElement.dataset.svSolfacil");page.click('#v17-quote [data-sf-supplier=solfacil]')
        page.wait_for_selector('#v17-quote .sf-install');assert page.get_attribute('.sf-install a[download]','href')=='/static/extensao-solfacil.zip'
        assert local.get('/static/extensao-solfacil.zip').content[:2]==b'PK'
        if shots:page.locator('.sf-install').scroll_into_view_if_needed();page.screenshot(path=shots+'/instalar.png')
        # Configurações > Integrações: situação da extensão e instalação
        page.goto(CRM+'/#/settings');page.reload();page.wait_for_selector('[data-sf-settings]');page.click('[data-sf-settings]');page.wait_for_selector('text=Extensão instalada neste navegador')
        if shots:page.screenshot(path=shots+'/config.png')
        page.reload();page.wait_for_selector('[data-sf-settings]');page.evaluate("delete document.documentElement.dataset.svSolfacil");page.click('[data-sf-settings]');page.wait_for_selector('#modal .sf-install a[download]')
        # Endereço obrigatório na documentação do contrato
        with server.SessionLocal() as db:
            org_id=db.query(server.Org).first().id;lead=server.Record(org_id=org_id,kind='leads',body=json.dumps({'name':'João Sem Endereço'}));db.add(lead);db.flush()
            con=server.Record(org_id=org_id,kind='contracts',body=json.dumps({'name':'Contrato João','leadId':lead.id,'value':1000}));db.add(con);db.commit();cid=con.id
        page.goto(CRM+'/#/adminops');page.reload();page.wait_for_timeout(2500)
        page.evaluate("id=>{const b=document.createElement('button');b.dataset.sv272Case=id;document.body.append(b);b.click();b.remove()}",cid)
        page.wait_for_selector('[data-address=cep]');assert 'Endereço do cliente' in page.inner_text('[data-sv276-pending]')
        if shots:page.locator('.sv-contract-address').scroll_into_view_if_needed();page.screenshot(path=shots+'/endereco.png')
        for k,v in {'cep':'50030-230','address':'Rua A, 10','city':'Recife','state':'PE'}.items():page.fill(f'[data-address={k}]',v)
        page.click('[data-sv272-action=save-all]');page.wait_for_function("!document.querySelector('[data-sv276-pending]').innerText.match(/Endereço do cliente|CEP do cliente|Cidade e estado/)",timeout=15000)
        assert page.input_value('[data-address=address]')=='Rua A, 10'
        assert not errors,errors
        ctx.close()
    uv.should_exit=True
print('OK')
