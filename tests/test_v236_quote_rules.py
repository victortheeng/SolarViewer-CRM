from helpers_v5 import test_account as account
from test_v17 import record

def test_company_pricing_and_parameter_snapshot():
    c,_,_=account();other,_,_=account()
    assert not c.get('/api/v23/quote-rules').json()['configured']
    rules={'labor':1000,'expenses':200,'marginPct':20,'cashDiscount':10,'financeMonths':12,'financeRate':0,'financeEntry':20}
    assert c.put('/api/v23/quote-rules',json=rules).status_code==200
    assert other.get('/api/v23/quote-rules').json()['labor']==0
    lead=record(c,'leads',{'name':'Cliente'})
    eq=record(c,'equipment',{'name':'Painel','price':500,'stock':20})
    p={'leadId':lead,'kwp':5.5,'items':[{'equipmentId':eq,'quantity':10}],'pricingMode':'cash','systemType':'On-grid','sizingMode':'kwp','phases':'Monofásico','deliveryCity':'Recife - PE','roofType':'Cerâmico','labor':0,'marginPct':0,'discount':0}
    r=c.post('/api/v17/quotes',json=p);assert r.status_code==201,r.text
    q=c.get('/api/v17/quotes/'+r.json()['id']).json();assert q['price']==6975 and q['discount']==775 and q['labor']==1000 and q['roofType']=='Cerâmico'
    r=c.post('/api/v17/quotes',json={**p,'pricingMode':'finance'});assert r.status_code==201,r.text
    assert r.json()['price']==7750 and '12x de R$ 516.67' in r.json()['paymentTerms']
    assert c.put('/api/v23/quote-rules',json={'marginPct':100}).status_code==422
    assert c.get('/api/v17/quotes/'+q['id']).json()['price']==6975

def test_suggestion_system_type():
    c,_,_=account()
    record(c,'equipment',{'name':'Módulo','kind':'Módulo','power':550,'price':500,'stock':30})
    record(c,'equipment',{'name':'Inversor normal','kind':'Inversor','power':5000,'price':3000,'stock':2})
    record(c,'equipment',{'name':'Inversor híbrido','kind':'Inversor','power':5000,'price':6000,'stock':2})
    for system,name in [('On-grid','Inversor normal'),('Off-grid / Híbrido','Inversor híbrido')]:
        x=c.post('/api/v21/kits/suggest',json={'kwp':5.5,'systemType':system});assert x.status_code==200,x.text
        assert len(x.json()['options'])==1 and x.json()['options'][0]['inverter']==name
