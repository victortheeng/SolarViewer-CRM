from helpers_v5 import test_account as account
from reportlab.pdfgen import canvas
from pypdf import PdfReader
from io import BytesIO
import json,server

def pdf():
    b=BytesIO();c=canvas.Canvas(b);c.drawString(30,800,'Modelo institucional');c.showPage();c.save();return b.getvalue()
def slot(key,**kwargs):return {'page':1,'key':key,'x':10,'y':10,'w':70,'h':6,'size':18,**kwargs}
def upload(c,slots=None):return c.post('/api/pdf-templates',files={'file':('template.pdf',pdf(),'application/pdf')},data={'name':'Meu modelo','mapping':json.dumps(slots or [])})
def test_templates_upload_map_generate_isolation():
    c,oid,_=account();other,_,_=account();r=upload(c,[slot('client'),slot('price',y=20),slot('custom',y=30,label='Garantia')]);assert r.status_code==200,r.text;tid=r.json()['id'];base='/api/pdf-templates/'+tid
    assert other.get(base).status_code==404 and other.get(base+'/page/1').status_code==404 and other.get('/api/pdf-templates').json()==[]
    assert c.get(base+'/page/1').headers['content-type']=='image/jpeg'
    assert c.post(base+'/preview',json={'custom':{}}).status_code==422
    r=c.post(base+'/preview',json={'custom':{'Garantia':'10 anos'}});assert r.status_code==200,r.text;txt=PdfReader(BytesIO(r.content)).pages[0].extract_text();assert 'DEMONSTRAÇÃO' in txt and '10 anos' in txt
    lead=c.post('/api/r/leads',json={'data':{'name':'Cliente Real'}}).json()['id'];rid=c.post('/api/r/proposals',json={'data':{'leadId':lead,'kwp':5.5,'price':12345}}).json()['id'];r=c.post(base+'/proposal/'+rid,json={'custom':{'Garantia':'12 anos','price':'R$ 1,00'}});assert r.status_code==200,r.text
    txt=PdfReader(BytesIO(r.content)).pages[0].extract_text();assert 'Cliente Real' in txt and 'R$ 12.345,00' in txt and '12 anos' in txt and 'R$ 1,00' not in txt
    assert other.post(base+'/proposal/'+rid,json={}).status_code==404
    assert c.put(base,json={'name':'Inválido','slots':[slot('price',x=90,w=20)]}).status_code==422
    assert c.put(base,json={'name':'Inválido','slots':[slot('price',page=2)]}).status_code==422
    assert c.put(base,json={'name':'Muito pequeno','slots':[slot('price',w=.01,h=.01)]}).status_code==200
    assert c.post(base+'/proposal/'+rid,json={}).status_code==422
    with server.SessionLocal() as d:d.query(server.User).filter_by(org_id=oid).one().role='seller';d.commit()
    assert c.put(base,json={'name':'A','slots':[]}).status_code==403 and upload(c).status_code==403 and c.delete(base).status_code==403

def test_templates_reject_invalid_pdf_and_keep_standard():
    c,_,_=account();assert c.post('/api/pdf-templates',files={'file':('bad.pdf',b'bad','application/pdf')},data={'name':'Inválido'}).status_code==422
    r=upload(c);assert r.status_code==200,r.text;tid=r.json()['id'];assert c.post('/api/pdf-templates/'+tid+'/preview',json={}).status_code==422
    assert c.delete('/api/pdf-templates/'+tid).status_code==200
    assert c.get('/api/v16/brand/preview.pdf').status_code==200

def test_custom_shared_pdf_uses_selected_template_and_keeps_snapshot():
    from test_v17 import record
    c,_,_=account();other,_,_=account()
    tid=upload(c,[slot('client'),slot('price',y=20),slot('custom',y=30,label='Garantia')]).json()['id']
    lead=record(c,'leads',{'name':'Cliente Exemplo','phone':'81999990000'})
    eq=record(c,'equipment',{'name':'Painel','price':500,'stock':10})
    q=c.post('/api/v17/quotes',json={'leadId':lead,'kwp':3,'items':[{'equipmentId':eq,'quantity':2}]}).json()
    share='/api/v17/quotes/'+q['id']+'/share'
    result=c.post(share,json={'templateId':tid,'custom':{'Garantia':'12 anos'}});assert result.status_code==200,result.text
    token=result.json()['path'].rsplit('/',1)[1].removesuffix('.pdf');headers={'x-quote-token':token}
    public='/api/v17/public/quote/pdf'
    pdf=c.get(public,headers=headers);assert pdf.status_code==200
    txt=PdfReader(BytesIO(pdf.content)).pages[0].extract_text()
    assert 'Cliente Exemplo' in txt and '12 anos' in txt and 'R$ 1.000,00' in txt
    assert c.post('/api/v23/public/quote/activity?first=true',headers=headers).status_code==200
    assert c.get('/api/v17/quotes/'+q['id']).json()['activity']['views']==1
    assert c.post(share,json={'templateId':tid}).status_code==422
    assert c.get(public,headers=headers).content==pdf.content
    assert c.delete('/api/pdf-templates/'+tid).status_code==200
    assert c.get(public,headers=headers).content==pdf.content
    assert other.post(share,json={}).status_code==404
    standard=c.post(share,json={});assert standard.status_code==200,standard.text
    assert c.get(public,headers=headers).status_code==401
    new_headers={'x-quote-token':standard.json()['path'].rsplit('/',1)[1].removesuffix('.pdf')}
    assert c.get(public,headers=new_headers).content.startswith(b'%PDF')
    assert c.get(public,headers=new_headers).content!=pdf.content
    assert c.delete(share).status_code==200
    assert c.get(public,headers=new_headers).status_code==401

def test_v449_manual_quote_without_kit_and_edit_pdf():
    from test_v17 import record
    c,_,_=account();lead=record(c,'leads',{'name':'Cliente manual'})
    body={'leadId':lead,'kwp':1,'manualKwp':2.75,'manualGeneration':321,'manualPrice':8765,'commercialVersion':2,'pricingMode':'cash'}
    r=c.post('/api/v17/quotes',json=body);assert r.status_code==201,r.text
    rid=r.json()['id']
    assert r.json()['kwp']==2.75 and r.json()['estimatedGeneration']==321 and r.json()['price']==8765
    r=c.post('/api/v17/quotes',json={**body,'manualKwp':2.5,'manualGeneration':300,'revisesId':rid})
    assert r.status_code==201,r.text
    assert r.json()['id']==rid and len(c.get('/api/r/proposals').json())==1
    t=upload(c,[slot('kwp'),slot('generation',y=25)]);assert t.status_code==200,t.text
    raw=c.post('/api/pdf-templates/'+t.json()['id']+'/proposal/'+rid,json={})
    assert raw.status_code==200,raw.text
    txt=' '.join(p.extract_text() for p in PdfReader(BytesIO(raw.content)).pages)
    assert '2,50 kWp' in txt and '300 kWh/mês' in txt
