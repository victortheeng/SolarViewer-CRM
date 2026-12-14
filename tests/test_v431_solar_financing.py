import json,uuid
from decimal import Decimal,ROUND_HALF_UP
from fastapi.testclient import TestClient
from cryptography.fernet import Fernet
import server
from helpers_v5 import test_account
from test_v17 import record

def test_v431_financing_workflow(monkeypatch):
    monkeypatch.setattr(server,'FERNET',Fernet(Fernet.generate_key()))
    owner,oid,_=test_account();foreign,_,_=test_account()
    def actor(role,name):
        email=uuid.uuid4().hex+'@example.com';password='Financing-test-2026!'
        with server.SessionLocal() as d:
            d.add(server.User(org_id=oid,name=name,email=email,password=server.PH.hash(password),role=role));d.commit()
        c=TestClient(server.app);r=c.post('/api/auth/login',json={'email':email,'password':password});assert r.status_code==200,r.text;c.headers['x-csrf-token']=r.json()['csrf'];return c
    seller=actor('seller','Vendedor financiamento')
    other=actor('seller','Outro vendedor')
    admin=actor('administrative','Administrativo financiamento')
    assert owner.put('/api/v23/quote-rules',json={'financeServicePct':9}).status_code==200
    sel={'power':4.96,'consume':640,'phase':1,'voltage':'220','city':'Recife - PE','surface':'','system':'On-grid','roofType':'Cerâmico'}
    kit=owner.post('/api/fortlev/custom-kit',json={'external':True,'selection':sel,'items':[{'id':'m','name':'Painel 620 Wp','kind':'Módulo','quantity':8,'manualPrice':320},{'id':'i','name':'Inversor 5 kW','kind':'Inversor','quantity':1,'manualPrice':1400}]})
    assert kit.status_code==200,kit.text
    items=[{'equipmentId':kit.json()['id'],'quantity':1}]
    base={'items':items,'roofType':'Cerâmico'}
    cash=seller.post('/api/v17/price-preview',json={**base,'pricingMode':'cash'});assert cash.status_code==200,cash.text
    finance=seller.post('/api/v17/price-preview',json={**base,'pricingMode':'finance'});assert finance.status_code==200,finance.text
    expected=float((Decimal(str(cash.json()['price']))+(Decimal(str(cash.json()['price']))-Decimal('3960'))*Decimal('.09')).quantize(Decimal('.01'),rounding=ROUND_HALF_UP))
    assert finance.json()['price']==expected
    batch=seller.post('/api/v17/price-preview/batch',json={'kitIds':[kit.json()['id'],kit.json()['id']],'roofType':'Cerâmico'})
    assert batch.status_code==200,batch.text
    assert batch.json()=={kit.json()['id']:cash.json()['price']}
    pref=owner.get('/api/solar-financing-settings');assert pref.status_code==200,pref.text
    assert pref.json()['yellow']==2
    payload={'yellow':3,'red':7,'greenColor':'#11aa44','yellowColor':'#cc9900','redColor':'#bb1122'}
    assert seller.put('/api/solar-financing-settings',json=payload).status_code==403
    assert admin.put('/api/solar-financing-settings',json=payload).status_code==403
    assert owner.put('/api/solar-financing-settings',json={**payload,'red':2}).status_code==422
    assert owner.put('/api/solar-financing-settings',json=payload).status_code==200
    assert admin.get('/api/solar-financing-settings').json()['red']==7
    assert foreign.get('/api/solar-financing-settings').json()['red']==5

    lead=record(seller,'leads',{'name':'Cliente financiamento'})
    q=seller.post('/api/v17/quotes',json={**base,'leadId':lead,'kwp':4.96,'consumption':640,'commercialVersion':2,'pricingMode':'finance','financePending':True,'deferredFinance':True,'customerPricing':True,'systemType':'On-grid','sizingMode':'kwh','phases':'Monofásico 220 V','deliveryCity':'Recife - PE'})
    assert q.status_code==201,q.text
    pid=q.json()['id'];detail=seller.get('/api/v17/quotes/'+pid).json()
    sale='/api/v23/proposals/'+pid+'/sold'
    assert seller.post(sale,json={}).status_code==409
    assert other.post(sale,json={}).status_code==404
    assert foreign.post(sale,json={}).status_code==404
    assert seller.post('/api/v17/quotes/'+pid+'/handoff',json={}).status_code==403
    assert detail['price']==detail['customerTotal']==detail['financeOfferTotal']==expected
    assert owner.put('/api/v23/quote-rules',json={'financeServicePct':15}).status_code==200
    assert seller.get('/api/v17/quotes/'+pid).json()['financeOfferTotal']==expected
    url='/api/solar-financing/'+pid
    data={'applicants':[{'birthDate':'1990-02-10','cpf':'529.982.247-25'},{'birthDate':'1992-05-01','cpf':'111.444.777-35'}]}
    assert other.post(url,json=data).status_code==404
    assert seller.post(url,json={'applicants':[{'birthDate':'1990-01-01','cpf':'00000000000'}]}).status_code==422
    result=seller.post(url,json=data);assert result.status_code==201,result.text
    assert seller.post(sale,json={}).status_code==409
    assert result.json()['requestedAmount']==expected
    assert seller.post(url,json=data).status_code==409
    assert other.get(url).status_code==404 and foreign.get(url).status_code==404
    assert seller.get('/api/solar-financing').status_code==403
    assert seller.get(url).json()['applicants'][0]['cpf']=='***.***.***-25'
    assert len(admin.get('/api/solar-financing').json())==1
    assert admin.get(url).json()['applicants'][0]['cpf']=='52998224725'
    assert admin.get('/api/v17/quotes/'+pid).status_code==403
    assert seller.patch(url,json={'status':'Aprovado'}).status_code==403
    with server.SessionLocal() as d:
        from sqlalchemy import select
        table=server.Base.metadata.tables['sv431_solar_financing']
        row=d.execute(select(table).where(table.c.id==pid)).mappings().one()
        assert '52998224725' not in row['applicants'] and '1990-02-10' not in row['body']
    # Additional applicants are accepted without overwriting earlier records.
    extra={'applicants':[{'birthDate':'1991-03-01','cpf':'12345678909'}]}
    assert seller.post(url,json=extra).status_code==201
    assert seller.get(url).json()['applicantCount']==3
    assert seller.post(url,json=extra).status_code==409
    assert other.post(url,json=extra).status_code==404
    assert admin.patch(url,json={'status':'Recusado','notes':'Crédito não aprovado'}).status_code==200
    summary='/api/solar-financing/dashboard-summary'
    assert next(x for x in seller.get(summary).json() if x['id']==pid)['status']=='Recusado'
    assert not any(x['id']==pid for x in other.get(summary).json())
    assert seller.post(url,json=extra).status_code==201
    assert seller.get(url).json()['status']=='Em análise'
    assert seller.get(url).json()['applicantCount']==3
    assert len(admin.get(url).json()['applicants'])==3
    assert admin.patch(url,json={'status':'Em análise'}).status_code==200
    approval={'status':'Aprovado','approvedIndex':1,'approvedName':'Pessoa Teste B','bank':'Banco teste','amount':expected,'installments':60,'installmentValue':250,'graceDays':30}
    r=admin.patch(url,json=approval);assert r.status_code==200,r.text
    assert r.json()['approvedName']=='Pessoa Teste B'
    assert admin.patch(url,json=approval).status_code==409
    assert seller.post(url,json=extra).status_code==409
    pdf=admin.get(url+'/report');assert pdf.status_code==200,pdf.text[:300];assert pdf.content.startswith(b'%PDF')
    assert seller.get(url+'/report').status_code==200
    assert seller.get(url+'/report?internal=true').status_code==403
    assert foreign.get(url+'/report').status_code==404
    fin=owner.get('/api/r/financings').json()
    assert len(fin)==1 and fin[0]['proposalId']==pid and fin[0]['status']=='Aprovado'
    assert owner.get('/api/r/transactions').json()==[]
    for _ in range(2):
        result=seller.post(sale,json={})
        assert result.status_code==200,result.text
        assert result.json()=={'ok':True}
    assert seller.get('/api/r/leads/'+lead).json()['stage']=='Fechado'
    assert seller.get('/api/v17/quotes/'+pid).json()['status']=='Vendida'
    assert seller.get('/api/r/transactions').status_code==403
    assert len(owner.get('/api/r/contracts').json())==1
    assert len(owner.get('/api/r/transactions').json())==1

    # New multi-bank approval: no name, no finance record until an option is selected.
    from pypdf import PdfReader
    from io import BytesIO
    lead2=record(seller,'leads',{'name':'Cliente multi banco'})
    quote2=seller.post('/api/v17/quotes',json={**base,'leadId':lead2,'kwp':4.96,'consumption':640,'commercialVersion':2,'pricingMode':'finance','financePending':True,'deferredFinance':True,'customerPricing':True,'systemType':'On-grid','sizingMode':'kwh','phases':'Monofásico 220 V','deliveryCity':'Recife - PE'})
    assert quote2.status_code==201,quote2.text
    pid2=quote2.json()['id'];url2='/api/solar-financing/'+pid2;sale2='/api/v23/proposals/'+pid2+'/sold'
    r=seller.post(url2,json=data);assert r.status_code==201,r.text
    total=r.json()['requestedAmount'];original=seller.get('/api/proposals/'+pid2+'/pdf?original=true')
    assert original.status_code==200
    detail=admin.get(url2).json();assert detail['kwp']==4.96 and detail['panels']==8
    assert admin.get(url2+'/proposal').status_code==200
    assert other.get(url2+'/proposal').status_code==404
    o1={'bank':'Banco BV','approvedIndex':0,'amount':total,'entry':0,'entryDiscount':0,'graceDays':60,'terms':[{'installments':36,'installmentValue':450},{'installments':60,'installmentValue':300}]}
    o2={'bank':'Santander','approvedIndex':1,'amount':round(total-1000,2),'entry':1000,'entryDiscount':100,'graceDays':120,'terms':[{'installments':48,'installmentValue':320}]}
    body={'status':'Aprovado','offers':[o1,o2],'notes':'Observação interna: 52998224725'}
    assert admin.patch(url2,json={**body,'offers':[o1,{**o2,'graceDays':45}]}).status_code==422
    r=admin.patch(url2,json=body);assert r.status_code==200,r.text
    assert r.json()['multiBank'] and len(r.json()['offers'])==2
    assert len(owner.get('/api/r/financings').json())==1
    assert seller.post(sale2,json={}).status_code==409
    # Brand of the PDF is independent of the CRM theme; both configured document colors and logo are rendered.
    import base64,fitz
    from PIL import Image
    raw_logo=BytesIO();Image.new('RGB',(80,40),'green').save(raw_logo,format='PNG')
    assert owner.post('/api/v16/brand',json={'displayName':'Empresa Solar V446','color':'#D6ED29','secondaryColor':'#EB631B','crmColor':'#5432AB','logo':base64.b64encode(raw_logo.getvalue()).decode()}).status_code==200
    report=seller.get(url2+'/report');assert report.status_code==200,report.text[:200]
    with fitz.open(stream=report.content,filetype='pdf') as branded:
        assert branded[0].get_images()
        assert 'Empresa Solar V446' in branded[0].get_text()
        fills=[d.get('fill') for page in branded for d in page.get_drawings() if d.get('fill')]
        for rgb in ((214,237,41),(235,99,27)):
            assert any(all(abs(a-b/255)<.002 for a,b in zip(fill,rgb)) for fill in fills)
        # Render actual report to ensure all pages are valid and content fits the page.
        for page in branded:
            assert page.get_pixmap().width>0
            for x0,y0,x1,y1,*_ in page.get_text('blocks'):
                assert 0<=x0<x1<=page.rect.width and 0<=y0<y1<=page.rect.height

    report_pdf=PdfReader(BytesIO(report.content));report_text=' '.join(p.extract_text() for p in report_pdf.pages)
    assert 'Banco BV' in report_text and 'Santander' in report_text and '52998224725' not in report_text and '1990-02-10' not in report_text
    base_pdf=PdfReader(BytesIO(original.content));combined=seller.get('/api/proposals/'+pid2+'/pdf');assert combined.status_code==200
    combined_pdf=PdfReader(BytesIO(combined.content));assert len(combined_pdf.pages)==len(base_pdf.pages)+len(report_pdf.pages)
    link=seller.post('/api/v17/quotes/'+pid2+'/share',json={});assert link.status_code==200,link.text
    shared=seller.get(link.json()['path']);assert shared.status_code==200
    assert 'Santander' in ' '.join(p.extract_text() for p in PdfReader(BytesIO(shared.content)).pages)
    assert other.post(url2+'/choose',json={'bank':'Santander','installments':48}).status_code==404
    assert seller.post(url2+'/choose',json={'bank':'Santander','installments':60}).status_code==422
    chosen=seller.post(url2+'/choose',json={'bank':'Banco BV','installments':36});assert chosen.status_code==200,chosen.text
    chosen=seller.post(url2+'/choose',json={'bank':'Santander','installments':48});assert chosen.status_code==200,chosen.text
    assert chosen.json()['selectedOffer']=={'bank':'Santander','installments':48}
    retry=seller.post(url2+'/choose',json={'bank':'Santander','installments':48});assert retry.status_code==200,retry.text
    assert retry.json()['financingId']==chosen.json()['financingId']
    fin2=[x for x in owner.get('/api/r/financings').json() if x['proposalId']==pid2];assert len(fin2)==1 and fin2[0]['bank']=='Santander' and fin2[0]['entry']==900
    assert seller.post(sale2,json={}).status_code==200
    assert seller.post(sale2,json={}).status_code==200
    assert seller.post(url2+'/choose',json={'bank':'Banco BV','installments':36}).status_code==409


def test_v447_financing_report_visual_layout():
    import base64,fitz
    from io import BytesIO
    from PIL import Image,ImageDraw
    from financing_report_v444 import make_report,_logo_image
    im=Image.new('RGBA',(400,200),(0,0,0,0))
    ImageDraw.Draw(im).rectangle((140,80,259,119),fill=(231,99,27,255))
    buf=BytesIO();im.save(buf,format='PNG')
    logo=base64.b64encode(buf.getvalue()).decode()
    assert _logo_image(logo).getSize()==(120,40)
    white=Image.new('RGB',(400,200),'white')
    ImageDraw.Draw(white).rectangle((140,80,259,119),fill=(231,99,27))
    raw=BytesIO();white.save(raw,format='PNG')
    assert _logo_image(base64.b64encode(raw.getvalue()).decode()).getSize()==(120,40)
    brand={'displayName':'Empresa Solar V447','color':'#D6ED29','secondaryColor':'#EB631B','logo':logo}
    x={'clientName':'Cliente Teste','requestedAmount':10160.05,'notes':'CPF confidencial 52998224725'}
    snap={'kwp':5.58,'panels':9}
    terms=[{'installments':i,'installmentValue':float(i*10)} for i in (12,24,36,48,60,72,84,96)]
    offer={'bank':'Solfácil','amount':10160.05,'entry':0,'graceDays':60,'terms':terms,'entryDiscount':0}
    def render(offers):
        return fitz.open(stream=make_report(x,offers,snap,brand,'Empresa','Relatório de financiamento solar'),filetype='pdf')
    with render([offer]) as doc:
        assert len(doc)==1
        page=doc[0];assert page.get_pixmap().width>0
        assert len(page.search_for('12 parcelas'))==1
        first=[page.search_for(str(i)+' parcelas')[0] for i in (12,24,36)]
        assert max(r.y0 for r in first)-min(r.y0 for r in first)<1
        assert first[0].x0<first[1].x0<first[2].x0
        assert page.search_for('48 parcelas')[0].y0>first[0].y0
        assert '52998224725' not in page.get_text()
        imgs=page.get_image_info();assert imgs and imgs[0]['bbox'][2]-imgs[0]['bbox'][0]>120
        assert 'Este relatório não substitui o contrato bancário.' in page.get_text().replace('\n',' ')
    banks=['Banco BV','Santander','Solfácil','Sicredi','Sol Agora']
    with render([{**offer,'bank':bank,'entryDiscount':100} for bank in banks]) as doc:
        assert 2<=len(doc)<=5
        for bank in banks:
            pages=[p for p in doc if bank in p.get_text()]
            assert len(pages)==1
            assert '96 parcelas' in pages[0].get_text()
        for p in doc:
            assert p.get_pixmap().width>0
            for x0,y0,x1,y1,*_ in p.get_text('blocks'):
                assert 0<=x0<x1<=p.rect.width and 0<=y0<y1<=p.rect.height
