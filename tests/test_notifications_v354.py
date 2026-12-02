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
