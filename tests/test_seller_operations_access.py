from pathlib import Path
import json
import subprocess
import uuid
from fastapi.testclient import TestClient
from helpers_v5 import test_account as account
import server

APP=(Path(__file__).resolve().parents[1]/'static/app.js').read_text(encoding='utf-8')
OPS=['engineering','homologations','purchases','deliveries','installations','workorders']
ROUTES=['operations',*OPS,'field','plants','maintenance','transactions','team','settings']
COMMERCIAL=['dashboard','insights','leads','pipeline','proposals','calendar','solarcalc','marketplace','prospecting','tasks']

def test_seller_navigation_and_direct_route_guard():
    source='\n'.join(l for l in APP.splitlines() if l.startswith(('const svSellerRestrictedRoutes=','function svModuleAllowed(','function v19Allowed(')))
    code=source+'\nconst session={user:{role:"seller"}};console.log(JSON.stringify('+json.dumps(ROUTES+COMMERCIAL)+'.map(x=>[x,v19Allowed(x)])));'
    result=dict(json.loads(subprocess.check_output(['node','-e',code],text=True)))
    assert all(not result[x] for x in ROUTES)
    assert all(result[x] for x in COMMERCIAL)
    modular_code=source+'\nconst session={user:{role:"seller"},moduleAccess:{modular:true,allowedRoutes:["dashboard","leads","transactions"]}};console.log(JSON.stringify('+json.dumps(ROUTES+COMMERCIAL)+'.map(x=>[x,v19Allowed(x)])));'
    modular=dict(json.loads(subprocess.check_output(['node','-e',modular_code],text=True)))
    assert {x for x,allowed in modular.items() if allowed}=={'dashboard','leads'}
    # The common route guard now applies role and module restrictions to every profile.
    assert "nextRoute==='access-unavailable'||!v19Allowed(nextRoute)" in APP
    assert "v19Allowed(k)&&Object.hasOwn(counts,k)" in APP
    assert "sources.filter(([k])=>v19Allowed(k))" in APP

def test_seller_cannot_read_write_export_or_search_operations():
    owner,oid,_=account()
    email=uuid.uuid4().hex+'@example.com'
    password='Teste-perfil-2026!'
    assert owner.post('/api/team',json={'name':'Vendedor teste','email':email,'password':password,'role':'seller'}).status_code==201
    # Fixtures use a temporary database; records are deliberately not linked to a real sale.
    import json as j
    with server.SessionLocal() as d:
        records={}
        for kind in OPS:
            r=server.Record(org_id=oid,kind=kind,body=j.dumps({'name':'RestricaoTeste obra'}))
            d.add(r);d.flush();records[kind]=r.id
        d.commit()
    with TestClient(server.app) as c:
        r=c.post('/api/auth/login',json={'email':email,'password':password})
        assert r.status_code==200
        c.headers['x-csrf-token']=r.json()['csrf']
        for kind,rid in records.items():
            assert owner.get('/api/r/'+kind).status_code==200
            for url in ['/api/r/'+kind,'/api/r/'+kind+'/'+rid,'/api/exports/'+kind+'.csv','/api/module-summary/'+kind]:
                assert c.get(url).status_code==403,url
            assert c.post('/api/r/'+kind,json={'data':{'name':'Bloqueado'}}).status_code==403
            assert c.patch('/api/r/'+kind+'/'+rid,json={'data':{'name':'Bloqueado'}}).status_code==403
            assert c.delete('/api/r/'+kind+'/'+rid).status_code==403
        assert c.get('/api/operations').status_code==403
        assert c.get('/api/advanced/field').status_code==403
        assert not c.get('/api/search',params={'q':'RestricaoTeste'}).json()['results']
        dash=c.get('/api/dashboard').json()
        assert not dash['recentInstallations'] and dash['installations']==0
        assert not set(OPS)&set(dash['moduleCounts'])
        assert not set(OPS)&set(c.get('/api/resources').json())
        assert c.get('/api/r/leads').status_code==200
        assert c.post('/api/r/leads',json={'data':{'name':'Lead comercial'}}).status_code==201
        for path in ['/api/r/proposals','/api/r/appointments','/api/v17/catalog','/api/prospect']:
            assert c.get(path).status_code==200,path

def test_seller_manual_kit_and_financial_fields_are_blocked():
    owner,oid,_=account()
    email=uuid.uuid4().hex+'@example.com';password='Teste-perfil-2026!'
    assert owner.post('/api/team',json={'name':'Vendedor kit','email':email,'password':password,'role':'seller'}).status_code==201
    with TestClient(server.app) as c:
        r=c.post('/api/auth/login',json={'email':email,'password':password});assert r.status_code==200
        c.headers['x-csrf-token']=r.json()['csrf']
        items=[{'equipmentId':'manual-test','quantity':1}]
        assert c.post('/api/v17/price-preview',json={'items':items}).status_code==403
        assert c.post('/api/v17/quotes',json={'kwp':3,'items':items,'commercialVersion':2}).status_code==403
        assert c.post('/api/fortlev/kits',json={'power':4.96,'phase':2,'voltage':'220','system':'On-grid','comparison':True,'panelCount':8}).status_code==403
    from commercial_access import redact
    assert redact({'price':100,'margin':10,'marginPct':10,'profit':10,'costBreakdown':{}})=={'price':100}

def test_service_proposal_uses_quote_prices_without_catalog_setup():
    c,_,_=account()
    r=c.post('/api/v17/service-proposals',json={'name':'Cliente serviço','city':'Recife','services':[{'name':'Limpeza de placas','unit':'placa','quantity':10,'saleUnitPrice':50}],'materials':[{'name':'Conector','unit':'unidade','quantity':2,'saleUnitPrice':15}]})
    assert r.status_code==201,r.text
    assert r.json()['price']==530
    q=c.get('/api/v17/quotes/'+r.json()['id']).json()
    assert q['services'][0]['saleUnitPrice']==50 and q['materials'][0]['total']==30
