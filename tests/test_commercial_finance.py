from helpers_v5 import test_account as account
from test_v17 import record

def test_commission_release_and_payment_are_idempotent_and_isolated():
    c,_,_=account();other,_,_=account()
    lid=record(c,'leads',{'name':'Cliente'})
    rid=record(c,'commissions',{'name':'Comissão teste','leadId':lid,'sellerId':'Vendedor','amount':250,'status':'Pendente'})
    url=f'/api/v23/commercial-finance/commissions/{rid}/release'
    assert other.post(url,json={}).status_code==404
    assert c.post(url,json={}).status_code==200
    assert c.post(url,json={}).status_code==200
    rows=c.get('/api/r/transactions').json()
    assert len(rows)==1 and rows[0]['amount']==250 and rows[0]['type']=='Saída'
    assert c.get('/api/v23/commercial-finance/commissions').json()['rows'][0]['state']=='Liberada'
    assert c.post(f"/api/v23/finance/{rows[0]['id']}/settle",json={'settledOn':'2020-01-01'}).status_code==200
    assert c.get('/api/v23/commercial-finance/commissions').json()['rows'][0]['state']=='Pago'
    assert c.post(url,json={}).status_code==200
    assert len(c.get('/api/r/transactions').json())==1

def test_financing_sale_splits_entry_and_bank_once():
    c,_,_=account()
    lid=record(c,'leads',{'name':'Cliente financiado'})
    eq=record(c,'equipment',{'name':'Painel','price':500,'stock':20})
    p={'leadId':lid,'kwp':5,'items':[{'equipmentId':eq,'quantity':10}],'commercialVersion':2,'pricingMode':'finance','systemType':'On-grid','sizingMode':'kwp','phases':'Monofásico','deliveryCity':'Recife - PE','roofType':'Cerâmico','bank':'Banco teste','entry':1000,'bankRate':1,'bankMonths':36}
    q=c.post('/api/v17/quotes',json=p);assert q.status_code==201,q.text
    rid=q.json()['id'];price=q.json()['price']
    url=f'/api/v23/proposals/{rid}/sold'
    for _ in range(2):
        r=c.post(url,json={});assert r.status_code==200,r.text
    rows=c.get('/api/v23/commercial-finance/financings').json()['rows']
    assert len(rows)==1
    x=rows[0];assert x['amount']==price-1000 and x['bank']=='Banco teste'
    tx=c.get('/api/r/transactions').json()
    assert len(tx)==2 and sum(z['amount'] for z in tx)==price
    assert c.post(f"/api/v23/finance/{x['transactionId']}/settle",json={'settledOn':'2020-01-01'}).status_code==200
    assert c.get('/api/v23/commercial-finance/financings').json()['rows'][0]['state']=='Liberado'
