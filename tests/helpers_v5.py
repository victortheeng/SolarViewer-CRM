import uuid
from datetime import date,timedelta
from fastapi.testclient import TestClient
import server

def test_account(name='Empresa teste',active=True,password='S3nhasupersegura2026!'):
    suffix=uuid.uuid4().hex[:12];email=suffix+'@example.com'
    with server.SessionLocal() as d:
        org=server.Org(name=name+' '+suffix,slug='teste-'+suffix,plan='starter' if active else 'pending');d.add(org);d.flush()
        user=server.User(org_id=org.id,name='Teste proprietário',email=email,password=server.PH.hash(password),role='owner');d.add(user)
        if active:d.add(server.ManualSubscription(org_id=org.id,plan='starter',status='ACTIVE',valid_until=(date.fromisoformat(server.business_day())+timedelta(days=90)).isoformat()))
        d.commit();oid=org.id
    c=TestClient(server.app);r=c.post('/api/auth/login',json={'email':email,'password':password});assert r.status_code==200,r.text;c.headers['x-csrf-token']=r.json()['csrf'];return c,oid,email

def admin_account():
    email=uuid.uuid4().hex+'@admin.example';password='Admin-seguro-teste-2026!'
    with server.SessionLocal() as d:d.add(server.PlatformAdmin(email=email,password=server.PH.hash(password)));d.commit()
    c=TestClient(server.app);r=c.post('/api/platform/login',json={'email':email,'password':password});assert r.status_code==200,r.text;c.headers['x-csrf-token']=r.json()['csrf'];return c

def payment(**kwargs):
    today=date.fromisoformat(server.business_day());return {'plan':'pro','amount':'99.90','paidOn':today.isoformat(),'validUntil':(today+timedelta(days=30)).isoformat(),'method':'Pix','reference':'teste','company':'Integradora teste','email':uuid.uuid4().hex+'@gmail.com',**kwargs}
