
from helpers_v5 import test_account as account
from test_v17 import record
from decimal import Decimal
from standalone_proposal import extract_fields
import io
from reportlab.pdfgen import canvas

def test_v407_imported_standalone_never_creates_lead():
    c,_,_=account();other,_,_=account()
    body={'requestId':'v448-imported-quote-0001','name':'Cliente avulso','phone':'81999999999','kwp':6.2,'consumption':800,'panels':10,'moduleWatts':620,'moduleModel':'Ronma 620 Wp','inverter':'Marca 5 kW','inverterKw':5,'deliveryCity':'Recife - PE','phases':'Monofásico 220 V','roofType':'Fibrocimento','price':12345,'reviewed':True}
    assert c.post('/api/v17/standalone/imported',json={**body,'reviewed':False}).status_code==422
    assert c.post('/api/v17/standalone/imported',json={**body,'kwp':8}).status_code==422
    assert c.post('/api/v17/standalone/imported',json={**body,'inverterKw':2}).status_code==422
    r=c.post('/api/v17/standalone/imported',json=body);assert r.status_code==201,r.text
    rid=r.json()['id'];q=c.get('/api/v17/quotes/'+rid).json()
    retry=c.post('/api/v17/standalone/imported',json=body);assert retry.status_code==201 and retry.json()['id']==rid
    assert c.post('/api/v17/standalone/imported',json={**body,'price':9999}).status_code==409
    assert len(c.get('/api/r/proposals').json())==1
    assert q['standaloneSolar'] and q['leadId'] is None and q['price']==12345
    assert c.get('/api/r/leads').json()==[]
    assert c.get('/api/proposals/'+rid+'/pdf').content.startswith(b'%PDF')
    assert other.get('/api/v17/quotes/'+rid).status_code==404
    link=c.post('/api/v17/service-proposals/'+rid+'/link',json={});assert link.status_code==200,link.text
    assert c.get(link.json()['path']).content.startswith(b'%PDF')

def test_v407_extract_labelled_pdf_fields():
    b=io.BytesIO();p=canvas.Canvas(b);t=p.beginText(50,700)
    for l in ('Cliente: Maria Teste','Telefone: 81999999999','6,2 kWp','10 placas','620 Wp','Valor total da proposta: R$ 12.345,67'):t.textLine(l)
    p.drawText(t);p.save()
    f=extract_fields(b.getvalue())['fields']
    assert f['name']=='Maria Teste' and f['kwp']==6.2 and f['panels']==10 and f['price']==12345.67

def test_v431_pending_finance_includes_configured_surcharge():
    c,_,_=account();lead=record(c,'leads',{'name':'Cliente'})
    eq=record(c,'equipment',{'name':'Painel 620 Wp','kind':'Módulo','price':500,'stock':30,'power':620})
    rules=c.get('/api/v23/quote-rules').json();rules.update(financeServicePct=15,marginPct=25)
    assert c.put('/api/v23/quote-rules',json=rules).status_code==200
    body={'leadId':lead,'kwp':6.2,'items':[{'equipmentId':eq,'quantity':10}],'commercialVersion':2,'phases':'Monofásico 220 V','roofType':'Fibrocimento','customerPricing':True}
    cash=c.post('/api/v17/quotes',json={**body,'pricingMode':'cash'})
    fin=c.post('/api/v17/quotes',json={**body,'pricingMode':'finance','deferredFinance':True,'financePending':True})
    assert cash.status_code==fin.status_code==201,(cash.text,fin.text)
    q=c.get('/api/v17/quotes/'+fin.json()['id']).json()
    from decimal import Decimal, ROUND_HALF_UP
    expected=float((Decimal(str(cash.json()['price']))+(Decimal(str(cash.json()['price']))-Decimal('5000'))*Decimal('.15')).quantize(Decimal('.01'),rounding=ROUND_HALF_UP))
    assert q['price']==q['customerTotal']==q['financeOfferTotal']==expected

def test_v407_official_kit_standalone_optional_payment(monkeypatch):
    from fortlev_catalog import PartnerAPI
    c,oid,_=account()
    monkeypatch.setenv('FORTLEV_ORG_ID',oid)
    monkeypatch.setenv('FORTLEV_USERNAME','fake')
    monkeypatch.setenv('FORTLEV_PASSWORD','fake')
    monkeypatch.setattr(PartnerAPI,'pages',lambda self,path,params=None:[{'id':'roof','name':'Fibrocimento Madeira 200 mm'}] if path=='/surface/' else [])
    monkeypatch.setattr(PartnerAPI,'candidates',lambda *a,**kw:[{'final_price':5000,'pv_kits':[{'power':6.2,'pv_kit_components':[{'component':{'id':'m','name':'Ronma 620 Wp','family':'module'},'quantity':10},{'component':{'id':'i','name':'Inversor 5 kW','family':'inverter'},'quantity':1}]}]}])
    body={'power':6.2,'consume':800,'phase':1,'voltage':'220','system':'On-grid','surface':'group:fibro-madeira','roofType':'Fibrocimento','comparison':True}
    kits=c.post('/api/fortlev/kits',json=body);assert kits.status_code==200,kits.text
    kit=kits.json()[0]
    r=c.post('/api/v17/quotes',json={'standalone':True,'quickClient':{'name':'Cliente','phone':'81999999999'},'kwp':6.2,'consumption':800,'sizingMode':'kwh','systemType':'On-grid','phases':'Monofásico 220 V','roofType':'Fibrocimento','fortlevSurface':body['surface'],'items':[{'equipmentId':kit['id'],'quantity':1}],'commercialVersion':2,'customerPricing':True})
    assert r.status_code==201,r.text
    assert r.json()['price']==kit['salePrice']
    assert r.json()['leadId'] is None and r.json()['paymentTerms']==''
    assert c.get('/api/r/leads').json()==[]
    assert c.get('/api/proposals/'+r.json()['id']+'/pdf').content.startswith(b'%PDF')


def test_v448_external_service_creation_retry():
    c,_,_=account()
    body={'requestId':'v448-service-creation-0001','name':'Cliente de teste','services':[{'name':'Serviço de teste','quantity':1,'saleUnitPrice':100,'unit':'serviço'}]}
    a=c.post('/api/v17/service-proposals',json=body)
    assert a.status_code==201,a.text
    b=c.post('/api/v17/service-proposals',json=body)
    assert b.status_code==201,b.text
    assert a.json()['id']==b.json()['id']
    assert c.get(b.json()['path']).content.startswith(b'%PDF')
    assert c.post('/api/v17/service-proposals',json={**body,'name':'Outro cliente'}).status_code==409
    assert len(c.get('/api/r/proposals').json())==1
    new=c.post('/api/v17/service-proposals',json={**body,'requestId':'v448-service-creation-0002'})
    assert new.status_code==201 and new.json()['id']!=a.json()['id']
