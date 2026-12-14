import json,uuid
from decimal import Decimal,ROUND_HALF_UP
from fastapi.testclient import TestClient
from cryptography.fernet import Fernet
import server
from helpers_v5 import test_account
from test_v17 import record

def test_v431_financing_workflow(monkeypatch):
    monkeypatch.setattr(server,'FERNET',Fernet(Fernet.generate_key()))
    owner,oid,_=test_account();foreign,_,_=test_account()
    def actor(role,name):
        email=uuid.uuid4().hex+'@example.com';password='Financing-test-2026!'
        with server.SessionLocal() as d:
            d.add(server.User(org_id=oid,name=name,email=email,password=server.PH.hash(password),role=role));d.commit()
        c=TestClient(server.app);r=c.post('/api/auth/login',json={'email':email,'password':password});assert r.status_code==200,r.text;c.headers['x-csrf-token']=r.json()['csrf'];return c
    seller=actor('seller','Vendedor financiamento')
    other=actor('seller','Outro vendedor')
    admin=actor('administrative','Administrativo financiamento')
    assert owner.put('/api/v23/quote-rules',json={'financeServicePct':9}).status_code==200
    sel={'power':4.96,'consume':640,'phase':1,'voltage':'220','city':'Recife - PE','surface':'','system':'On-grid','roofType':'Cerâmico'}
    kit=owner.post('/api/fortlev/custom-kit',json={'external':True,'selection':sel,'items':[{'id':'m','name':'Painel 620 Wp','kind':'Módulo','quantity':8,'manualPrice':320},{'id':'i','name':'Inversor 5 kW','kind':'Inversor','quantity':1,'manualPrice':1400}]})
    assert kit.status_code==200,kit.text
    items=[{'equipmentId':kit.json()['id'],'quantity':1}]
    base={'items':items,'roofType':'Cerâmico'}
    cash=seller.post('/api/v17/price-preview',json={**base,'pricingMode':'cash'});assert cash.status_code==200,cash.text
    finance=seller.post('/api/v17/price-preview',json={**base,'pricingMode':'finance'});assert finance.status_code==200,finance.text
    expected=float((Decimal(str(cash.json()['price']))+(Decimal(str(cash.json()['price']))-Decimal('3960'))*Decimal('.09')).quantize(Decimal('.01'),rounding=ROUND_HALF_UP))
    assert finance.json()['price']==expected
    batch=seller.post('/api/v17/price-preview/batch',json={'kitIds':[kit.json()['id'],kit.json()['id']],'roofType':'Cerâmico'})
    assert batch.status_code==200,batch.text
    assert batch.json()=={kit.json()['id']:cash.json()['price']}
    pref=owner.get('/api/solar-financing-settings');assert pref.status_code==200,pref.text
    assert pref.json()['yellow']==2
    payload={'yellow':3,'red':7,'greenColor':'#11aa44','yellowColor':'#cc9900','redColor':'#bb1122'}
    assert seller.put('/api/solar-financing-settings',json=payload).status_code==403
    assert admin.put('/api/solar-financing-settings',json=payload).status_code==403
    assert owner.put('/api/solar-financing-settings',json={**payload,'red':2}).status_code==422
    assert owner.put('/api/solar-financing-settings',json=payload).status_code==200
    assert admin.get('/api/solar-financing-settings').json()['red']==7
    assert foreign.get('/api/solar-financing-settings').json()['red']==5

    lead=record(seller,'leads',{'name':'Cliente financiamento'})
    q=seller.post('/api/v17/quotes',json={**base,'leadId':lead,'kwp':4.96,'consumption':640,'commercialVersion':2,'pricingMode':'finance','financePending':True,'deferredFinance':True,'customerPricing':True,'systemType':'On-grid','sizingMode':'kwh','phases':'Monofásico 220 V','deliveryCity':'Recife - PE'})
    assert q.status_code==201,q.text
    pid=q.json()['id'];detail=seller.get('/api/v17/quotes/'+pid).json()
    sale='/api/v23/proposals/'+pid+'/sold'
    assert seller.post(sale,json={}).status_code==409
    assert other.post(sale,json={}).status_code==404
    assert foreign.post(sale,json={}).status_code==404
    assert seller.post('/api/v17/quotes/'+pid+'/handoff',json={}).status_code==403
    assert detail['price']==detail['customerTotal']==detail['financeOfferTotal']==expected
    assert owner.put('/api/v23/quote-rules',json={'financeServicePct':15}).status_code==200
    assert seller.get('/api/v17/quotes/'+pid).json()['financeOfferTotal']==expected
    url='/api/solar-financing/'+pid
    data={'applicants':[{'birthDate':'1990-02-10','cpf':'529.982.247-25'},{'birthDate':'1992-05-01','cpf':'111.444.777-35'}]}
    assert other.post(url,json=data).status_code==404
    assert seller.post(url,json={'applicants':[{'birthDate':'1990-01-01','cpf':'00000000000'}]}).status_code==422
    result=seller.post(url,json=data);assert result.status_code==201,result.text
    assert seller.post(sale,json={}).status_code==409
    assert result.json()['requestedAmount']==expected
    assert seller.post(url,json=data).status_code==409
    assert other.get(url).status_code==404 and foreign.get(url).status_code==404
    assert seller.get('/api/solar-financing').status_code==403
    assert seller.get(url).json()['applicants'][0]['cpf']=='***.***.***-25'
    assert len(admin.get('/api/solar-financing').json())==1
    assert admin.get(url).json()['applicants'][0]['cpf']=='52998224725'
    assert admin.get('/api/v17/quotes/'+pid).status_code==403
    assert seller.patch(url,json={'status':'Aprovado'}).status_code==403
    with server.SessionLocal() as d:
        from sqlalchemy import select
        table=server.Base.metadata.tables['sv431_solar_financing']
        row=d.execute(select(table).where(table.c.id==pid)).mappings().one()
        assert '52998224725' not in row['applicants'] and '1990-02-10' not in row['body']
    # Additional applicants are accepted without overwriting earlier records.
    extra={'applicants':[{'birthDate':'1991-03-01','cpf':'12345678909'}]}
    assert seller.post(url,json=extra).status_code==201
    assert seller.get(url).json()['applicantCount']==3
    assert seller.post(url,json=extra).status_code==409
    assert other.post(url,json=extra).status_code==404
    assert admin.patch(url,json={'status':'Recusado','notes':'Crédito não aprovado'}).status_code==200
    summary='/api/solar-financing/dashboard-summary'
    assert next(x for x in seller.get(summary).json() if x['id']==pid)['status']=='Recusado'
    assert not any(x['id']==pid for x in other.get(summary).json())
    assert seller.post(url,json=extra).status_code==201
    assert seller.get(url).json()['status']=='Em análise'
    assert seller.get(url).json()['applicantCount']==3
    assert len(admin.get(url).json()['applicants'])==3
    assert admin.patch(url,json={'status':'Em análise'}).status_code==200
    approval={'status':'Aprovado','approvedIndex':1,'approvedName':'Pessoa Teste B','bank':'Banco teste','amount':expected,'installments':60,'installmentValue':250,'graceDays':30}
    r=admin.patch(url,json=approval);assert r.status_code==200,r.text
    assert r.json()['approvedName']=='Pessoa Teste B'
    assert admin.patch(url,json=approval).status_code==409
    assert seller.post(url,json=extra).status_code==409
    pdf=admin.get(url+'/report');assert pdf.status_code==200,pdf.text[:300];assert pdf.content.startswith(b'%PDF')
    assert seller.get(url+'/report').status_code==403
    fin=owner.get('/api/r/financings').json()
    assert len(fin)==1 and fin[0]['proposalId']==pid and fin[0]['status']=='Aprovado'
    assert owner.get('/api/r/transactions').json()==[]
    for _ in range(2):
        result=seller.post(sale,json={})
        assert result.status_code==200,result.text
        assert result.json()=={'ok':True}
    assert seller.get('/api/r/leads/'+lead).json()['stage']=='Fechado'
    assert seller.get('/api/v17/quotes/'+pid).json()['status']=='Vendida'
    assert seller.get('/api/r/transactions').status_code==403
    assert len(owner.get('/api/r/contracts').json())==1
    assert len(owner.get('/api/r/transactions').json())==1
