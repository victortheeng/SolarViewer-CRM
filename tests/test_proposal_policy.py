from helpers_v5 import test_account as account
from test_v17 import record
from proposal_policy import estimate_generation, estimate_area, short_equipment, allowed_brand

def test_reference_estimates_and_names():
    assert estimate_generation(6.2)==800
    assert estimate_area(10)==28
    assert short_equipment({'kind':'Módulo','name':'MÓDULO RONMA 620W BIFACIAL N-TYPE EF. 23% FIBRA DE VIDRO - CABO CURTO (RM620W-182R/132TB)'})=='Módulo Ronma 620W bifacial'
    assert not allowed_brand({'name':'MÓDULO RONMA 620W','brand':''},['Ronma'])

def test_company_policy_isolated_and_author_automatic():
    c,_,_=account();other,_,_=account()
    policy={'excludedBrands':['Ronma'],'regionalPhases':{'PE':['Monofásico 220 V','Trifásico 220/380 V']}}
    r=c.put('/api/proposal-policy',json=policy);assert r.status_code==200,r.text
    assert other.get('/api/proposal-policy').json()['excludedBrands']==[]
    lid=record(c,'leads',{'name':'Cliente'})
    e=record(c,'equipment',{'name':'Módulo Ronma 620W','kind':'Módulo','brand':'Ronma','power':620,'price':500,'stock':20})
    good=record(c,'equipment',{'name':'Módulo Outra 620W','kind':'Módulo','brand':'Outra','power':620,'price':500,'stock':20})
    p={'leadId':lid,'kwp':6.2,'commercialVersion':2,'pricingMode':'cash','systemType':'On-grid','sizingMode':'kwp','phases':'Monofásico 220 V','deliveryCity':'Recife - PE','roofType':'Metálico','sellerName':'Outro vendedor','items':[{'equipmentId':e,'quantity':10}]}
    assert c.post('/api/v17/quotes',json=p).status_code==422
    p['items']=[{'equipmentId':good,'quantity':10}]
    assert c.post('/api/v17/quotes',json={**p,'phases':'Monofásico 127 V'}).status_code==422
    r=c.post('/api/v17/quotes',json=p);assert r.status_code==201,r.text
    q=c.get('/api/v17/quotes/'+r.json()['id']).json()
    assert q['sellerName']=='Teste proprietário' and q['installationArea']==28 and q['estimatedGeneration']==800 and q['consumption']==800

def test_search_is_name_based_accent_insensitive_and_private():
    from proposal_policy import panels_fit
    assert panels_fit(8,4)==11
    c,_,_=account();other,_,_=account()
    rid=record(c,'leads',{'name':'João da Silva','phone':'81999999999'})
    record(other,'leads',{'name':'João Externo'})
    x=c.get('/api/proposal-policy/clients',params={'q':'joao'}).json()
    assert len(x)==1 and x[0]['id']==rid
    assert c.get('/api/proposal-policy/clients',params={'q':'81999999999'}).json()==[]
