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
    body={'leadId':lid,'modelMode':'custom','fields':fields}
    before_template=c.post('/api/sv26/powers',json=body)
    assert before_template.status_code==201
    assert c.get('/api/sv26/powers/'+before_template.json()['id']+'/pdf').status_code==409
    model=pdf_template(['nome','cpf','cidade'])
    r=c.post('/api/sv26/power-template',files={'file':('modelo.pdf',model,'application/pdf')});assert r.status_code==200,r.text
    assert foreign.get('/api/sv26/powers').json()['template'] is None
    invalid=c.post('/api/sv26/powers',json={**body,'fields':{**fields,'cpf':'00000000000'}})
    assert invalid.status_code==201
    assert c.get('/api/sv26/powers/'+invalid.json()['id']+'/pdf').status_code==422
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

def test_v434_native_power_and_attorney_registry(monkeypatch):
    monkeypatch.setattr(server,'FERNET',Fernet(Fernet.generate_key()))
    c,_,_=test_account();foreign,_,_=test_account()
    attorney={'name':'Empresa Procuradora','document':'12345678000199','address':'Rua de Teste, Recife - PE'}
    a=c.post('/api/sv26/power-attorneys',json=attorney)
    assert a.status_code==201,a.text
    assert c.get('/api/sv26/powers').json()['attorneys'][0]['name']==attorney['name']
    assert foreign.get('/api/sv26/powers').json()['attorneys']==[]
    fields={'nome':'Cliente Teste','cpf':'52998224725','email':'cliente@example.com','telefone':'81999999999','endereco':'Rua A, 100','cidade':'Recife','estado':'PE','procurador':attorney['name'],'documento_procurador':attorney['document'],'endereco_procurador':attorney['address']}
    body={'modelMode':'standard','fields':fields}
    r=c.post('/api/sv26/powers',json=body)
    assert r.status_code==201,r.text
    rid=r.json()['id'];assert r.json()['modelMode']=='standard'
    pdf=c.get('/api/sv26/powers/'+rid+'/pdf')
    assert pdf.status_code==200 and pdf.content.startswith(b'%PDF')
    with fitz.open(stream=pdf.content,filetype='pdf') as doc:
        assert 'PROCURAÇÃO PARTICULAR' in ''.join(p.get_text() for p in doc)
    assert c.get('/api/sv26/powers',params={'q':'52998224725'}).json()['items'][0]['id']==rid
    assert foreign.get('/api/sv26/powers',params={'q':'52998224725'}).json()['items']==[]
    assert c.get('/api/sv26/powers/'+rid).json()['modelMode']=='standard'
    assert c.put('/api/sv26/powers/'+rid,json=body).status_code==200

def test_v434_proposal_map_scope():
    c,_,_=test_account()
    lid=record(c,'leads',{'name':'Lead sem proposta','city':'Recife','state':'PE'})
    assert any(x['id']==lid for x in c.get('/api/v23/lead-map').json()['leads'])
    r=c.get('/api/v23/lead-map',params={'scope':'proposals'})
    assert r.status_code==200,r.text
    assert not any(x['id']==lid for x in r.json()['leads'])

def test_v434_reference_navigation_and_layout():
    from pathlib import Path
    app=(Path(__file__).resolve().parents[1]/'static/app.js').read_text()
    assert "['powers','Procurações']" in app
    assert "route==='powers'?sv433PowersPage()" in app
    assert "sv434-power-board" in app and "sv434-power-footer" in app
    assert "sv434-funnel-shape" in app and "sv434-chart-value" in app
    assert "sv434-finance-wrap" in app and "sv434-finance-ring" in app
    assert "scope=proposals" in app and "sv434MapLayout" in app


def test_standard_power_draft_can_be_saved_before_required_fields(monkeypatch):
    monkeypatch.setattr(server, 'FERNET', Fernet(Fernet.generate_key()))
    client, _, _ = test_account()
    other_company, _, _ = test_account()
    body = {'modelMode': 'standard', 'fields': {'cidade': 'Recife'}}
    draft = client.post('/api/sv26/powers', json=body)
    assert draft.status_code == 201, draft.text
    path = '/api/sv26/powers/' + draft.json()['id']
    assert draft.json()['status'] == 'draft'
    assert client.get(path).json()['fields']['cidade'] == 'Recife'
    assert client.get(path + '/pdf').status_code == 422
    assert other_company.get(path).status_code == 404

    body['fields'].update(nome='Cliente Teste', cpf='52998224725',
                          endereco='Rua A, 100', estado='PE',
                          procurador='Empresa Teste', documento_procurador='12345678000199')
    assert client.put(path, json=body).status_code == 200
    assert client.get(path + '/pdf').content.startswith(b'%PDF')


def test_power_attorney_can_be_registered_with_name_and_document(monkeypatch):
    monkeypatch.setattr(server, 'FERNET', Fernet(Fernet.generate_key()))
    client, _, _ = test_account()
    result = client.post('/api/sv26/power-attorneys', json={
        'name': 'Empresa Teste', 'document': '12345678000199',
    })
    assert result.status_code == 201, result.text
    assert client.get('/api/sv26/powers').json()['attorneys'][0]['id'] == result.json()['id']


def test_power_send_and_signed_document_with_simulated_clicksign(monkeypatch):
    import httpx

    monkeypatch.setattr(server, 'FERNET', Fernet(Fernet.generate_key()))
    client, _, _ = test_account()
    other_company, _, _ = test_account()
    signed_pdf = pdf_template(['nome'])
    events = []
    original_client = httpx.Client

    def simulated(request):
        events.append((request.method, request.url.path))
        if request.url.host == 'files.clicksign.com':
            return httpx.Response(200, content=signed_pdf)
        assert request.url.host == 'app.clicksign.com'
        if request.method == 'GET' and '/documents/' in request.url.path:
            return httpx.Response(200, json={'data': {
                'attributes': {'status': 'closed'},
                'links': {'files': {'signed': 'https://files.clicksign.com/signed.pdf'}},
            }})
        if request.url.path.endswith('/documents'):
            import base64
            import json
            document = json.loads(request.content)['data']['attributes']['content_base64']
            assert base64.b64decode(document.split(',', 1)[1]).startswith(b'%PDF')
        return httpx.Response(200, json={'data': {'id': 'simulado-123'}})

    monkeypatch.setattr(httpx, 'Client', lambda **kw: original_client(
        **kw, transport=httpx.MockTransport(simulated),
    ))
    config = client.put('/api/sv26/clicksign-config', json={
        'token': 'teste-sem-credencial-real', 'template': 'modelo-teste',
        'company_name': 'Representante Teste', 'company_email': 'empresa@example.com',
    })
    assert config.status_code == 200, config.text
    body = {'fields': {
        'nome': 'Cliente Teste', 'cpf': '52998224725', 'endereco': 'Rua A, 100',
        'cidade': 'Recife', 'estado': 'PE', 'procurador': 'Empresa Teste',
        'documento_procurador': '12345678000199',
    }}
    draft = client.post('/api/sv26/powers', json=body)
    path = '/api/sv26/powers/' + draft.json()['id']
    assert client.get(path + '/pdf').content.startswith(b'%PDF')
    assert client.post(path + '/send').status_code == 422
    assert not any(method == 'POST' for method, _ in events)
    body['fields'].update(email='cliente@example.com', telefone='81999999999')
    assert client.put(path, json=body).status_code == 200
    sent = client.post(path + '/send')
    assert sent.status_code == 200, sent.text
    assert sent.json()['status'] == 'sent'
    assert client.post(path + '/send').status_code == 409
    assert events.count(('POST', '/api/v3/envelopes')) == 1
    assert client.put(path, json=body).status_code == 409
    assert client.post(path + '/sync').json()['status'] == 'signed'
    assert client.get(path + '/pdf?signed=true').content == signed_pdf
    assert other_company.get(path + '/pdf?signed=true').status_code == 404


def test_standard_power_title_is_configurable_per_company(monkeypatch):
    monkeypatch.setattr(server, 'FERNET', Fernet(Fernet.generate_key()))
    client, _, _ = test_account()
    other_company, _, _ = test_account()
    title = 'Mandato Solar da Integradora'
    settings = client.post('/api/sv26/power-template', files={'standardTitle': (None, title)})
    assert settings.status_code == 200, settings.text
    assert client.get('/api/sv26/powers').json()['standardTitle'] == title
    assert other_company.get('/api/sv26/powers').json()['standardTitle'] != title
    draft = client.post('/api/sv26/powers', json={'fields': {
        'nome': 'Cliente Teste', 'cpf': '52998224725', 'endereco': 'Rua A, 100',
        'cidade': 'Recife', 'estado': 'PE', 'procurador': 'Empresa Teste',
        'documento_procurador': '12345678000199',
    }})
    pdf = client.get('/api/sv26/powers/' + draft.json()['id'] + '/pdf')
    with fitz.open(stream=pdf.content, filetype='pdf') as doc:
        assert title in doc[0].get_text()
