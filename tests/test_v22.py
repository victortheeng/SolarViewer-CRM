import json
from datetime import timedelta
from helpers_v5 import test_account as account, admin_account
from test_v19_stability import create
import server

def test_search_old_and_pagination():
    c,oid,_=account();other,_,_=account();create(other,'leads',{'name':'Cliente especial antigo externo'})
    with server.SessionLocal() as d:
        old=server.Record(org_id=oid,kind='leads',body=json.dumps({'name':'Cliente especial antigo'}),created=server.utc()-timedelta(days=10),updated=server.utc()-timedelta(days=10));d.add(old);d.flush();rid=old.id
        d.add_all([server.Record(org_id=oid,kind='leads',body=json.dumps({'name':f'Cliente comum {i}'})) for i in range(1600)]);d.commit()
    assert [x['id'] for x in c.get('/api/r/leads',params={'q':'especial','limit':1}).json()]==[rid]
    assert [x['id'] for x in c.get('/api/search',params={'q':'especial'}).json()['results']]==[rid]
    a=c.get('/api/r/leads',params={'limit':10}).json();b=c.get('/api/r/leads',params={'limit':10,'offset':10}).json();assert not {x['id'] for x in a}&{x['id'] for x in b}
    assert c.get('/api/dashboard').json()['moduleCounts']['leads']==1601

def test_tech_can_only_see_assigned_workorder_counts():
    c,oid,_=account();create(c,'workorders',{'name':'Outra OS','technician':'Outra pessoa'});create(c,'workorders',{'name':'Minha OS','technician':'Teste proprietário'})
    with server.SessionLocal() as d:
        d.query(server.User).filter_by(org_id=oid).one().role='technician';d.commit()
    assert c.get('/api/dashboard').json()['moduleCounts']['workorders']==1
    assert c.get('/api/module-summary/workorders').json()['metrics'][0]['value']==1

def test_diagnostics_requires_platform_admin():
    c,_,_=account();assert c.get('/api/platform/v22/diagnostics').status_code==401
    a=admin_account();r=a.get('/api/platform/v22/diagnostics');assert r.status_code==200,r.text
    assert r.json()['database']['status']=='ok';assert 'checks' in r.json();assert 'postgresql://' not in r.text

def test_city_search_and_location(monkeypatch,tmp_path):
    import municipios_v21,v21
    p=tmp_path/'municipios.csv';p.write_text('codigo_ibge,nome,latitude,longitude,capital,codigo_uf\n2611606,Recife,-8.05,-34.9,1,26\n2507507,João Pessoa,-7.1,-34.86,1,25\n',encoding='utf-8')
    monkeypatch.setattr(municipios_v21,'ROOT',tmp_path);(tmp_path/'data').mkdir();p.rename(tmp_path/'data'/'municipios.csv')
    c,_,_=account();r=c.get('/api/v22/municipalities',params={'uf':'PB','q':'joao'});assert r.status_code==200,r.text;assert r.json()['cities']==['João Pessoa']
    monkeypatch.setattr(v21,'fetch_power',lambda lat,lon:{'ANN':5.2,**{m:5 for m in v21.MONTHS}})
    r=c.post('/api/v22/irradiance',json={'city':'Recife','uf':'PE'});assert r.status_code==200,r.text;assert r.json()['hsp']==5.2 and r.json()['city']=='Recife'
    assert c.post('/api/v22/irradiance',json={'city':'Recife','uf':'PB'}).status_code==404

def test_payload_limit_and_health():
    c,_,_=account();r=c.post('/api/v21/bill/text',content=b'x'*(8*1024*1024+1),headers={'content-type':'application/json'});assert r.status_code==413
    assert c.get('/api/ready').json()['status']=='ok'

def test_inactive_session_does_not_revive():
    c,oid,_=account();r=c.post('/api/team',json={'name':'Vendedor','email':oid+'@example.org','password':'Teste-seguro-1234','role':'seller'});assert r.status_code==201,r.text
    from fastapi.testclient import TestClient
    s=TestClient(server.app);assert s.post('/api/auth/login',json={'email':oid+'@example.org','password':'Teste-seguro-1234'}).status_code==200
    uid=r.json()['id'];assert c.patch('/api/team/'+uid,json={'active':False}).status_code==200;assert c.patch('/api/team/'+uid,json={'active':True}).status_code==200
    assert s.get('/api/auth/me').status_code==401

def test_production_guard():
    from v22 import production_issues
    config={'PUBLIC_BASE_URL':'http://localhost:8000','COOKIE_SECURE':'false','REQUIRE_ADMIN_MFA':'false','DATABASE_URL':'sqlite:///./solarviewer.db','APP_ENCRYPTION_KEY':''}
    assert len(production_issues(config))==5
    from cryptography.fernet import Fernet
    assert not production_issues({'PUBLIC_BASE_URL':'https://crm.example.com','COOKIE_SECURE':'true','REQUIRE_ADMIN_MFA':'true','DATABASE_URL':'postgresql+psycopg://user:password@database/db','APP_ENCRYPTION_KEY':Fernet.generate_key().decode()})

def test_commercial_write_restricted_for_technician():
    c,oid,_=account();lid=create(c,'leads',{'name':'Cliente'})
    with server.SessionLocal() as d:
        d.query(server.User).filter_by(org_id=oid).one().role='technician';d.commit()
    assert c.patch('/api/r/leads/'+lid,json={'data':{'name':'Alterado'}}).status_code==403
    assert c.post('/api/r/proposals',json={'data':{'leadId':lid,'kwp':3,'price':100}}).status_code==403


def test_api_timing_does_not_expose_private_data():
    c,_,_=account()
    r=c.get('/api/dashboard')
    assert r.status_code==200,r.text
    timing=r.headers['server-timing']
    assert timing.startswith('app;dur=') and float(timing.split('=')[1])>=0
    assert 'no-store' in r.headers['cache-control']
