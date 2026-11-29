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
