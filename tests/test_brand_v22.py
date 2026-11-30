from helpers_v5 import test_account as account
from pypdf import PdfReader
from io import BytesIO

def test_company_identity_and_pdf():
    c,_,_=account(); other,_,_=account()
    body={'displayName':'Energia Aurora','color':'#123456','useBrandColor':True,'secondaryColor':'#765432','pdfStyle':'classic','pdfTitle':'Oferta fotovoltaica','intro':'Energia para sua empresa.','footer':'Atendimento personalizado','showGeneration':False,'showPhotos':False,'showPayment':True,'showEquipment':True}
    assert c.post('/api/v16/brand',json=body).status_code==200
    assert c.get('/api/auth/me').json()['brand']['displayName']=='Energia Aurora'
    assert other.get('/api/auth/me').json()['brand'].get('displayName')!='Energia Aurora'
    saved=c.get('/api/v16/brand').json();assert saved['pdfStyle']=='classic' and saved['useBrandColor'] is True
    lead=c.post('/api/r/leads',json={'data':{'name':'Cliente exemplo'}}).json()['id']
    equipment=c.post('/api/r/equipment',json={'data':{'name':'Módulo exemplo','kind':'Módulo','price':500,'stock':20}}).json()['id']
    q=c.post('/api/v17/quotes',json={'leadId':lead,'kwp':5,'items':[{'equipmentId':equipment,'quantity':10}],'paymentTerms':'Pagamento via Pix'}).json()['id']
    r=c.get('/api/proposals/'+q+'/pdf');assert r.status_code==200
    txt=' '.join(p.extract_text() for p in PdfReader(BytesIO(r.content)).pages)
    for term in ['Energia Aurora','Oferta fotovoltaica','Energia para sua empresa.','Atendimento personalizado','Módulo exemplo','Pagamento via Pix']:assert term in txt
    assert 'Geração mensal' not in txt
    assert other.get('/api/proposals/'+q+'/pdf').status_code==404
    r=c.get('/api/v16/brand/preview.pdf');assert r.status_code==200 and r.content.startswith(b'%PDF')
    assert 'DEMONSTRAÇÃO' in ' '.join(p.extract_text() for p in PdfReader(BytesIO(r.content)).pages)
    assert c.post('/api/v16/brand',json={**body,'secondaryColor':'bad'}).status_code==422

def test_brand_permissions_logo_and_reset():
    import base64,server
    from PIL import Image
    c,oid,_=account();other,_,_=account();raw=BytesIO();Image.new('RGB',(80,40),'green').save(raw,format='PNG');logo=base64.b64encode(raw.getvalue()).decode()
    assert c.post('/api/v16/brand',json={'logo':logo,'displayName':'Empresa A'}).status_code==200
    assert c.get('/api/auth/me').json()['brand']['logo']
    assert not other.get('/api/auth/me').json()['brand'].get('logo')
    assert c.post('/api/v16/brand',json={'color':'#111111'}).json()['displayName']=='Empresa A'
    assert c.post('/api/v16/brand',json={'logo':'invalid'}).status_code==422
    assert c.post('/api/v16/brand',json={'logo':''}).json().get('logo') is None
    with server.SessionLocal() as d:
        d.query(server.User).filter_by(org_id=oid).one().role='seller';d.commit()
    assert c.get('/api/auth/me').json()['brand']['displayName']=='Empresa A'
    assert c.post('/api/v16/brand',json={'displayName':'Invasão'}).status_code==403
    assert c.get('/api/v16/brand/preview.pdf').status_code==403


def test_platform_proposal_five_sections_and_editable_copy():
    from branded_pdf import proposal_document
    brand={'displayName':'Empresa Solar','pdfSubtitle':'Energia para todos','howTitle':'Entenda a energia solar','howText':'Captação personalizada','guaranteeTitle':'Nossas garantias','guarantees':'Garantia conforme contrato','includedText':'Instalação especializada','nextSteps':'Aceite e agendamento','footer':'Energia inteligente','showGeneration':True}
    pdf=proposal_document(brand,'Empresa',{'price':15000,'kwp':5,'sellerName':'Maria','panels':8,'consumption':500}, {'name':'Cliente Teste'}, {}, 'abc','30/11/2026')
    pages=PdfReader(pdf).pages
    assert len(pages)>=5
    txt=[p.extract_text() for p in pages]
    assert 'Maria' in txt[0] and 'Cliente Teste' in txt[0]
    assert any('Captação personalizada' in t for t in txt)
    assert any('Garantia conforme contrato' in t for t in txt)
    assert any('Instalação especializada' in t for t in txt)
    assert any('Aceite e agendamento' in t and '15.000,00' in t for t in txt)
