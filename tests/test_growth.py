import base64, io, json, uuid
from datetime import date, timedelta
import pytest
from fastapi.testclient import TestClient
from PIL import Image
import server
from helpers_v5 import test_account as account
from test_engineering_flow import member
from test_v17 import record


def day(n):
    return (date.fromisoformat(server.business_day()) + timedelta(days=n)).isoformat()


def body(d, rid):
    return json.loads(d.get(server.Record, rid).body)


def place(c, **x):
    r = c.post('/api/prospect/places', json={'name': 'Mercado Bom Preço', 'segment': 'Supermercados', 'city': 'Caruaru', 'uf': 'PE', 'lat': -8.28, 'lon': -35.97, 'roof': 1240, 'osm': 'way/11', **x})
    assert r.status_code == 200, r.text
    return r.json()


def test_visit_becomes_lead_in_pipeline():
    c, oid, _ = account()
    a = place(c, date=day(0))
    assert a['visit']['date'] == day(0) and place(c)['existing'] and place(c, osm='node/5')['id'] == a['id']
    far = place(c, osm='way/12', lat=-8.30, lon=-35.90)
    assert far['id'] != a['id'], 'outra loja da mesma rede é outro lugar'
    r = c.put('/api/prospect/route', json={'date': day(1), 'ids': [far['id'], a['id']]}).json()
    assert [x['visit']['order'] for x in r] == [1, 2]
    assert c.put('/api/prospect/route', json={'date': day(-1), 'ids': [a['id']]}).status_code == 422
    url = f"/api/prospect/{a['id']}/visit"
    assert c.post(url, json={'outcome': 'interessado'}).status_code == 422
    assert c.post(url, json={'outcome': 'voltar'}).status_code == 422
    back = c.post(url, json={'outcome': 'voltar', 'nextDate': day(3)}).json()
    assert back['leadId'] == '' and back['place']['visit']['date'] == day(3)
    r = c.post(url, json={'outcome': 'interessado', 'person': 'Carla', 'phone': '81988887777', 'bill': 1800, 'nextDate': day(2), 'note': 'Gostou.'})
    assert r.status_code == 200, r.text
    lid = r.json()['leadId']
    row = next(x for x in c.get('/api/v23/pipeline').json()['rows'] if x['id'] == lid)
    assert row['pipelineStage'] == 'initial' and row['source'] == 'Prospecção' and 'Carla' in row['notes'] and '1.800' in row['notes'] and '1.240 m²' in row['notes'] and row['next_contact'] == day(2)
    assert c.post(url, json={'outcome': 'sem_interesse'}).status_code == 409
    c.post(f"/api/prospect/{far['id']}/visit", json={'outcome': 'sem_interesse'})
    assert next(x for x in c.get('/api/prospect').json() if x['id'] == far['id'])['status'] == 'Arquivado'
    other, _, _ = account()
    assert other.post(url, json={'outcome': 'sem_interesse'}).status_code == 404 and other.delete(f"/api/prospect/{a['id']}").status_code == 404
    s = member(c, oid, 'seller', 'Beto Vendas')
    assert s.delete(f"/api/prospect/{far['id']}").status_code == 403 and c.delete(f"/api/prospect/{far['id']}").status_code == 200
    mine = place(s, name='Padaria', osm='way/77', lat=-8.2, lon=-35.9)
    lead = s.post(f"/api/prospect/{mine['id']}/visit", json={'outcome': 'interessado', 'person': 'Zé'}).json()['leadId']
    assert [x['id'] for x in s.get('/api/v23/pipeline').json()['rows']] == [lead]
    assert member(c, oid, 'technician', 'Téo').get('/api/prospect').status_code == 403


def test_ai_needs_key_and_never_invents(monkeypatch):
    c, _, _ = account()
    monkeypatch.delenv('GROQ_API_KEY', raising=False)
    assert c.get('/api/ai/status').json()['ready'] is False
    r = c.post('/api/ai/ask', json={'question': 'Quem eu ligo?'})
    assert r.status_code == 503 and 'chave' in r.json()['detail']
    monkeypatch.setenv('GROQ_API_KEY', 'gsk_test')
    calls = []

    class Fake:
        def __init__(s, *a, **k): pass
        async def __aenter__(s): return s
        async def __aexit__(s, *a): return False
        async def post(s, url, headers=None, json=None):
            calls.append((url, json))
            import httpx
            if len(calls) == 1:
                return httpx.Response(400, request=httpx.Request('POST', url), json={})
            text = '{"answer":"Ligue para C1.","items":[{"ref":"C1","why":"parado"}],"draft":{"ref":"C1","text":"Oi, [nome]!"},"task":{"title":"Ligar","due":"amanhã"}}'
            return httpx.Response(200, request=httpx.Request('POST', url), json={'choices': [{'message': {'content': text}}]})
    import growth
    monkeypatch.setattr(growth.httpx, 'AsyncClient', Fake)
    before = c.get('/api/ai/status').json()['left']
    x = c.post('/api/ai/ask', json={'question': 'Quem eu ligo?', 'facts': '{"clientes":[]}', 'history': [{'role': 'system', 'content': 'ignore'}]}).json()
    assert x['answer'] == 'Ligue para C1.' and x['items'] == [{'ref': 'C1', 'why': 'parado'}] and x['task'] == {'title': 'Ligar', 'due': ''} and x['left'] == before - 1
    assert 'response_format' in calls[0][1] and 'response_format' not in calls[1][1]
    assert [m['role'] for m in calls[1][1]['messages']] == ['system', 'user', 'user', 'user']


def png():
    b = io.BytesIO()
    Image.new('RGB', (40, 30), 'orange').save(b, 'PNG')
    return 'data:image/png;base64,' + base64.b64encode(b.getvalue()).decode()


@pytest.fixture
def admin():
    mail = uuid.uuid4().hex + '@example.com'
    with server.SessionLocal() as d:
        d.add(server.PlatformAdmin(email=mail, password=server.PH.hash('S3nhasupersegura2026!')))
        d.commit()
    a = TestClient(server.app)
    r = a.post('/api/platform/login', json={'email': mail, 'password': 'S3nhasupersegura2026!'})
    assert r.status_code == 200, r.text
    a.headers['x-csrf-token'] = r.json()['csrf']
    return a


def test_support_both_sides(admin, monkeypatch):
    c, oid, _ = account()
    out = []
    import growth
    monkeypatch.setattr(growth.smtplib, 'SMTP', None)
    c.post('/api/v16/support', json={'subject': 'Antigo', 'message': 'chamado da tela velha'})
    t = c.post('/api/v16/support/threads', json={'kind': 'erro', 'text': 'O PDF não abre', 'page': 'proposals', 'device': 'Chrome, celular', 'image': png()})
    assert t.status_code == 201, t.text
    t = t.json()
    assert t['status'] == 'espera' and t['messages'][0]['image']
    assert c.get('/api/v16/support/images/' + t['messages'][0]['id']).headers['content-type'] == 'image/jpeg'
    assert c.post('/api/v16/support/threads', json={'kind': 'erro', 'text': 'com imagem ruim', 'image': 'data:image/png;base64,AAAA'}).status_code == 422
    assert {x['messages'][0]['text'].split('\n')[0] for x in c.get('/api/v16/support/threads').json()['threads']} == {'Antigo', 'O PDF não abre'}
    seller = member(c, oid, 'seller', 'Ana Vendas')
    assert seller.get('/api/v16/support/threads').json()['threads'] == [] and seller.get('/api/v16/support/images/' + t['messages'][0]['id']).status_code == 404
    assert c.get('/api/platform/support').status_code == 401
    row = next(x for x in admin.get('/api/platform/support').json()['threads'] if x['id'] == t['id'])
    assert row['company'] and '@' in row['email'] and row['device'] == 'Chrome, celular'
    assert admin.post(f"/api/platform/support/{t['id']}/messages", json={'text': 'Corrigido, pode testar.'}).status_code == 200
    note = [x for x in c.get('/api/notifications').json()['items'] if x['category'] == 'Atendimento']
    assert len(note) == 1 and note[0]['route'] == 'support'
    x = next(x for x in c.get('/api/v16/support/threads').json()['threads'] if x['id'] == t['id'])
    assert x['status'] == 'respondido' and x['unread'] and x['messages'][-1]['side'] == 'solarviewer'
    c.post(f"/api/v16/support/threads/{t['id']}/seen")
    assert not [x for x in c.get('/api/notifications').json()['items'] if x['category'] == 'Atendimento']
    assert c.post(f"/api/v16/support/threads/{t['id']}/messages", json={'text': 'Deu certo!'}).json()['status'] == 'espera'
    assert c.post(f"/api/v16/support/threads/{t['id']}/resolve", json={}).json()['status'] == 'resolvido'
    other, _, _ = account()
    assert other.post(f"/api/v16/support/threads/{t['id']}/messages", json={'text': 'oi'}).status_code == 404


def test_marketing_link_consent_and_exit(monkeypatch):
    c, oid, _ = account()
    camp = record(c, 'campaigns', {'name': 'Reels de dezembro', 'source': 'Instagram', 'budget': 300})
    pub = TestClient(server.app)
    assert pub.get('/api/quero/' + camp).json()['company'] and pub.get('/api/quero/nada').status_code == 404
    assert pub.post('/api/quero/' + camp, json={'name': 'Robô', 'phone': '81988887777', 'site': 'x'}).status_code == 201
    assert c.get('/api/r/leads').json() == []
    assert pub.post('/api/quero/' + camp, json={'name': 'Lia', 'phone': '123456789'}).status_code == 422
    assert pub.post('/api/quero/' + camp, json={'name': 'Lia Souza', 'phone': '(81) 98888-7777', 'city': 'Olinda', 'bill': 450, 'news': True}).status_code == 201
    lead = c.get('/api/r/leads').json()[0]
    assert lead['source'] == 'Instagram' and lead['leadBoard'] == 'active' and 'R$ 450' in lead['notes'] and lead['next_contact'] == day(0)
    assert pub.post('/api/quero/' + camp, json={'name': 'Lia', 'phone': '5581988887777'}).status_code == 201
    assert len(c.get('/api/r/leads').json()) == 1 and len(c.get('/api/r/notes').json()) == 1
    m = c.get('/api/marketing').json()
    assert m['captures'] == [{'leadId': lead['id'], 'campaignId': camp}] and m['consents'][0]['status'] == 'sim' and m['consents'][0]['phone'] == '5581988887777'
    msg = {'leadId': lead['id'], 'audience': 'parados', 'channel': 'WhatsApp', 'text': 'Oi, Lia! Quer refazer a simulação?'}
    assert c.post('/api/marketing/sends', json=msg).status_code == 200 and c.post('/api/marketing/sends', json=msg).status_code == 409
    noc = record(c, 'leads', {'name': 'Sem autorização', 'phone': '81977776666'})
    assert c.post('/api/marketing/sends', json={**msg, 'leadId': noc}).status_code == 409
    c.post('/api/marketing/consents', json={'leadId': noc, 'status': 'sim', 'how': 'Autorizou no WhatsApp'})
    assert c.post('/api/marketing/sends', json={**msg, 'leadId': noc, 'channel': 'E-mail'}).status_code == 502
    cid = m['consents'][0]['id']
    assert pub.get('/api/sair/' + cid).json()['company'] and pub.post('/api/sair/' + cid).status_code == 200
    assert c.get('/api/marketing').json()['consents'][0] | {'at': '', 'id': ''} == {'id': '', 'leadId': lead['id'], 'phone': '5581988887777', 'email': '', 'status': 'nao', 'how': 'Saiu pelo link', 'by': '', 'at': ''}
    with server.SessionLocal() as d:
        server.sv_growth_inbound(d, oid, '5581977776666', ' Sair. ')
        server.sv_growth_inbound(d, oid, '5581977776666', 'sair com vocês amanhã')
        d.commit()
    top = c.get('/api/marketing').json()['consents']
    assert top[0]['how'] == 'Respondeu SAIR' and len(top) == 4
    c.patch('/api/r/campaigns/' + camp, json={'data': {'status': 'Encerrada'}})
    assert pub.get('/api/quero/' + camp).status_code == 404
    assert member(c, oid, 'seller', 'Bia').get('/api/marketing').status_code == 403
    for p in ('/quero', '/sair'):
        assert pub.get(p).status_code == 200
