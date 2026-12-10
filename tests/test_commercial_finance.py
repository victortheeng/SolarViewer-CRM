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

def test_existing_credit_is_reused_and_bank_registry_is_private():
    c,_,_=account();other,_,_=account()
    b=c.post('/api/v23/commercial-finance/banks',json={'name':'Banco Solar'})
    assert b.status_code==201,b.text
    assert c.post('/api/v23/commercial-finance/banks',json={'name':'Banco Solar'}).json()['id']==b.json()['id']
    assert len(c.get('/api/v23/commercial-finance/banks').json())==1
    assert other.get('/api/v23/commercial-finance/banks').json()==[]
    lid=record(c,'leads',{'name':'Cliente'})
    eq=record(c,'equipment',{'name':'Painel','price':500,'stock':20})
    p={'leadId':lid,'kwp':5,'items':[{'equipmentId':eq,'quantity':10}],'commercialVersion':2,'pricingMode':'finance','systemType':'On-grid','sizingMode':'kwp','phases':'Monofásico','deliveryCity':'Recife - PE','roofType':'Cerâmico','bank':'Banco simulado','entry':1000,'bankRate':1,'bankMonths':36}
    q=c.post('/api/v17/quotes',json=p);assert q.status_code==201,q.text
    rid=q.json()['id'];price=q.json()['price']
    data={'name':'Crédito efetivo','leadId':lid,'proposalId':rid,'bank':'Banco Solar','amount':price-1500,'status':'Pendente','installments':48,'rate':1.2}
    fid=record(c,'financings',data)
    assert c.post('/api/r/financings',json={'data':data}).status_code==409
    assert c.post(f'/api/v23/commercial-finance/financings/{fid}/status',json={'status':'Aprovado'}).status_code==200
    assert c.get(f'/api/r/leads/{lid}').json()['pipelinePhase']=='finance-approved'
    sale=c.post(f'/api/v23/proposals/{rid}/sold',json={});assert sale.status_code==200,sale.text
    assert sale.json()['financings']==fid
    x=c.get('/api/v23/commercial-finance/financings').json()['rows']
    assert len(x)==1 and x[0]['bank']=='Banco Solar' and x[0]['entry']==1500
    tx=c.get('/api/r/transactions').json()
    assert len(tx)==2 and sum(y['amount'] for y in tx)==price
    assert c.patch('/api/r/transactions/'+x[0]['transactionId'],json={'data':{'amount':1}}).status_code==409

def test_fixed_seller_rule_and_release_after_receipt():
    c,_,_=account()
    r=c.put('/api/v23/commercial-finance/rules',json={'sellerId':'Teste proprietário','mode':'fixed','value':175,'releaseAfterReceipt':True})
    assert r.status_code==200,r.text
    lid=record(c,'leads',{'name':'Cliente'})
    eq=record(c,'equipment',{'name':'Painel','price':500,'stock':10})
    q=c.post('/api/v17/quotes',json={'leadId':lid,'kwp':3,'items':[{'equipmentId':eq,'quantity':4}]})
    assert q.status_code==201,q.text
    sale=c.post('/api/v23/proposals/'+q.json()['id']+'/sold',json={})
    assert sale.status_code==200,sale.text
    cid=sale.json()['commissions'];tid=sale.json()['transactions']
    x=c.get('/api/v23/commercial-finance/commissions').json()['rows'][0]
    assert x['amount']==175 and x['releaseAfterReceipt']
    url=f'/api/v23/commercial-finance/commissions/{cid}/release'
    assert c.post(url,json={}).status_code==409
    assert c.post('/api/v23/finance/'+tid+'/settle',json={'settledOn':'2020-01-01'}).status_code==200
    assert c.post(url,json={}).status_code==200
    assert c.get('/api/v23/finance').json()['payable']==175


def test_independent_proposal_credit():
    c,_,_=account();other,_,_=account()
    lid=record(c,'leads',{'name':'Cliente'})
    eq=record(c,'equipment',{'name':'Painel','price':500,'stock':20})
    q=c.post('/api/v17/quotes',json={'leadId':lid,'kwp':5,'items':[{'equipmentId':eq,'quantity':10}],'commercialVersion':2,'pricingMode':'cash','systemType':'On-grid','phases':'Monofásico','deliveryCity':'Recife - PE','roofType':'Cerâmico'})
    assert q.status_code==201,q.text
    pid=q.json()['id'];price=q.json()['price'];url=f'/api/v17/quotes/{pid}/financing'
    data={'bank':'Banco Solar','amount':price-1000,'installments':48,'rate':1.2}
    assert other.post(url,json=data).status_code==404
    r=c.post(url,json=data);assert r.status_code==201,r.text
    fid=r.json()['id']
    assert c.post(url,json=data).status_code==409
    assert c.post(f'/api/v23/commercial-finance/financings/{fid}/status',json={'status':'Aprovado'}).status_code==200
    result=c.post(f'/api/v23/proposals/{pid}/sold',json={});assert result.status_code==200,result.text
    assert result.json()['financings']==fid
    assert sum(x['amount'] for x in c.get('/api/r/transactions').json())==price
