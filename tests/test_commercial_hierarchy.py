import uuid
from fastapi.testclient import TestClient
from helpers_v5 import test_account as account
import server

PASSWORD='EquipeTeste2026!'

def login(owner,name,role,supervisor=None):
    email=uuid.uuid4().hex+'@example.com'
    r=owner.post('/api/team',json={'name':name,'email':email,'password':PASSWORD,'role':role,'supervisorId':supervisor})
    assert r.status_code==201,r.text
    c=TestClient(server.app);a=c.post('/api/auth/login',json={'email':email,'password':PASSWORD})
    assert a.status_code==200,a.text;c.headers['x-csrf-token']=a.json()['csrf']
    return c,r.json()['id']

def test_team_isolation_and_costs():
    owner,oid,_=account()
    # Expand the test plan only; never modify production data.
    with server.SessionLocal() as d:
        d.get(server.Org,oid).plan='pro';d.get(server.ManualSubscription,oid).plan='pro';d.commit()
    gerente,gid=login(owner,'Gerente','admin')
    manager,mid=login(owner,'Supervisor A','manager')
    seller,sid=login(owner,'Vendedor A','seller',mid)
    manager2,mid2=login(owner,'Supervisor B','manager')
    other,otherid=login(owner,'Vendedor B','seller',mid2)
    a=seller.post('/api/r/leads',json={'data':{'name':'Cliente A','owner':'Vendedor B'}})
    b=other.post('/api/r/leads',json={'data':{'name':'Cliente B'}})
    assert a.status_code==b.status_code==201,(a.text,b.text)
    aid,bid=a.json()['id'],b.json()['id']
    assert a.json()['owner']=='Vendedor A'
    assert {x['id'] for x in seller.get('/api/r/leads').json()}=={aid}
    assert {x['id'] for x in manager.get('/api/r/leads').json()}=={aid}
    assert seller.get('/api/r/leads/'+bid).status_code==404
    assert manager.get('/api/r/leads/'+bid).status_code==404
    assert seller.patch('/api/r/leads/'+bid,json={'data':{'name':'Indevido'}}).status_code==404
    assert seller.get('/api/dashboard').json()['leads']==1
    assert manager.get('/api/dashboard').json()['leads']==1
    assert {x['id'] for x in manager2.get('/api/r/leads').json()}=={bid}
    assert manager2.get('/api/r/leads/'+aid).status_code==404
    assert seller.get('/api/v23/pipeline').status_code==200
    assert manager2.get('/api/v23/pipeline').status_code==200
    assert {x['id'] for x in owner.get('/api/r/leads').json()}=={aid,bid}
    assert 'Cliente B' not in seller.get('/api/exports/leads.csv').text
    assert not seller.get('/api/search',params={'q':'Cliente B'}).json()['results']
    assert owner.put('/api/v23/quote-rules',json={'maxDiscountPct':10,'marginPct':20,'logisticsCost':100}).status_code==200
    item=owner.post('/api/r/equipment',json={'data':{'name':'Módulo','kind':'Módulo','price':500,'cost':300,'stock':10,'power':600}})
    assert item.status_code==201,item.text
    iid=item.json()['id']
    assert 'price' not in seller.get('/api/r/equipment/'+iid).json()
    assert 'price' not in manager.get('/api/v17/catalog').json()[0]
    assert owner.get('/api/v17/catalog').json()[0]['price']==500
    assert 'marginPct' not in seller.get('/api/v23/quote-rules').json()
    assert 'logisticsCost' not in seller.get('/api/v23/quote-rules').json()
    assert 'logisticsCost' not in manager.get('/api/v23/quote-rules').json()
    assert seller.post('/api/v17/price-preview',json={'items':[{'equipmentId':iid,'quantity':1}]}).status_code==403
    # Use a stored supplier candidate, not a manual component, for the seller workflow.
    import json,time
    kid='ftk-'+uuid.uuid4().hex
    candidate={'id':kid,'name':'Kit oficial teste','module':'Módulo 600 Wp','inverter':'Microinversor 600 W','kind':'Kit','price':500,'stock':1,'power':600,'panels':1,'expiresAt':time.time()+900,'selection':{'power':.6,'phase':1,'voltage':'220','system':'On-grid','city':'Recife','surface':None},'components':[{'name':'Módulo 600 Wp','kind':'Módulo','quantity':1,'power':600},{'name':'Microinversor 600 W','kind':'Inversor','quantity':1,'power':600}]}
    with server.SessionLocal() as d:
        d.execute(server.Base.metadata.tables['fortlev_quote_candidate'].insert().values(id=kid,org_id=oid,body=json.dumps(candidate)));d.commit()
    assert 'price' in seller.post('/api/v17/price-preview',json={'items':[{'equipmentId':kid,'quantity':1}]}).json()
    quote={'leadId':aid,'kwp':.6,'items':[{'equipmentId':kid,'quantity':1}],'commercialVersion':2,'pricingMode':'cash','phases':'Monofásico 220 V','roofType':'Laje','deliveryCity':'Recife','sizingMode':'kwp','systemType':'On-grid','discountPct':1}
    assert seller.post('/api/v17/quotes',json=quote).status_code==403
    assert manager.post('/api/v17/quotes',json=quote).status_code==403
    quote['discountPct']=0
    for field in ('discount','extraDiscount'):
        assert seller.post('/api/v17/quotes',json={**quote,field:1}).status_code==403
    created=seller.post('/api/v17/quotes',json=quote)
    assert created.status_code==201,created.text
    qid=created.json()['id']
    q=seller.get('/api/v17/quotes/'+qid).json()
    assert 'cost' not in q and 'unitPrice' not in q['items'][0]
    assert 'costBreakdown' not in q
    assert owner.get('/api/v17/quotes/'+qid).json()['costBreakdown']['logistics']==100
    assert q['price']==750
    assert other.get('/api/v17/quotes/'+qid).status_code==404
    assert [x['id'] for x in seller.get('/api/r/proposals',params={'q':'Cliente A'}).json()]==[qid]
    assert seller.get('/api/r/proposals',params={'q':'Cliente B'}).json()==[]
    assert seller.get('/api/r/proposals',params={'q':'cost'}).json()==[]
    r=seller.post('/api/v17/quotes/'+qid+'/discount-request',json={'percent':1,'reason':'Negociação com cliente'})
    assert r.status_code==201,r.text
    rid=r.json()['id']
    assert not any(x['category']=='Descontos' for x in manager.get('/api/notifications').json()['items'])
    assert any(x['category']=='Descontos' and x['pending'] for x in gerente.get('/api/notifications').json()['items'])
    assert any(x['category']=='Descontos' and x['pending'] for x in owner.get('/api/notifications').json()['items'])
    assert not any(x['category']=='Descontos' for x in manager2.get('/api/notifications').json()['items'])
    assert seller.post('/api/v17/quotes/'+qid+'/share',json={}).status_code==409
    assert not other.get('/api/v17/discount-requests').json()
    assert not manager2.get('/api/v17/discount-requests').json()
    assert manager2.post('/api/v17/discount-requests/'+rid+'/decision',json={'approve':True}).status_code==403
    assert other.get('/api/v17/quotes/'+qid).status_code==404
    assert seller.post('/api/v17/discount-requests/'+rid+'/decision',json={'approve':True}).status_code==403
    assert manager.post('/api/v17/discount-requests/'+rid+'/decision',json={'approve':True}).status_code==403
    assert gerente.post('/api/v17/discount-requests/'+rid+'/decision',json={'approve':True}).status_code==200
    assert any('Desconto aprovado' in x['detail'] for x in seller.get('/api/notifications').json()['items'])
    assert any('Desconto aprovado' in x['detail'] and not x['pending'] for x in owner.get('/api/notifications').json()['items'])
    updated=seller.get('/api/v17/quotes/'+qid).json()
    assert updated['price']<q['price']
    assert owner.get('/api/v17/quotes/'+qid).json()['costBreakdown']['logistics']==100
    assert gerente.post('/api/v17/discount-requests/'+rid+'/decision',json={'approve':True}).status_code==409

    rejected=seller.post('/api/v17/quotes/'+qid+'/discount-request',json={'percent':2,'reason':'Segunda negociação'})
    assert rejected.status_code==201,rejected.text
    decision=owner.post('/api/v17/discount-requests/'+rejected.json()['id']+'/decision',json={'approve':False,'reason':'Fora da negociação'})
    assert decision.status_code==200,decision.text
    assert decision.json()['status']=='rejected'
    assert seller.get('/api/v17/quotes/'+qid).json()['price']==updated['price']
