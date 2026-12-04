from fastapi.testclient import TestClient
import server
from helpers_v5 import admin_account,payment,test_account as make_account

def invite(a,modules,seats=None):
    body=payment(modules=modules,seatLimit=seats)
    body.pop('plan')
    result=a.post('/api/platform/invite',json=body)
    assert result.status_code==201,result.text
    inv=result.json();c=TestClient(server.app)
    r=c.post('/api/auth/signup',json={'invite':inv['invite'],'email':body['email'],'name':'Cliente modular','password':'SenhaSegura2026!'})
    assert r.status_code==201,r.text
    c.headers['x-csrf-token']=r.json()['csrf']
    return c,inv['orgId']

def test_invite_selects_modules_and_blocks_direct_access():
    a=admin_account();c,oid=invite(a,['commercial'],2)
    access=c.get('/api/auth/me').json()['moduleAccess']
    assert access['modular'] and access['modules']==['commercial']
    assert access['seatLimit']==2
    assert 'proposals' in access['allowedRoutes'] and 'transactions' not in access['allowedRoutes']
    assert c.get('/api/r/leads').status_code==200
    assert c.get('/api/r/transactions').status_code==403
    assert c.get('/api/v23/finance').status_code==403
    assert c.get('/api/sv26/admin').status_code==403
    assert c.get('/api/operations').status_code==403
    assert c.get('/api/prospect').status_code==403
    assert c.get('/api/v16/chats').status_code==403
    assert c.get('/api/dashboard').status_code==200
    assert 'transactions' not in c.get('/api/resources').json()
    assert c.put('/api/platform/companies/'+oid+'/modules',json={'modules':['commercial','finance']}).status_code==401
    r=c.post('/api/r/leads',json={'data':{'name':'Cliente preservado'}});assert r.status_code==201,r.text
    assert a.put('/api/platform/companies/'+oid+'/modules',json={'modules':['commercial','finance'],'seatLimit':2}).status_code==200
    assert c.get('/api/r/transactions').status_code==200
    assert a.put('/api/platform/companies/'+oid+'/modules',json={'modules':[],'seatLimit':2}).status_code==200
    assert c.get('/api/r/leads').status_code==403
    assert c.get('/api/search?q=preservado').json()['results']==[]
    assert 'leads' not in c.get('/api/dashboard').json()['moduleCounts']
    assert a.put('/api/platform/companies/'+oid+'/modules',json={'modules':['commercial'],'seatLimit':2}).status_code==200
    assert c.get('/api/r/leads').json()[0]['name']=='Cliente preservado'
    renew=payment();renew.pop('plan')
    assert a.post('/api/platform/companies/'+oid+'/payment',json=renew).status_code==200
    assert c.get('/api/auth/me').json()['moduleAccess']['modules']==['commercial']

def test_dependencies_unknown_modules_legacy_and_billing():
    a=admin_account();body=payment(modules=['operations']);body.pop('plan')
    assert a.post('/api/platform/invite',json=body).status_code==422
    body['modules']=['invented']
    assert a.post('/api/platform/invite',json=body).status_code==422
    legacy,oid,_=make_account()
    assert legacy.get('/api/r/transactions').status_code==200
    assert legacy.get('/api/auth/me').json()['moduleAccess']['modular'] is False
    assert a.put('/api/platform/companies/'+oid+'/modules',json={'modules':['commercial']}).status_code==200
    assert legacy.get('/api/r/transactions').status_code==403
    assert a.post('/api/platform/companies/'+oid+'/suspend').status_code==200
    assert legacy.get('/api/r/leads').status_code==402
    assert a.post('/api/platform/companies/'+oid+'/resume').status_code==200
    assert legacy.get('/api/r/leads').status_code==200


def test_commercial_overview_without_finance_and_empty_account():
    a=admin_account();c,oid=invite(a,['commercial'])
    assert c.get('/api/advanced/overview').status_code==200
    report=c.get('/api/v21/report?start=2026-01-01&end=2026-12-31')
    assert report.status_code==200,report.text
    assert report.json()['finance'] is None
    assert c.post('/api/integrations/configure',json={}).status_code==403
    assert a.put('/api/platform/companies/'+oid+'/modules',json={'modules':[]}).status_code==200
    assert c.get('/api/r/tasks').status_code==200
    assert c.get('/api/team').status_code==200
    assert c.get('/api/r/leads').status_code==403
