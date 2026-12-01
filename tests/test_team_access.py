import uuid
from fastapi.testclient import TestClient
from helpers_v5 import test_account as account
from test_v17 import record
import server

PASSWORD='Senha-temporaria-2026!'
NEW='Senha-pessoal-2026!'
def create(c,profile,**kw):
    email=uuid.uuid4().hex+'@example.org'
    r=c.post('/api/team',json={'name':'Colaborador','email':email,'password':PASSWORD,'profile':profile,**kw})
    assert r.status_code==201,r.text
    return r.json()['id'],email

def login(email,password=PASSWORD):
    c=TestClient(server.app)
    r=c.post('/api/auth/login',json={'email':email,'password':password});assert r.status_code==200,r.text
    c.headers['x-csrf-token']=r.json()['csrf']
    return c

def activate(email):
    c=login(email)
    assert c.get('/api/auth/me').json()['user']['access']['mustChangePassword']
    assert c.get('/api/r/leads').status_code==403
    assert c.post('/api/auth/change-password',json={'old':PASSWORD,'new':NEW}).status_code==200
    return c

def test_finance_profile_and_password_gate():
    owner,oid,_=account();other,_,_=account()
    uid,email=create(owner,'finance')
    c=activate(email)
    assert c.get('/api/r/transactions').status_code==200
    assert c.post('/api/r/transactions',json={'data':{'name':'Conta','type':'Saída','amount':100}}).status_code==201
    assert c.get('/api/r/engineering').status_code==403
    assert c.get('/api/prospect').status_code==403
    assert c.get('/api/export/my-data.json').status_code==403
    assert c.get('/api/integrations/status').status_code==403
    assert c.post('/api/team',json={'name':'Intruso','email':'x@example.org','password':PASSWORD,'role':'admin'}).status_code==403
    assert other.patch('/api/team/'+uid,json={'name':'Outro'}).status_code==404
    assert owner.get('/api/team').json()[-1]['lastAccess']
    assert owner.patch('/api/team/'+uid,json={'profile':'engineering'}).status_code==200
    assert c.get('/api/r/transactions').status_code==403
    assert c.get('/api/r/engineering').status_code==200

def test_custom_view_cannot_write_and_no_unmapped_api():
    owner,_,_=account()
    uid,email=create(owner,'seller',permissions={'commercial':1,'finance':1},actions=[])
    c=activate(email)
    assert c.get('/api/r/leads').status_code==200
    assert c.get('/api/r/transactions').status_code==200
    assert c.post('/api/r/leads',json={'data':{'name':'Novo'}}).status_code==403
    assert c.post('/api/v23/finance/x/settle',json={}).status_code==403
    assert c.get('/api/exports/leads.csv').status_code==403
    assert c.get('/api/v16/files').status_code==403
    assert c.get('/api/operations').status_code==403
    assert c.get('/api/auth/me').json()['user']['access']['permissions']['commercial']==1
    r=owner.post('/api/team/'+uid+'/reset-password',json={'password':'Outra-senha-2026!'})
    assert r.status_code==200,r.text
    assert c.get('/api/auth/me').status_code==401
    fresh=login(email,'Outra-senha-2026!')
    assert fresh.get('/api/auth/me').json()['user']['access']['mustChangePassword']

def test_admin_cannot_promote_or_edit_owner():
    owner,_,_=account()
    uid,email=create(owner,'admin')
    c=activate(email)
    r=c.post('/api/team',json={'name':'Outro admin','email':'a@example.org','password':PASSWORD,'profile':'admin'})
    assert r.status_code==403
    root=owner.get('/api/team').json()[0]['id']
    assert c.patch('/api/team/'+root,json={'name':'Alterado'}).status_code==403
