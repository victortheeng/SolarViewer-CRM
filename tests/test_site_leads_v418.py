from helpers_v5 import test_account as account
from fastapi.testclient import TestClient
from test_v17 import record
import server

def test_website_lead_ingestion_and_isolation(monkeypatch):
    from cryptography.fernet import Fernet
    monkeypatch.setattr(server,'FERNET',Fernet(Fernet.generate_key()))
    c,oid,_=account();other,other_id,_=account()
    setup=c.post('/api/v23/leads/site-integration',json={});assert setup.status_code==200,setup.text
    config=setup.json();assert c.get('/api/v23/leads/site-integration').json()['configured']
    assert 'token' not in c.get('/api/v23/leads/site-integration').json()
    public=TestClient(server.app)
    data={'externalId':'site-form-1','name':'Lead website','phone':'81999999999','city':'Recife','state':'PE','consumption':700}
    assert public.post(config['path'],json=data).status_code==403
    auth={'Authorization':'Bearer '+config['token']}
    assert public.post('/api/integrations/site/leads/'+other_id,json=data,headers=auth).status_code==403
    first=public.post(config['path'],json=data,headers=auth);assert first.status_code==201,first.text
    repeat=public.post(config['path'],json=data,headers=auth);assert repeat.json()=={'id':first.json()['id'],'duplicate':True}
    rows=c.get('/api/r/leads?trafficOnly=true').json();assert len(rows)==1
    assert rows[0]['source']=='Site' and rows[0]['consumption']==700 and not rows[0].get('firstMeeting')
    assert other.get('/api/r/leads?trafficOnly=true').json()==[]

def test_search_client_linked_records():
    c,_,_=account();other,_,_=account()
    lid=record(c,'leads',{'name':'Cliente Busca V418','source':'Internet'})
    pid=record(c,'proposals',{'leadId':lid,'kwp':5,'price':10000,'status':'Rascunho'})
    rows=c.get('/api/search',params={'q':'Cliente Busca V418'}).json()['results']
    assert {x['id'] for x in rows} >= {lid,pid}
    assert all(x.get('clientId')==lid for x in rows)
    assert any(x['id']==pid for x in c.get('/api/v23/leads/'+lid+'/related').json()['results'])
    assert other.get('/api/v23/leads/'+lid+'/related').status_code==404
