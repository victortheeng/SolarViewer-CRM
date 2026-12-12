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
    headers={'x-quote-token':share.json()['path'].rsplit('/',1)[1].removesuffix('.pdf')}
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

def image_pages():
    import fitz
    from PIL import Image
    b=BytesIO();c=canvas.Canvas(b,pagesize=(595,842));c.setFont('Helvetica',24)
    c.drawString(40,780,'Cliente: Cliente Antigo')
    c.drawString(40,720,'Valor da proposta: R$ 20.000,00')
    c.showPage();c.setFont('Helvetica',24)
    c.drawString(40,780,'Telefone: (81) 98765-4321')
    c.drawString(40,720,'Potencia instalada: 5,50 kWp')
    c.showPage();c.save()
    with fitz.open(stream=b.getvalue(),filetype='pdf') as d, fitz.open() as out:
        out.insert_pdf(d,from_page=0,to_page=0)
        pix=d[1].get_pixmap(dpi=180,alpha=False)
        p=out.new_page(width=595,height=842);p.insert_image(p.rect,pixmap=pix)
        p=out.new_page(width=595,height=842)
        p.draw_rect(fitz.Rect(40,40,555,800),color=None,fill=(0.1,0.4,0.7))
        return out.tobytes(garbage=4,deflate=True)

def test_smart_mixed_pdf_ocr_and_image_only_pages():
    c,_,_=account();r=smart(c,image_pages());assert r.status_code==200,r.text
    t=r.json();assert t['pageCount']==3
    assert {'phone','kwp'}<={s['key'] for s in t['slots'] if s['page']==2}
    from PIL import Image
    s=next(s for s in t['slots'] if s['page']==2 and s['key']=='phone')
    bg=Image.open(BytesIO(c.get('/api/pdf-templates/'+t['id']+'/page/2').content)).convert('L')
    crop=bg.crop((int((s['x']+1)*bg.width/100),int(s['y']*bg.height/100),int((s['x']+s['w']-1)*bg.width/100),int((s['y']+s['h'])*bg.height/100)))
    assert min(crop.getdata())>170
    lead=record(c,'leads',{'name':'Cliente Atual','phone':'81999991111'})
    eq=record(c,'equipment',{'name':'Painel','price':500,'stock':10})
    q=c.post('/api/v17/quotes',json={'leadId':lead,'kwp':3,'items':[{'equipmentId':eq,'quantity':2}]}).json()
    p=c.post('/api/pdf-templates/'+t['id']+'/proposal/'+q['id'],json={});assert p.status_code==200,p.text
    pages=PdfReader(BytesIO(p.content)).pages
    assert len(pages)==3 and '81999991111' in pages[1].extract_text()

def test_single_import_ui_no_mode_selector():
    from pathlib import Path
    js=(Path(__file__).resolve().parents[1]/'static'/'app.js').read_text()
    assert 'id="pdt-import-mode"' not in js
    assert "form.set('mode','placeholders')" in js

def test_select_pages_without_ocr_on_fixed_pages(monkeypatch):
    import json
    import smart_pdf_v300 as sp
    from pdf_templates import rasterize
    c,_,_=account();raw=image_pages()
    def fail(*args,**kwargs):raise AssertionError('OCR must not run on fixed pages')
    monkeypatch.setattr(sp,'ocr_records',fail)
    files={'file':('modelo.pdf',raw,'application/pdf')}
    inspect=c.post('/api/pdf-templates/inspect',files=files)
    assert inspect.status_code==200,inspect.text
    assert inspect.json()['pageCount']==3
    assert len(inspect.json()['pages'])==3
    for selection in ([],[0],[4],[1,1],['1']):
        r=c.post('/api/pdf-templates',files=files,data={'name':'Invalido','mode':'smart','selectedPages':json.dumps(selection),'confirmFixed':'true'})
        assert r.status_code==422,r.text
    r=c.post('/api/pdf-templates',files=files,data={'name':'Sem confirmacao','mode':'smart','selectedPages':'[1]'})
    assert r.status_code==422
    r=c.post('/api/pdf-templates',files=files,data={'name':'Somente primeira','mode':'smart','selectedPages':'[1]','confirmFixed':'true'})
    assert r.status_code==200,r.text
    t=r.json();assert t['pageCount']==3
    assert {s['page'] for s in t['slots']}=={1}
    assert {'client','price'}<={s['key'] for s in t['slots']}
    import base64
    for n in (2,3):
        assert c.get('/api/pdf-templates/'+t['id']+'/page/'+str(n)).content==base64.b64decode(rasterize(raw)[n-1]['jpeg'])
    slots=t['slots']+[dict(t['slots'][0],page=2)]
    assert c.put('/api/pdf-templates/'+t['id'],json={'name':'Somente primeira','slots':slots}).status_code==422

def test_automatic_import_ui():
    from pathlib import Path
    js=(Path(__file__).resolve().parents[1]/'static'/'app.js').read_text()
    assert 'data-pdt-page-choice' not in js
    assert "form.set('selectedPages'" not in js
    assert "form.set('mode','placeholders')" in js

def test_review_unknown_data_without_losing_template():
    c,_,_=account()
    files={'file':('modelo.pdf',example(unknown=True),'application/pdf')}
    result=c.post('/api/pdf-templates',files=files,data={'name':'Revisao','mode':'smart','reviewUnknown':'true'})
    assert result.status_code==200,result.text
    t=result.json();assert t['reviewRequired'] and any(s['key']=='review' for s in t['slots'])
    assert any('CPF' in x['text'] for x in t['reviewItems'])
    assert not c.get('/api/pdf-templates').json()[0]['mapped']
    assert 'reviewItems' not in c.get('/api/pdf-templates/'+t['id']).json()
    assert c.post('/api/pdf-templates/'+t['id']+'/preview',json={}).status_code==422
    lead=record(c,'leads',{'name':'Cliente Atual','phone':'81999991111'})
    eq=record(c,'equipment',{'name':'Painel','price':500,'stock':10})
    q=c.post('/api/v17/quotes',json={'leadId':lead,'kwp':3,'items':[{'equipmentId':eq,'quantity':2}]}).json()
    share='/api/v17/quotes/'+q['id']+'/share'
    assert c.post(share,json={'templateId':t['id']}).status_code==422
    slots=[s for s in t['slots'] if s['key']!='review']
    saved=c.put('/api/pdf-templates/'+t['id'],json={'name':'Revisao','slots':slots})
    assert saved.status_code==200,saved.text
    assert not saved.json()['reviewRequired']
    assert c.get('/api/pdf-templates').json()[0]['mapped']
    assert c.post(share,json={'templateId':t['id']}).status_code==200


def test_auto_import_preserves_image_only_page():
    import base64
    from pdf_templates import rasterize
    c,_,_=account();raw=image_pages()
    r=c.post('/api/pdf-templates',files={'file':('modelo.pdf',raw,'application/pdf')},data={'name':'Automatico','mode':'smart','reviewUnknown':'true'})
    assert r.status_code==200,r.text
    t=r.json();assert not t['reviewRequired']
    assert t['fixedPages']==[3]
    assert {'client','price','phone','kwp'}<={s['key'] for s in t['slots']}
    assert c.get('/api/pdf-templates/'+t['id']+'/page/3').content==base64.b64decode(rasterize(raw)[2]['jpeg'])


def test_placeholder_template_and_seller():
    c,_,_=account();b=BytesIO();cv=canvas.Canvas(b)
    cv.drawString(40,700,'[cliente]');cv.drawString(40,650,'[vendedor]');cv.drawString(40,600,'[valor_total]');cv.showPage();cv.drawString(40,700,'Institucional');cv.save()
    r=c.post('/api/pdf-templates',files={'file':('modelo.pdf',b.getvalue(),'application/pdf')},data={'name':'Colchetes','mode':'placeholders'})
    assert r.status_code==200,r.text
    t=r.json();assert t['fixedPages']==[2] and {x['key'] for x in t['slots']}=={'client','seller','price'}
    lead=record(c,'leads',{'name':'Cliente Atual'});eq=record(c,'equipment',{'name':'Painel','price':500,'stock':10})
    q=c.post('/api/v17/quotes',json={'leadId':lead,'kwp':3,'sellerName':'Vendedor Escolhido','items':[{'equipmentId':eq,'quantity':2}]})
    assert q.status_code==201,q.text
    pdf=c.post('/api/pdf-templates/'+t['id']+'/proposal/'+q.json()['id'],json={});assert pdf.status_code==200,pdf.text
    txt=PdfReader(BytesIO(pdf.content)).pages[0].extract_text();assert 'Teste proprietário' in txt and 'Vendedor Escolhido' not in txt and 'Cliente Atual' in txt and '[vendedor]' not in txt


def test_placeholder_baseline_and_repeated_tokens():
    import fitz
    from pdf_templates import placeholder_pdf, rasterize, render, Slot
    b=BytesIO();c=canvas.Canvas(b,pagesize=(595,842));c.setFont('Helvetica-Bold',18)
    c.drawString(100,500,'[cliente]');c.drawString(100,450,'[cliente]');c.save()
    raw,slots=placeholder_pdf(b.getvalue());assert len(slots)==2
    out=render(rasterize(raw),[Slot.model_validate(s) for s in slots],{'client':'Nome completo'}, {})
    with fitz.open(stream=out,filetype='pdf') as d:
        spans=[s for b in d[0].get_text('dict')['blocks'] for l in b.get('lines',[]) for s in l['spans']]
        assert len(spans)==2
        assert all(abs(s['origin'][0]-100)<.1 for s in spans)
        assert sorted(round(s['origin'][1],1) for s in spans)==[342.0,392.0]

def test_placeholder_extra_variables():
    from pdf_templates import PLACEHOLDERS,proposal_values
    for k in ('bairro','cep','cnpj','estado','origem','observacoes','qtd_inversores','marca_modulo','potencia_modulo','sistema','tarifa','irradiacao'):
        assert k in PLACEHOLDERS
    v=proposal_values({'sellerName':'Ana','price':1000},{'district':'Centro','cep':'50000-000'}, {},'Empresa','','01/01/2026',{})
    assert v['district']=='Centro' and v['cep']=='50000-000' and v['seller']=='Ana'


def test_placeholder_above_graphical_rule():
    import fitz
    from pdf_templates import placeholder_pdf,rasterize,render,Slot
    b=BytesIO();c=canvas.Canvas(b,pagesize=(595,842));c.setFont('Helvetica-Bold',18)
    c.setStrokeColorRGB(.05,.08,.2);c.line(95,504,450,504);c.drawString(100,500,'[cliente]');c.save()
    raw,slots=placeholder_pdf(b.getvalue())
    out=render(rasterize(raw),[Slot.model_validate(s) for s in slots],{'client':'Nome completo'}, {})
    with fitz.open(stream=out,filetype='pdf') as d:
        span=d[0].get_text('dict')['blocks'][-1]['lines'][0]['spans'][0]
        assert span['origin'][1]<338-2

def test_document_preview_embedded():
    from pathlib import Path
    js=(Path(__file__).resolve().parents[1]/'static'/'app.js').read_text()
    assert 'Abrir PDF em nova aba' not in js
    assert 'data-sv299-inline' in js
    assert '>Revogar link</button>' not in js


def test_placeholder_upload_above_eight_mib():
    c,_,_=account();b=BytesIO();cv=canvas.Canvas(b);cv.drawString(40,700,'[cliente]');cv.drawString(40,650,'[valor_total]');cv.save()
    raw=b.getvalue().replace(b'%PDF-1.3\n',b'%PDF-1.3\n',1)
    # Insert a large legal PDF comment before EOF, after the existing xref.
    raw=raw.replace(b'%%EOF',b'%'+b'x'*(9*1024*1024)+b'\n%%EOF',1)
    assert len(raw)>8*1024*1024
    r=c.post('/api/pdf-templates',files={'file':('grande.pdf',raw,'application/pdf')},data={'name':'Grande','mode':'placeholders'})
    assert r.status_code==200,r.text
    assert {s['key'] for s in r.json()['slots']}=={'client','price'}
    assert c.post('/api/v21/bill/text',content=b'x'*(8*1024*1024+1),headers={'content-type':'application/json'}).status_code==413
    assert c.post('/api/pdf-templates',content=b'x'*(13*1024*1024+1),headers={'content-type':'multipart/form-data; boundary=test'}).status_code==413
