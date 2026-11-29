from datetime import date,timedelta
from fastapi.testclient import TestClient
import server
from helpers_v5 import admin_account,payment,test_account as make_account


def test_signup_requires_invite_and_no_self_approval():
    c=TestClient(server.app)
    assert c.post('/api/auth/signup',json={'company':'Solar','name':'Cliente','email':'abc@example.com','password':'SenhaSegura2026!'}).status_code==422
    assert c.post('/api/auth/signup',json={'invite':'a'*48,'name':'Cliente','email':'abc@example.com','password':'SenhaSegura2026!'}).status_code==403
    assert c.get('/api/platform/overview').status_code==401
    user,oid,_=make_account(active=False)
    assert user.get('/api/dashboard').status_code==402
    assert user.get('/api/platform/overview').status_code==401
    assert user.post('/api/platform/companies/'+oid+'/payment',json=payment()).status_code==401
    assert user.post('/api/billing/subscribe',json={}).status_code in (404,405)
    assert user.post('/api/billing/asaas/webhook',json={}).status_code in (404,405)


def test_invite_full_flow_and_single_use():
    a=admin_account();body=payment();r=a.post('/api/platform/invite',json=body);assert r.status_code==201,r.text
    inv=r.json();c=TestClient(server.app);payload={'invite':inv['invite'],'email':body['email'],'name':'Cliente','password':'MinhaSenhaNova2026!'}
    assert c.post('/api/auth/signup',json={**payload,'email':'outro@example.com'}).status_code==403
    r=c.post('/api/auth/signup',json=payload);assert r.status_code==201,r.text;c.headers['x-csrf-token']=r.json()['csrf']
    assert c.get('/api/auth/me').json()['accessGranted'] is True
    assert c.get('/api/dashboard').status_code==200
    assert TestClient(server.app).post('/api/auth/signup',json=payload).status_code==403
    assert a.get('/api/dashboard').status_code==401
    assert a.get('/api/platform/companies/'+inv['orgId']+'/history').json()['payments'][0]['amountCents']==9990
    assert c.get('/api/platform/overview').status_code==401
    assert a.post('/api/platform/companies/'+inv['orgId']+'/suspend').status_code==200
    assert c.get('/api/r/leads').status_code==402
    assert a.post('/api/platform/companies/'+inv['orgId']+'/resume').status_code==200
    assert c.get('/api/r/leads').status_code==200


def test_expiry_renewal_preserves_data_and_old_sandbox_ignored():
    a=admin_account();c,oid,_=make_account(active=False)
    with server.SessionLocal() as d:
        d.get(server.Org,oid).plan='pro';d.add(server.SaaSBilling(org_id=oid,plan='pro',external_id='sub_old_'+oid,customer_id='sandbox',status='ACTIVE'));d.commit()
    assert c.get('/api/dashboard').status_code==402
    assert a.post('/api/platform/companies/'+oid+'/payment',json=payment()).status_code==200
    assert c.post('/api/r/leads',json={'data':{'name':'Cliente preservado'}}).status_code==201
    with server.SessionLocal() as d:
        d.get(server.ManualSubscription,oid).valid_until=(date.fromisoformat(server.business_day())-timedelta(days=1)).isoformat();d.commit()
    assert c.get('/api/auth/me').json()['billingStatus']=='EXPIRED'
    assert c.get('/api/r/leads').status_code==402
    assert a.post('/api/platform/companies/'+oid+'/payment',json=payment()).status_code==200
    assert c.get('/api/r/leads').json()[0]['name']=='Cliente preservado'


def test_invite_reissue_and_suspension():
    a=admin_account();body=payment();r=a.post('/api/platform/invite',json=body).json();oid=r['orgId'];r2=a.post('/api/platform/companies/'+oid+'/invite').json()
    c=TestClient(server.app);payload={'email':body['email'],'name':'Pessoa','password':'SenhaSegura2026!','invite':r['invite']}
    assert c.post('/api/auth/signup',json=payload).status_code==403
    assert a.post('/api/platform/companies/'+oid+'/suspend').status_code==200
    assert c.post('/api/auth/signup',json={**payload,'invite':r2['invite']}).status_code==402
    assert a.post('/api/platform/companies/'+oid+'/resume').status_code==200
    assert c.post('/api/auth/signup',json={**payload,'invite':r2['invite']}).status_code==201


def test_admin_csrf_validation_and_contact():
    a=admin_account();csrf=a.headers.pop('x-csrf-token');assert a.post('/api/platform/invite',json=payment()).status_code==403;a.headers['x-csrf-token']=csrf
    assert a.post('/api/platform/invite',json=payment(amount='0')).status_code==422
    assert a.post('/api/platform/invite',json=payment(plan='fake')).status_code==422
    assert a.post('/api/platform/contact',json={'whatsapp':'+55 81 99999-9999','email':'contato@example.com'}).status_code==200
    assert TestClient(server.app).get('/api/public/contact').json()['whatsapp']=='5581999999999'
    assert a.post('/api/platform/logout').status_code==200
    assert a.get('/api/platform/overview').status_code==401


def test_invite_expiry_courtesy_and_no_password_exposure():
    a=admin_account();body=payment(amount='0',method='Cortesia');r=a.post('/api/platform/invite',json=body);assert r.status_code==201,r.text
    inv=r.json();oid=inv['orgId'];c=TestClient(server.app)
    with server.SessionLocal() as d:
        d.get(server.ClientInvite,oid).expires=server.utc()-timedelta(seconds=1);d.commit()
    payload={'invite':inv['invite'],'email':body['email'],'name':'Cliente teste','password':'MinhaSenhaNova2026!'}
    assert c.post('/api/auth/signup',json=payload).status_code==403
    overview=a.get('/api/platform/overview');assert overview.status_code==200
    assert inv['invite'] not in overview.text and 'password' not in overview.text and 'token_hash' not in overview.text
    assert c.get('/administracao').status_code==200
    assert 'Administração' in c.get('/administracao').text
    assert a.get('/api/platform/companies/'+oid+'/history').json()['payments'][0]['amountCents']==0
