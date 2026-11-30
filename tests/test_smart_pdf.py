from io import BytesIO
from reportlab.pdfgen import canvas
from pypdf import PdfReader
from helpers_v5 import test_account as account
from test_v17 import record

def example(scan=False, unknown=False):
    b=BytesIO();c=canvas.Canvas(b,pagesize=(595,842))
    c.setFont('Helvetica',12)
    for i,s in enumerate(['RISION SOLAR','Cliente: Cliente Antigo','Telefone: (81) 98765-4321','Potência instalada: 5,50 kWp','Valor da proposta: R$ 20.000,00','Condições de pagamento: À vista', 'Energia limpa para sua casa']):
        c.drawString(40,780-i*42,s)
    if unknown:c.drawString(40,460,'CPF: 123.456.789-00')
    c.save();return b.getvalue()

def smart(c,raw=None):
    return c.post('/api/pdf-templates',files={'file':('proposta.pdf',raw or example(),'application/pdf')},data={'name':'Modelo inteligente','mode':'smart'})

def test_smart_import_and_share_current_customer():
    c,_,_=account();other,_,_=account()
    uploaded=smart(c);assert uploaded.status_code==200,uploaded.text
    t=uploaded.json();assert {'client','phone','kwp','price','payment'}<=set(s['key'] for s in t['slots'])
    # The original background itself must not retain the old value as pixels.
    from PIL import Image
    bg=c.get('/api/pdf-templates/'+t['id']+'/page/1')
    im=Image.open(BytesIO(bg.content)).convert('L')
    s=next(s for s in t['slots'] if s['key']=='client')
    crop=im.crop((int((s['x']+.5)*im.width/100),int(s['y']*im.height/100),int((s['x']+s['w']-1)*im.width/100),int((s['y']+s['h'])*im.height/100)))
    assert min(crop.getdata())>180
    lead=record(c,'leads',{'name':'Cliente Atual','phone':'81999991111'})
    eq=record(c,'equipment',{'name':'Painel','price':500,'stock':10})
    q=c.post('/api/v17/quotes',json={'leadId':lead,'kwp':3,'items':[{'equipmentId':eq,'quantity':2}],'paymentTerms':'Entrada de R$ 500,00'}).json()
    path='/api/pdf-templates/'+t['id']+'/proposal/'+q['id']
    pdf=c.post(path,json={});assert pdf.status_code==200,pdf.text
    txt=PdfReader(BytesIO(pdf.content)).pages[0].extract_text()
    assert 'Cliente Atual' in txt and '81999991111' in txt and 'R$ 1.000,00' in txt and '3,00 kWp' in txt
    assert 'Cliente Antigo' not in txt and '20.000' not in txt
    assert other.post(path,json={}).status_code==404
    share=c.post('/api/v17/quotes/'+q['id']+'/share',json={'templateId':t['id']});assert share.status_code==200,share.text
    headers={'x-quote-token':share.json()['path'].split('#')[1]}
    shared=c.get('/api/v17/public/quote/pdf',headers=headers);assert shared.status_code==200
    assert 'Cliente Atual' in PdfReader(BytesIO(shared.content)).pages[0].extract_text()
    assert c.post('/api/v23/public/quote/activity?first=true',headers=headers).status_code==200
    assert c.get('/api/v17/quotes/'+q['id']).json()['activity']['views']==1

def test_smart_refuses_unrecognized_or_unmapped_sensitive_data():
    c,_,_=account()
    b=BytesIO();cv=canvas.Canvas(b);cv.drawString(40,700,'Documento sem campos reconhecíveis');cv.save()
    assert smart(c,b.getvalue()).status_code==422
    assert smart(c,example(unknown=True)).status_code==422
    assert c.get('/api/pdf-templates').json()==[]
