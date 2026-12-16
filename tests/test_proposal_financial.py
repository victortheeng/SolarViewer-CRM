import subprocess
from pathlib import Path
from decimal import Decimal
from helpers_v5 import test_account as account
from test_v17 import record

def test_cost_components_and_card_and_snapshot():
    c,_,_=account()
    rules={'labor':1000,'infraPct':10,'engineeringCost':300,'logisticsCost':200,'taxPct':5,'taxBase':'sale','marginPct':20}
    assert c.put('/api/v23/quote-rules',json=rules).status_code==200
    prefs=c.get('/api/v23/preferences').json()
    assert c.put('/api/v23/preferences',json={**prefs,'commissionPct':5}).status_code==200
    lead=record(c,'leads',{'name':'Cliente'})
    eq=record(c,'equipment',{'name':'Painel','price':500,'stock':20})
    payload={'leadId':lead,'kwp':5,'items':[{'equipmentId':eq,'quantity':10}],'commercialVersion':2,'pricingMode':'cash','phases':'Monofásico 220 V','roofType':'Laje'}
    def create(extra):
        r=c.post('/api/v17/quotes',json={**payload,**extra})
        assert r.status_code==201,r.text
        return c.get('/api/v17/quotes/'+r.json()['id']).json()
    q=create({})
    b=q['costBreakdown']
    assert b['material']==5000 and b['infrastructure']==500 and b['engineering']==300 and b['logistics']==200 and q['labor']==1000
    assert q['price']==10000 and q['cost']==8000 and b['netProfit']==2000
    d=create({'discountPct':10})
    assert d['price']==9000 and d['cost']==7900 and d['costBreakdown']['netProfit']==1100
    preview=c.post('/api/v17/price-preview',json={'items':payload['items'],'discountPct':10})
    assert preview.status_code==200 and preview.json()['price']==d['price']
    card=create({'pricingMode':'card','cardBrand':'Visa','cardMonths':12})
    cb=card['costBreakdown']
    assert Decimal(str(cb['cardGross']))-Decimal(str(cb['cardFee']))==Decimal(str(cb['cardNet']))
    assert Decimal(str(cb['cardNet']))-Decimal(str(card['cost']))==Decimal(str(cb['netProfit']))
    assert c.put('/api/v23/quote-rules',json={**rules,'logisticsCost':900}).status_code==200
    old=c.get('/api/v17/quotes/'+q['id']).json()
    assert old['costBreakdown']==b and old['price']==q['price']

def test_financial_interface_helpers():
    source=(Path(__file__).resolve().parents[1]/'static'/'app.js').read_text()
    helpers=source.split('// Internal proposal profitability; customer-facing documents remain unchanged.')[1].split('function v17Total(){')[0]
    script="""const assert=require('node:assert/strict');let allowed=true;const session={user:{role:'owner'}};const svCostAdmin=()=>allowed, BRL=x=>Number(x).toFixed(2),num=(x,n)=>Number(x).toFixed(n);
"""+helpers+"""
const q={price:10000,cost:8000,labor:1000,marginPct:20,discount:0,costBreakdown:{material:5000,infrastructure:500,engineering:300,logistics:200,tax:500,commission:500,basePrice:10000}};
const x=svQuoteFinancial(q);assert.equal(x.profit,2000);assert.equal(x.margin,20);assert.equal(x.rows.reduce((a,r)=>a+r[1],0),8000);
assert.match(svQuoteFinancialMarkup(q),/Composição detalhada dos custos/);
assert.match(svQuoteFinancialMarkup(q),/Logística e deslocamento/);
assert.match(svQuoteFinancialMarkup(q,true),/Valores registrados/);
assert.match(svQuoteFinancialList(q),/2000.00/);
assert.match(svQuoteFinancialMarkup({...q,price:9000,cost:7900}),/Margem abaixo da desejada/);
assert.match(svQuoteFinancialMarkup({...q,price:7000}),/prejuízo/);
assert.match(svQuoteFinancialMarkup({price:100,cost:80}),/não possui composição detalhada/);
assert.equal(svQuoteFinancialMarkup({price:100,cost:null}),'');
session.user.role='admin';assert.equal(svQuoteFinancialMarkup(q),'');assert.match(svQuoteFinancialList(q),/2000.00/);
for(const role of ['seller','manager']){session.user.role=role;allowed=false;assert.equal(svQuoteFinancialMarkup(q),'');assert.equal(svQuoteFinancialList(q),'');assert.equal(svQuoteFinancial(q),null);}
session.user.role='owner';allowed=false;assert.equal(svQuoteFinancialMarkup(q),'');assert.equal(svQuoteFinancialList(q),'');
"""
    subprocess.run(['node','-e',script],check=True)


def test_manual_sizing_reuses_initial_values_and_automatic_price():
    from proposal_policy import proposal_technical_values
    c,_,_=account()
    assert c.put('/api/v23/quote-rules',json={'engineeringCost':1000,'logisticsCost':1000,'marginPct':25}).status_code==200
    lead=record(c,'leads',{'name':'Cliente manual'})
    eq=record(c,'equipment',{'name':'Painel manual','kind':'Módulo','power':500,'price':500,'stock':20})
    payload={'leadId':lead,'kwp':6.2,'consumption':800,'manualKwp':6.2,'manualGeneration':800,'items':[{'equipmentId':eq,'quantity':1}],'commercialVersion':2,'pricingMode':'cash','sizingMode':'kwh','phases':'Monofásico 220 V','roofType':'Laje'}
    for items in (payload['items'],[]):
        response=c.post('/api/v17/quotes',json={**payload,'items':items})
        assert response.status_code==201,response.text
        q=c.get('/api/v17/quotes/'+response.json()['id']).json()
        assert q['kwp']==6.2 and q['consumption']==800 and q['estimatedGeneration']==800
        assert proposal_technical_values(q,q)==(6.2,800)
        assert q.get('manualPrice') is None and q['price']==q['costBreakdown']['basePrice']>0


def test_kit_notice_distinguishes_no_match_from_timeout():
    source=(Path(__file__).resolve().parents[1]/'static'/'app.js').read_text()
    helper=source.split('function sv453KitNotice(')[1].split('\nfunction sv453ShowKitNotice')[0]
    script="const assert=require('node:assert/strict');function sv453KitNotice("+helper+"""
const mono=sv453KitNotice('Monofásico 220 V');
assert.match(mono.title,/Nenhum kit/);
assert.match(mono.text,/700 Wp/);
assert.match(mono.text,/trifásico/);
const timeout=sv453KitNotice('Monofásico 220 V','Tempo limite');
assert.match(timeout.title,/Não foi possível confirmar/);
assert.match(timeout.text,/Tempo limite/);
assert.doesNotMatch(sv453KitNotice('Trifásico 220/380 V').text,/monofásico/);
"""
    subprocess.run(['node','-e',script],check=True)
