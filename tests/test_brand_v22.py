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


def test_platform_proposal_compact_and_editable_copy():
    from branded_pdf import proposal_document
    brand={'displayName':'Empresa Solar','pdfSubtitle':'Energia para todos','showHow':True,'showGuarantees':True,'howText':'Captação personalizada','guarantees':'Garantia conforme contrato','includedText':'Instalação especializada','nextSteps':'Aceite e agendamento','footer':'Energia inteligente','showGeneration':True}
    pdf=proposal_document(brand,'Empresa',{'price':15000,'kwp':5,'sellerName':'Maria','panels':8,'consumption':500}, {'name':'Cliente Teste'}, {}, 'abc','30/11/2026')
    pages=PdfReader(pdf).pages
    assert len(pages)<=2
    txt=' '.join(p.extract_text() for p in pages)
    for t in ('Maria','Cliente Teste','Instalação especializada','Aceite e agendamento','15.000,00','Energia inteligente'):assert t in txt
    assert 'Captação personalizada' not in txt and 'Garantia conforme contrato' not in txt


def test_premium_proposal_typical_one_page():
    import fitz
    from branded_pdf import proposal_document
    p={'price':25000,'kwp':6.2,'consumption':650,'hsp':4.3,'losses':.2,'sellerName':'Consultor de exemplo','installationArea':28,'paymentTerms':'Pagamento à vista via Pix'}
    snapshot={'systemType':'On-grid','phases':'Monofásico 220 V','deliveryCity':'Recife - PE','roofType':'Fibrocimento','items':[{'name':'Módulo fotovoltaico bifacial','model':'620 Wp','quantity':10},{'name':'Inversor fotovoltaico','model':'5 kW','quantity':1}]}
    raw=proposal_document({'displayName':'Empresa exemplo','color':'#4B287D','secondaryColor':'#9570DE'},'Empresa',p,{'name':'Cliente de demonstração'},snapshot,'abc','30/11/2026',demo=True,valid_until='15/12/2026').getvalue()
    with fitz.open(stream=raw,filetype='pdf') as d:
        assert len(d)==1
        page=d[0];txt=page.get_text()
        for term in ('25.000,00','6,20 kWp','Equipamentos fornecidos','Pagamento à vista via Pix','Cliente de demonstração'):assert term in txt
        assert txt.index('INVESTIMENTO TOTAL')<txt.index('Equipamentos fornecidos')
        for x0,y0,x1,y1,*_ in page.get_text('blocks'):
            assert 0<=x0<x1<=page.rect.width and 0<=y0<y1<=page.rect.height


def test_sidebar_palette_is_validated_and_company_scoped():
    c,_,_=account(); other,_,_=account()
    palette={'crmSidebarMode':'custom','crmSidebarStart':'#203040','crmSidebarEnd':'#102030','useBrandColor':True}
    assert c.post('/api/v16/brand',json=palette).status_code==200
    saved=c.get('/api/auth/me').json()['brand']
    assert all(saved[k]==v for k,v in palette.items())
    assert other.get('/api/auth/me').json()['brand'].get('crmSidebarStart')!='#203040'
    assert c.post('/api/v16/brand',json={'crmSidebarMode':'invalid'}).status_code==422
    assert c.post('/api/v16/brand',json={'crmSidebarStart':'bad'}).status_code==422
    assert c.post('/api/v16/brand',json={'pdfTitle':'Oferta'}).json()['crmSidebarMode']=='custom'


def test_external_service_document_is_independent_and_shareable():
    c,_,_=account();other,_,_=account()
    services=[{'name':'Lavagem de placas solares','unit':'placa','price':20,'active':True}]
    assert c.put('/api/proposal-policy/services',json=services).status_code==200
    before=c.get('/api/r/leads').json()
    body={'name':'Carlos da Silva','company':'Parceiro externo','services':[{'name':services[0]['name'],'quantity':10}],'paymentTerms':'Pix após execução','notes':'Limpeza de módulos'}
    created=c.post('/api/v17/service-proposals',json=body)
    assert created.status_code==201,created.text
    q=created.json();assert q['price']==200 and q['path'].endswith('.pdf')
    assert c.get('/api/r/leads').json()==before
    rows=c.get('/api/r/proposals',params={'proposalFilter':'services'}).json()
    assert any(x['id']==q['id'] and x['externalService'] and 'Carlos da Silva' in x['clientName'] for x in rows)
    metrics=c.get('/api/module-summary/proposals').json()['metrics']
    assert [(x['label'],x['value']) for x in metrics]==[('Total de propostas',1),('Vencidas',0),('Vendidas',0),('Concluídas',1)]
    assert [x['id'] for x in c.get('/api/r/proposals',params={'proposalFilter':'completed'}).json()]==[q['id']]
    public=other.get(q['path'])
    assert public.status_code==200 and public.headers['content-type'].startswith('application/pdf'),public.text[:100] if public.status_code!=200 else ''
    txt=' '.join(p.extract_text() for p in PdfReader(BytesIO(public.content)).pages)
    for term in ('Carlos da Silva','Lavagem de placas solares','200,00','Pix após execução'):assert term in txt
    assert 'Geração mensal' not in txt
    assert other.post('/api/v17/service-proposals/'+q['id']+'/link',json={}).status_code==404
    assert c.get('/api/v17/quotes/'+q['id']).json()['externalService']
    assert c.post('/api/v23/proposals/'+q['id']+'/sold',json={}).status_code==409
    assert c.patch('/api/r/proposals/'+q['id'],json={'data':{'status':'Aprovada'}}).status_code==409
    new=c.post('/api/v17/service-proposals/'+q['id']+'/link',json={})
    assert new.status_code==200
    assert other.get(new.json()['path']).content==public.content
    assert other.get(q['path']).status_code==200
