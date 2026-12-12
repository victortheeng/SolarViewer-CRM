import io
import fitz
from cryptography.fernet import Fernet
import server
from helpers_v5 import test_account
from test_v17 import record

def pdf_template(fields):
    doc=fitz.open()
    p=doc.new_page()
    for i,key in enumerate(fields):
        w=fitz.Widget();w.field_name=key;w.field_type=fitz.PDF_WIDGET_TYPE_TEXT
        w.rect=fitz.Rect(50,40+i*32,500,66+i*32);p.add_widget(w)
    raw=doc.tobytes();doc.close()
    return raw

def test_power_template_and_document_isolation(monkeypatch):
    monkeypatch.setattr(server,'FERNET',Fernet(Fernet.generate_key()))
    c,oid,_=test_account();foreign,_,_=test_account()
    lid=record(c,'leads',{'name':'Cliente Procuração','city':'Recife','state':'PE','phone':'81999999999','email':'cliente@example.com'})
    map_result=c.get('/api/v23/lead-map')
    assert map_result.status_code==200,map_result.text
    mapped=next(x for x in map_result.json()['leads'] if x['id']==lid)
    assert mapped['created']
    lookup=c.get('/api/sv26/power-leads',params={'q':'Cliente Procuração'})
    assert lookup.status_code==200,lookup.text
    assert lookup.json()[0]['id']==lid
    assert foreign.get('/api/sv26/power-leads',params={'q':'Cliente Procuração'}).json()==[]
    fields={'nome':'Cliente Procuração','cpf':'52998224725','email':'cliente@example.com','telefone':'81999999999','cidade':'Recife'}
    body={'leadId':lid,'fields':fields}
    assert c.post('/api/sv26/powers',json=body).status_code==409
    model=pdf_template(['nome','cpf','cidade'])
    r=c.post('/api/sv26/power-template',files={'file':('modelo.pdf',model,'application/pdf')});assert r.status_code==200,r.text
    assert foreign.get('/api/sv26/powers').json()['template'] is None
    assert c.post('/api/sv26/powers',json={**body,'fields':{**fields,'cpf':'00000000000'}}).status_code==422
    r=c.post('/api/sv26/powers',json=body);assert r.status_code==201,r.text
    pid=r.json()['id'];base='/api/sv26/powers/'+pid
    assert r.json()['status']=='draft'
    assert c.get(base+'/pdf').content.startswith(b'%PDF')
    assert foreign.get(base).status_code==404
    assert c.post(base+'/send',json={}).status_code==409
    assert c.put(base,json={**body,'fields':{**fields,'cidade':'Olinda'}}).status_code==200
    with server.SessionLocal() as d:
        from sqlalchemy import select
        t=server.Base.metadata.tables['sv433_power_documents']
        row=d.execute(select(t).where(t.c.id==pid)).mappings().one()
        assert b'52998224725' not in row['body'] and not row['pdf'].startswith(b'%PDF')
    assert c.delete(base).status_code==200
    assert c.get(base).status_code==404

def test_financing_pdf_template_configuration(monkeypatch):
    monkeypatch.setattr(server,'FERNET',Fernet(Fernet.generate_key()))
    c,_,_=test_account();foreign,_,_=test_account()
    path='/api/solar-financing-settings/template'
    valid=pdf_template(['cliente','valor_financiado'])
    bad=pdf_template(['campo_inexistente'])
    assert c.post(path,files={'file':('bad.pdf',bad,'application/pdf')}).status_code==422
    r=c.post(path,files={'file':('financiamento.pdf',valid,'application/pdf')});assert r.status_code==200,r.text
    assert r.json()['template']['variables']==['cliente','valor_financiado']
    assert foreign.get('/api/solar-financing-settings').json()['template'] is None
    assert c.delete(path).status_code==200
    assert c.get('/api/solar-financing-settings').json()['template'] is None
