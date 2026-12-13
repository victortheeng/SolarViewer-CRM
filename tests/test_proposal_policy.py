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
    assert {x['id'] for x in c.get('/api/v17/catalog').json()}=={good}
    assert {x['id'] for x in c.get('/api/r/equipment').json()}=={good}
    assert c.get('/api/r/equipment/'+e).status_code==404
    assert 'Ronma' not in c.get('/api/exports/equipment.csv').text
    assert c.post('/api/v17/price-preview',json={'items':[{'equipmentId':e,'quantity':1}]}).status_code==422
    assert c.put('/api/proposal-policy',json={'excludedBrands':[]}).status_code==200
    assert {x['id'] for x in c.get('/api/v17/catalog').json()}=={e,good}
    assert c.put('/api/proposal-policy',json=policy).status_code==200
    p={'leadId':lid,'kwp':6.2,'commercialVersion':2,'pricingMode':'cash','systemType':'On-grid','sizingMode':'kwp','phases':'Monofásico 220 V','deliveryCity':'Recife - PE','roofType':'Metálico','sellerName':'Outro vendedor','items':[{'equipmentId':e,'quantity':10}]}
    assert c.post('/api/v17/quotes',json=p).status_code==422
    p['items']=[{'equipmentId':good,'quantity':10}]
    assert c.post('/api/v17/quotes',json={**p,'phases':'Monofásico 127 V'}).status_code==201  # manually confirmed alternative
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

def test_automatic_company_template_for_download_and_share():
    from io import BytesIO
    from reportlab.pdfgen import canvas
    from pypdf import PdfReader
    c,_,_=account();buf=BytesIO();cv=canvas.Canvas(buf)
    cv.drawString(40,700,'MODELO DA EMPRESA');cv.drawString(40,650,'[cliente]');cv.drawString(40,600,'[valor_total]');cv.save()
    r=c.post('/api/pdf-templates',files={'file':('modelo.pdf',buf.getvalue(),'application/pdf')},data={'name':'Modelo comercial','mode':'placeholders'})
    assert r.status_code==200,r.text
    lid=record(c,'leads',{'name':'Cliente Automático'});eid=record(c,'equipment',{'name':'Painel','price':500,'stock':10})
    q=c.post('/api/v17/quotes',json={'leadId':lid,'kwp':3,'items':[{'equipmentId':eid,'quantity':2}]})
    assert q.status_code==201,q.text
    rid=q.json()['id'];pdf=c.get('/api/proposals/'+rid+'/pdf')
    assert pdf.status_code==200,pdf.text
    assert 'Cliente Automático' in PdfReader(BytesIO(pdf.content)).pages[0].extract_text()
    link=c.post('/api/v17/quotes/'+rid+'/share',json={});assert link.status_code==200,link.text
    shared=c.get('/api/v17/public/quote/pdf',headers={'X-Quote-Token':link.json()['path'].rsplit('/',1)[1].removesuffix('.pdf')})
    assert shared.status_code==200
    assert 'Cliente Automático' in PdfReader(BytesIO(shared.content)).pages[0].extract_text()


def test_model_preference_and_brand_policy_can_be_saved_independently():
    from io import BytesIO
    from reportlab.pdfgen import canvas

    c, _, _ = account()
    buffer = BytesIO()
    document = canvas.Canvas(buffer)
    document.drawString(40, 650, '[cliente]')
    document.drawString(40, 600, '[valor_total]')
    document.save()
    template = c.post('/api/pdf-templates', files={
        'file': ('modelo.pdf', buffer.getvalue(), 'application/pdf'),
    }, data={'name': 'Modelo comercial', 'mode': 'placeholders'})
    assert template.status_code == 200, template.text
    tid = template.json()['id']
    assert c.put('/api/proposal-policy', json={'excludedBrands': ['Ronma'], 'maxOverloadPct': 40}).status_code == 200
    selected = c.put('/api/proposal-policy', json={'templateId': tid})
    assert selected.json()['excludedBrands'] == ['Ronma']
    assert selected.json()['maxOverloadPct'] == 40
    updated = c.put('/api/proposal-policy', json={'excludedBrands': []})
    assert updated.json()['templateId'] == tid
