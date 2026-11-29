import os, time, base64, secrets
from datetime import timedelta,date
from fastapi.testclient import TestClient
from sqlalchemy import select
from cryptography.fernet import Fernet
import server
from helpers_v5 import test_account as account
from security_v15 import code

def create(c,k,data):
    r=c.post('/api/r/'+k,json={'data':data});assert r.status_code==201,r.text;return r.json()['id']

def test_groq_quota_and_data_minimization(monkeypatch):
    monkeypatch.setenv('AI_PROVIDER','groq');monkeypatch.setenv('GROQ_API_KEY','mock-key');monkeypatch.setenv('AI_REQUEST_LIMIT_PER_COMPANY','1');monkeypatch.setenv('GROQ_DAILY_REQUEST_LIMIT','1000')
    prompts=[]
    async def fake(prompt):prompts.append(prompt);return 'Resposta de teste'
    monkeypatch.setattr(server,'groq_response',fake)
    c,_,_=account();lead=create(c,'leads',{'name':'Nome secreto','email':'privado@example.org','notes':'anotação privada','stage':'Proposta','kwp':5})
    r=c.post('/api/ai/draft',json={'task':'sales','leadId':lead,'includeLeadData':True,'includeMetrics':True});assert r.status_code==200,r.text;assert r.json()['provider']=='groq';assert r.json()['requestsRemaining']==0
    assert 'Nome secreto' not in prompts[0] and 'privado@example.org' not in prompts[0] and 'anotação privada' not in prompts[0] and 'Proposta' in prompts[0]
    assert c.post('/api/ai/draft',json={'task':'chat'}).status_code==429;assert len(prompts)==1
    monkeypatch.setenv('GROQ_DAILY_REQUEST_LIMIT','0');other,_,_=account();assert other.post('/api/ai/draft',json={'task':'chat'}).status_code==429;assert len(prompts)==1

def test_solar_and_report():
    c,_,_=account();data={'consumption':500,'hsp':4.5,'lossPercent':20,'moduleWatts':550,'tariff':.9,'investment':20000,'compensatedPercent':80,'monthlyFixed':0}
    r=c.post('/api/advanced/solar',json=data);assert r.status_code==200,r.text;assert r.json()['panels']==9 and r.json()['monthlySavings']==360
    assert c.post('/api/advanced/solar',json={**data,'lossPercent':100}).status_code==422
    l=create(c,'leads',{'name':'Follow-up','stage':'Proposta','next_contact':'2020-01-01'});create(c,'notes',{'content':'Histórico','leadId':l});create(c,'transactions',{'name':'Venda','amount':200,'type':'Entrada','due':'2020-01-01'})
    assert c.get('/api/advanced/overview').json()['counts']['followups']==1
    assert c.get('/api/advanced/timeline/'+l).json()['events'][0]['title']=='Histórico'
    other,_,_=account();assert other.get('/api/advanced/timeline/'+l).status_code==404

def test_portal_scope_revoke_support():
    c,_,_=account();l=create(c,'leads',{'name':'Um'});l2=create(c,'leads',{'name':'Dois'});create(c,'installations',{'leadId':l,'name':'Projeto público','notes':'Não divulgar'});create(c,'installations',{'leadId':l2,'name':'Projeto privado'})
    r=c.post('/api/advanced/portal-links',json={'leadId':l,'days':30});assert r.status_code==201,r.text;data=r.json();token=data['path'].split('#')[1];guest=TestClient(server.app);h={'x-portal-token':token}
    view=guest.get('/api/portal/view',headers=h);assert view.status_code==200 and 'Projeto público' in view.text and 'Projeto privado' not in view.text and 'Não divulgar' not in view.text
    assert guest.get('/api/r/leads',headers=h).status_code==401
    assert guest.post('/api/portal/support',headers=h,json={'message':'Preciso de ajuda'}).status_code==200
    assert c.get('/api/r/tasks').json()[0]['leadId']==l
    other,_,_=account();assert other.delete('/api/advanced/portal-links/'+data['id']).status_code==404
    assert c.delete('/api/advanced/portal-links/'+data['id']).status_code==200;assert guest.get('/api/portal/view',headers=h).status_code==401

def test_field_and_csv():
    c,_,_=account();order=create(c,'workorders',{'name':'OS'});checks=c.get('/api/advanced/field').json()['checks'];assert c.post('/api/advanced/field/'+order,json={'checklist':[],'complete':True,'result':'ok'}).status_code==422
    assert c.post('/api/advanced/field/'+order,json={'checklist':checks,'complete':True,'result':'Entrega'}).status_code==200;assert c.get('/api/r/workorders/'+order).json()['status']=='Concluída'
    plant=create(c,'plants',{'name':'Usina'});data={'plantId':plant,'source':'Deye','csvText':'data;geracao_kwh;esperado_kwh\n2020-01-01;10;30\n2020-01-02;30;30\n'};r=c.post('/api/advanced/readings-import',json=data);assert r.status_code==200,r.text;assert r.json()=={'added':2,'skipped':0,'alerts':1};assert c.post('/api/advanced/readings-import',json=data).json()['skipped']==2
    other,_,_=account();assert other.post('/api/advanced/readings-import',json=data).status_code==404

def test_mfa_replay(monkeypatch):
    f=Fernet(Fernet.generate_key());monkeypatch.setattr(server,'FERNET',f);secret=base64.b32encode(secrets.token_bytes(20)).decode();email=secrets.token_hex(6)+'@example.org';password='Admin-seguro-teste-2026!'
    with server.SessionLocal() as d:
        a=server.PlatformAdmin(email=email,password=server.PH.hash(password));d.add(a);d.flush();d.add(server.AdminMFA(admin_id=a.id,secret=f.encrypt(secret.encode()).decode(),last_step=-1));d.commit()
    c=TestClient(server.app);payload={'email':email,'password':password};assert c.post('/api/platform/login',json=payload).status_code==401
    payload['otp']=code(secret,int(time.time())//30);assert c.post('/api/platform/login',json=payload).status_code==200;assert c.post('/api/platform/login',json=payload).status_code==401

def test_password_reset_one_use(monkeypatch):
    import advanced,re
    c,oid,email=account();monkeypatch.setenv('SMTP_HOST','fake');monkeypatch.setenv('SMTP_FROM','crm@example.org')
    sent=[]
    class SMTP:
        def __init__(self,*a,**k):pass
        def __enter__(self):return self
        def __exit__(self,*a):pass
        def starttls(self,**k):pass
        def login(self,*a):pass
        def send_message(self,m):sent.append(m)
    monkeypatch.setattr(advanced.smtplib,'SMTP',SMTP)
    guest=TestClient(server.app);assert guest.post('/api/auth/request-reset',json={'email':email}).status_code==200
    assert sent[0].get_content_type()=='multipart/alternative'
    plain=sent[0].get_body(preferencelist=('plain',)).get_content();html=sent[0].get_body(preferencelist=('html',)).get_content()
    token=re.search(r'token=([\w-]+)',plain).group(1)
    assert 'Redefinir minha senha' in html and '30 minutos' in html and 'token='+token in html
    payload={'token':token,'password':'OutraSenhaSegura2026!'}
    assert guest.post('/api/auth/reset-password',json=payload).status_code==200
    assert guest.post('/api/auth/reset-password',json=payload).status_code==400
    assert c.get('/api/auth/me').status_code==401
    assert guest.post('/api/auth/login',json={'email':email,'password':payload['password']}).status_code==200
