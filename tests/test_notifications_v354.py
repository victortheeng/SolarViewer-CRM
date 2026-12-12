from helpers_v5 import test_account as account
from test_v17 import record
from datetime import date,timedelta
import uuid
from fastapi.testclient import TestClient
import server

def test_notice_read_persistence_and_isolation():
    a,oid,_=account();other,_,_=account()
    today=server.business_day();yesterday=(date.fromisoformat(today)-timedelta(days=1)).isoformat()
    record(a,'tasks',{'title':'Pendência teste','due':yesterday})
    record(a,'tasks',{'title':'Já concluída','due':today,'done':True})
    record(other,'tasks',{'title':'Outra empresa','due':today})
    res=a.get('/api/notifications');assert res.status_code==200,res.text
    rows=res.json()['items'];match=next(x for x in rows if x['title']=='Pendência teste')
    assert not match['read'] and match['priority']=='high'
    assert not any(x['title'] in ('Já concluída','Outra empresa') for x in rows)
    assert a.post('/api/notifications/read',json={'ids':[match['id']]}).status_code==200
    assert next(x for x in a.get('/api/notifications').json()['items'] if x['id']==match['id'])['read']
    assert not any(x['id']==match['id'] for x in other.get('/api/notifications').json()['items'])
    email=uuid.uuid4().hex+'@example.com'
    assert a.post('/api/team',json={'name':'Vendedor aviso','email':email,'password':'TesteAviso2026!','role':'seller'}).status_code==201
    with TestClient(server.app) as c:
        login=c.post('/api/auth/login',json={'email':email,'password':'TesteAviso2026!'});assert login.status_code==200
        c.headers['x-csrf-token']=login.json()['csrf']
        assert not any(x['id']==match['id'] for x in c.get('/api/notifications').json()['items'])
        record(c,'tasks',{'title':'Tarefa própria','due':today})
        assert any(x['title']=='Tarefa própria' for x in c.get('/api/notifications').json()['items'])


def test_personal_area_and_contract_handoff():
    from test_commercial_hierarchy import login
    from test_operations_workspace import sale
    owner,oid,_=account()
    with server.SessionLocal() as d:
        d.get(server.Org,oid).plan='pro';d.get(server.ManualSubscription,oid).plan='pro';d.commit()
    manager,mid=login(owner,'Supervisor avisos','manager')
    seller,sid=login(owner,'Vendedor avisos','seller',mid)
    admin,aid=login(owner,'Sonara teste','administrative')
    tech,tid=login(owner,'Técnico avisos','technician')
    today=server.business_day()
    lid=record(owner,'leads',{'name':'Contrato teste','owner':'Vendedor avisos'})
    eid=record(owner,'equipment',{'name':'Módulo','price':500,'stock':10})
    _,result=sale(owner,lid,eid)
    record(owner,'tasks',{'title':'Tarefa do vendedor','due':today,'assignedTo':'Vendedor avisos','leadId':lid})
    record(owner,'tasks',{'title':'Tarefa avulsa delegada','due':today,'assignedTo':'Vendedor avisos'})
    record(owner,'tasks',{'title':'Tarefa do técnico','due':today,'assignedTo':'Técnico avisos'})
    record(owner,'transactions',{'name':'Conta a pagar teste','type':'Saída','amount':100,'due':today})
    def inbox(c):
        r=c.get('/api/notifications');assert r.status_code==200,r.text
        return r.json()
    assert not any(x['category']=='Documentação' for x in inbox(seller)['items'])
    assert not any(x['category']=='Documentação' for x in inbox(manager)['items'])
    assert not any(x['category']=='Documentação' for x in inbox(admin)['items'])
    assert any(x['title']=='Tarefa do vendedor' for x in inbox(seller)['items'])
    assert any(x['title']=='Tarefa avulsa delegada' for x in inbox(seller)['items'])
    assert not any(x['title'] in ('Tarefa do vendedor','Tarefa avulsa delegada') for x in inbox(manager)['items'])
    assert any(x['title']=='Tarefa do técnico' for x in inbox(tech)['items'])
    assert {'Tarefa do técnico','Tarefa do vendedor','Tarefa avulsa delegada'} <= {x['title'] for x in inbox(owner)['items']}
    assert any(x['category']=='Documentação' for x in inbox(owner)['items'])
    other,_,_=account()
    assert not any(x['title'] in ('Tarefa do técnico','Tarefa do vendedor','Tarefa avulsa delegada') for x in inbox(other)['items'])
    assert any(x['category']=='Financeiro' for x in inbox(owner)['items'])
    assert not any(x['category']=='Financeiro' for x in inbox(manager)['items'])
    # Advance the test workflow; no real documents are used.
    with server.SessionLocal() as d:
        W=next(m.class_ for m in server.Base.registry.mappers if m.local_table.name=='sv272_admin_workflow')
        from sqlalchemy import select
        w=d.scalar(select(W).where(W.org_id==oid));assert w
        w.submitted=server.utc();d.commit()
    data=inbox(admin);notice=next(x for x in data['items'] if x['category']=='Documentação')
    assert 'Contrato' in notice['detail'] and data['pending']>=1
    assert not any(x['category']=='Documentação' for x in inbox(seller)['items'])
    assert not any(x['category']=='Documentação' for x in inbox(manager)['items'])
    assert any(x['id']==notice['id'] for x in inbox(owner)['items'])
    assert admin.post('/api/notifications/read',json={'ids':[notice['id']]}).status_code==200
    updated=inbox(admin);assert updated['pending']==data['pending']
    assert next(x for x in updated['items'] if x['id']==notice['id'])['read']
    assert not next(x for x in inbox(owner)['items'] if x['id']==notice['id'])['read']
