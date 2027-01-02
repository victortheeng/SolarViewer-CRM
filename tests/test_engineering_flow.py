import io, json, uuid
from datetime import date, timedelta
import pytest
from fastapi.testclient import TestClient
from PIL import Image
import server, eng_core
from helpers_v5 import test_account as account
from test_v17 import record
from test_operations_workspace import sale


def jpg(color='orange'):
    b = io.BytesIO()
    Image.new('RGB', (60, 40), color).save(b, 'JPEG')
    return b.getvalue()


def member(c, oid, role, name):
    email = uuid.uuid4().hex + '@example.com'
    with server.SessionLocal() as d:
        d.add(server.User(org_id=oid, name=name, email=email, password=server.PH.hash('S3nhasupersegura2026!'), role=role))
        d.commit()
    t = TestClient(server.app)
    r = t.post('/api/auth/login', json={'email': email, 'password': 'S3nhasupersegura2026!'})
    assert r.status_code == 200, r.text
    t.headers['x-csrf-token'] = r.json()['csrf']
    return t


@pytest.fixture
def obra(monkeypatch):
    c, oid, _ = account()
    lid = record(c, 'leads', {'name': 'Joana Lima', 'phone': '(81) 98888-7777', 'address': 'Rua das Flores, 20', 'city': 'Olinda', 'state': 'PE'})
    eid = record(c, 'equipment', {'name': 'Módulo 620 W', 'price': 500, 'stock': 50, 'power': 620})
    pid, ids = sale(c, lid, eid)
    assert c.get('/api/eng').json()['obras'] == [] and c.get('/api/eng').json()['waiting'] == 1
    monkeypatch.setattr(server, 'sv_ops_admin_released', lambda d, o, rid: rid == ids['contracts'])
    b = c.get('/api/eng').json()
    assert [x['id'] for x in b['obras']] == [pid] and b['obras'][0]['view']['phase'] == 'visita'
    return c, oid, pid, ids


def act(c, pid, action, data=None, code=200):
    r = c.post(f'/api/eng/{pid}/act', json={'action': action, 'data': data or {}})
    assert r.status_code == code, (action, r.text)
    return r.json()


def send(c, pid, cat, client=''):
    r = c.post(f'/api/eng/{pid}/files', data={'cat': cat, 'client': client}, files={'file': (cat + '.jpg', jpg(), 'image/jpeg')})
    assert r.status_code == 201, r.text
    return r.json()['fileId']


def rec(c, kind, pid):
    return next(x for x in c.get('/api/r/' + kind).json() if x.get('proposalId') == pid)


def day(n):
    return (date.fromisoformat(server.business_day()) + timedelta(days=n)).isoformat()


def finish(c, pid):
    act(c, pid, 'visit.save', {'fields': {'roof': 'Cerâmico', 'structure': 'Madeira', 'shadow': 'Nenhuma', 'entry': 'Bifásico', 'breaker': 50, 'cable': 10, 'distRoof': 10, 'distPanel': 5}})
    for p in eng_core.FLOW['surveyPhotos']:
        send(c, pid, p['id'])
    act(c, pid, 'visit.finish')
    for q in eng_core.FLOW['projectDocs']:
        send(c, pid, 'doc_' + q['id'])
    act(c, pid, 'project.approve')


def test_whole_project_keeps_every_old_record_in_step(obra):
    c, oid, pid, ids = obra
    assert act(c, pid, 'project.approve', code=409)['detail'].startswith('Conclua ou dispense a visita')
    act(c, pid, 'visit.schedule', {'date': day(0), 'time': '09:00', 'tech': 'Beto'})
    finish(c, pid)
    assert rec(c, 'engineering', pid)['status'] == 'Aprovado'
    act(c, pid, 'project.save', {'gridOwner': 'João'})
    act(c, pid, 'grid.send', {'protocol': 'P-77', 'due': day(-1)}, code=409)
    x = act(c, pid, 'grid.send', {'protocol': 'P-77', 'utility': 'Neoenergia PE', 'due': day(7)})
    assert x['state']['grid']['due'] == day(7)
    assert next(t for t in x['view']['todos'] if t['phase'] == 'parecer')['who'] == 'João'
    fid = send(c, pid, 'grid_identity', '1')
    assert not next(f for f in c.get('/api/eng/' + pid).json()['files'] if f['id'] == fid)['client']
    send(c, pid, 'grid_receipt')
    assert rec(c, 'homologations', pid)['status'] == 'Em análise' and rec(c, 'homologations', pid)['protocol'] == 'P-77'
    act(c, pid, 'grid.reject', {'reason': 'Diagrama unifilar'})
    assert rec(c, 'homologations', pid)['status'] == 'Recusado'
    act(c, pid, 'grid.send', {'protocol': 'P-78'})
    act(c, pid, 'grid.approve')
    x = act(c, pid, 'goods.order', {'eta': day(4), 'amount': '1500,50', 'supplier': 'Distribuidora'})
    buy = rec(c, 'purchases', pid)
    assert buy['status'] == 'Comprado' and buy['amount'] == 1500.5 and 'Módulo 620 W' in buy['items'] and x['purchase']['id'] == buy['id']
    assert rec(c, 'deliveries', pid)['status'] == 'Pendente'
    pay = c.post(f"/api/operations/{pid}/purchase/{buy['id']}/payable", json={})
    assert pay.status_code == 200, pay.text
    act(c, pid, 'work.schedule', {'date': day(0), 'days': 2, 'team': 'Equipe A'})
    act(c, pid, 'work.start', code=409)
    act(c, pid, 'goods.receive')
    assert rec(c, 'purchases', pid)['status'] == 'Recebido' and rec(c, 'deliveries', pid)['status'] == 'Entregue'
    act(c, pid, 'work.start')
    for q in eng_core.FLOW['installChecks']:
        act(c, pid, 'work.check', {'id': q['id']})
    act(c, pid, 'work.finish', code=409)
    for p in eng_core.FLOW['installPhotos']:
        send(c, pid, p['id'])
    act(c, pid, 'work.save', {'serial': 'SN-1'})
    act(c, pid, 'work.finish')
    assert rec(c, 'installations', pid)['status'] == 'Concluída' and rec(c, 'installations', pid)['progress'] == 100
    x = act(c, pid, 'grid.ask', {'protocol': 'V-15', 'due': day(6)})
    assert x['state']['grid']['inspectionProtocol'] == 'V-15' and x['state']['grid']['askDue'] == day(6)
    act(c, pid, 'project.save', {'inspectionDate': day(2)})
    act(c, pid, 'grid.inspect', {'ok': True})
    end = act(c, pid, 'grid.meter', {'meter': 'M-55'})
    assert end['state']['grid']['meterNumber'] == 'M-55'
    act(c, pid, 'grid.meter', code=409)
    assert end['view']['phase'] == 'ligada' and end['view']['percent'] == 100
    assert rec(c, 'homologations', pid)['status'] == 'Concluído'
    plants = [p for p in c.get('/api/r/plants').json() if p['proposalId'] == pid]
    assert len(plants) == 1 and plants[0]['status'] == 'Ativa'
    # as telas antigas continuam lendo a mesma obra, e cada cadastro existe uma vez só
    old = c.get('/api/operations/' + pid).json()
    assert old['stage'] == 'Entregue' and all(len(old['records'][k]) == 1 for k in ('engineering', 'homologations', 'purchases', 'deliveries', 'installations'))
    assert old['finance']['expensesRecorded'] == 1500.5



def test_installation_requires_grid_approval_even_with_material(obra):
    c, oid, pid, ids = obra
    act(c, pid, 'visit.schedule', {'date': day(0), 'time': '09:00', 'tech': 'Beto'})
    finish(c, pid)
    act(c, pid, 'goods.order', {'eta': day(4), 'amount': 1500})
    act(c, pid, 'goods.receive')
    act(c, pid, 'work.schedule', {'date': day(0), 'team': 'Equipe A'})

    def blocked():
        for action in ('work.route', 'work.start'):
            r = act(c, pid, action, code=409)
            assert 'parecer aprovado' in r['detail']
        state = c.get('/api/eng/' + pid).json()
        assert not state['state']['work']['startedAt'] and not state['state']['work']['route']
        assert state['view']['done']['materiais'] and not state['view']['done']['parecer']
        assert any(t['phase'] == 'instalacao' and t['wait'] == 'concessionária' for t in state['view']['todos'])

    blocked()
    act(c, pid, 'grid.send', {'protocol': 'TEST-1'})
    blocked()
    act(c, pid, 'grid.reject', {'reason': 'Diagrama unifilar'})
    blocked()
    act(c, pid, 'grid.send', {'protocol': 'TEST-2'})
    act(c, pid, 'grid.approve')
    act(c, pid, 'work.route')
    x = act(c, pid, 'work.start')
    assert x['state']['work']['startedAt'] == day(0)


def test_client_link_shows_only_what_is_theirs(obra):
    c, oid, pid, ids = obra
    act(c, pid, 'visit.schedule', {'date': day(1), 'time': '10:00', 'tech': 'Beto'})
    link = c.get('/api/eng/' + pid).json()['link']
    assert link.startswith('/acompanhar#')
    web, head = TestClient(server.app), {'x-obra-token': link.split('#')[1]}
    assert web.get('/acompanhar').status_code == 200
    assert web.get('/api/acompanhar').status_code == 401 and web.get('/api/acompanhar', headers={'x-obra-token': 'x' * 43}).status_code == 401
    v = web.get('/api/acompanhar', headers=head).json()
    assert v['title'] == 'Visita técnica marcada' and v['visit']['date'] == day(1) and v['name'] == 'Joana'
    text = json.dumps(v, ensure_ascii=False)
    assert 'Lima' not in text and '98888' not in text and 'Flores' not in text and 'price' not in text

    def do(action, data=None):
        return web.post('/api/acompanhar/act', headers=head, json={'action': action, 'data': data or {}})
    assert do('visit.confirm').json()['visit']['confirmed'] is True
    assert do('visit.other', {'text': 'Prefiro à tarde'}).status_code == 200
    assert c.get('/api/eng').json()['obras'][0]['view']['next']['text'] == 'Cliente pediu outro horário: Prefiro à tarde'
    assert do('project.approve').status_code == 409 and do('goods.order').status_code == 409
    act(c, pid, 'ask.add', {'text': 'Foto da conta de luz', 'kind': 'arquivo'})
    ask = web.get('/api/acompanhar', headers=head).json()['asks'][0]
    assert do('ask.done', {'id': ask['id']}).status_code == 422
    bad = web.post('/api/acompanhar/files', headers=head, data={'ask': ask['id']}, files={'file': ('a.jpg', b'<script>', 'image/jpeg')})
    assert bad.status_code == 422
    ok = web.post('/api/acompanhar/files', headers=head, data={'ask': ask['id']}, files={'file': ('conta.jpg', jpg(), 'image/jpeg')})
    assert ok.status_code == 201 and ok.json()['asks'][0]['done'] and len(ok.json()['files']) == 1
    hidden, shown = send(c, pid, 'diario'), send(c, pid, 'diario')
    act(c, pid, 'diary.add', {'text': 'Interno', 'files': [hidden]})
    act(c, pid, 'diary.add', {'text': 'Estrutura pronta', 'files': [shown], 'client': True})
    assert web.get('/api/acompanhar/files/' + shown, headers=head).content[:3] == b'\xff\xd8\xff'
    assert web.get('/api/acompanhar/files/' + hidden, headers=head).status_code == 404
    diary = web.get('/api/acompanhar', headers=head).json()['diary']
    assert [x['text'] for x in diary] == ['Estrutura pronta']
    assert do('question', {'text': 'Preciso desligar a luz?'}).status_code == 200
    # link novo desliga o antigo
    assert c.post(f'/api/eng/{pid}/link', json={}).json()['link'] != link
    assert web.get('/api/acompanhar', headers=head).status_code == 401


def test_roles_and_companies_stay_apart(obra):
    c, oid, pid, ids = obra
    other, _, _ = account()
    assert other.get('/api/eng/' + pid).status_code == 404 and other.get('/api/eng').json()['obras'] == []
    assert other.post(f'/api/eng/{pid}/act', json={'action': 'visit.skip'}).status_code == 404
    tech, seller = member(c, oid, 'technician', 'Beto Campo'), member(c, oid, 'seller', 'Vera Vendas')
    assert seller.get('/api/eng').status_code == 403 and seller.get('/api/eng/' + pid).status_code == 403
    assert tech.get('/api/eng').json()['obras'] == [] and tech.get('/api/eng/' + pid).status_code == 404
    act(c, pid, 'visit.schedule', {'date': day(0), 'tech': 'Beto Campo'})
    x = tech.get('/api/eng/' + pid)
    assert x.status_code == 200 and x.json()['state']['messages'] == [] and 'cpf' not in x.json() and 'email' not in x.json()['info']
    act(tech, pid, 'visit.save', {'fields': {'roof': 'Laje'}})
    fid = send(tech, pid, 'telhado')
    assert tech.get(f'/api/eng/{pid}/files/{fid}').status_code == 200 and other.get(f'/api/eng/{pid}/files/{fid}').status_code == 404
    act(tech, pid, 'visit.schedule', {'date': day(1)}, code=409)
    assert tech.get('/api/eng-settings').status_code == 403
    assert tech.delete(f'/api/eng/{pid}/files/{fid}').status_code == 200


def test_messages_wait_for_a_tap_without_channel_and_go_alone_with_whatsapp(obra, monkeypatch):
    c, oid, pid, ids = obra
    act(c, pid, 'visit.schedule', {'date': day(1), 'time': '08:00', 'tech': 'Beto'})
    msgs = c.get('/api/eng/' + pid).json()['state']['messages']
    assert [m['key'] for m in msgs] == ['inicio', 'visita_agendada'] and [m['status'] for m in msgs] == ['desligada', 'fila']  # a visita marcada já leva o link, então vai uma mensagem só
    sent = []

    class Reply:
        def raise_for_status(self):
            pass

        def json(self):
            return {'messages': [{'id': 'wamid.1'}]}
    monkeypatch.setattr('engineering_flow.httpx.post', lambda url, **k: sent.append((url, k['json'])) or Reply())
    monkeypatch.setattr(server, 'read_secret', lambda d, o, k: {'whatsapp_token': 't', 'whatsapp_phone_id': '99'}.get(k, ''))
    monkeypatch.setenv('PUBLIC_BASE_URL', 'https://crm.exemplo')
    monkeypatch.setenv('SV_ENG_AUTOSEND', '1')
    assert c.put('/api/eng-settings', json={'template': 'obra_solar', 'msgs': {'a_caminho': {'on': False}}}).status_code == 200
    act(c, pid, 'message.drop', {'id': msgs[0]['id']})
    assert len(sent) == 1 and sent[0][1]['to'] == '5581988887777' and sent[0][1]['template']['name'] == 'obra_solar'
    params = [p['text'] for p in sent[0][1]['template']['components'][0]['parameters']]
    assert 'Joana, sua visita técnica está marcada' in params[0] and params[1].startswith('https://crm.exemplo/acompanhar#')
    state = c.get('/api/eng/' + pid).json()['state']
    assert [m['status'] for m in state['messages']] == ['desligada', 'enviada']
    act(c, pid, 'visit.route')
    assert len(sent) == 1  # mensagem desligada nas automações não sai
    server.sv_eng_tick(oid, force=True)
    server.sv_eng_tick(oid, force=True)
    assert len(sent) == 2 and 'amanhã' in sent[1][1]['template']['components'][0]['parameters'][0]['text']
    act(c, pid, 'link.send')
    assert len(sent) == 3 and 'Neste link você acompanha' in sent[2][1]['template']['components'][0]['parameters'][0]['text']
    assert c.get('/api/eng').json()['obras'][0]['view']['linkAt'] == server.utc().date().isoformat()


def test_old_projects_arrive_quietly_with_their_progress(monkeypatch):
    c, oid, _ = account()
    lid = record(c, 'leads', {'name': 'Cliente antigo', 'phone': '81988887777'})
    eid = record(c, 'equipment', {'name': 'Painel', 'price': 500, 'stock': 10})
    pid, ids = sale(c, lid, eid)
    monkeypatch.setattr(server, 'sv_ops_admin_released', lambda d, o, rid: rid == ids['contracts'])
    assert c.patch('/api/r/engineering/' + ids['engineering'], json={'data': {'status': 'Aprovado', 'technicalOwner': 'Lia'}}).status_code == 200
    x = c.get('/api/eng').json()['obras'][0]
    assert x['view']['phase'] == 'parecer' and x['project']['owner'] == 'Lia'
    assert c.get('/api/eng/' + pid).json()['state']['messages'] == []


def test_project_blocked_when_admin_reopens(obra, monkeypatch):
    c, oid, pid, ids = obra
    monkeypatch.setattr(server, 'sv_ops_admin_released', lambda *a: False)
    assert c.get('/api/eng').json()['obras'][0]['released'] is False
    act(c, pid, 'visit.skip', code=409)


def test_visit_without_a_sale_and_the_sale_that_comes_later(monkeypatch):
    c, oid, _ = account()
    lid = record(c, 'leads', {'name': 'Rita Alves', 'phone': '(81) 98888-1111', 'address': 'Rua Nova, 5', 'city': 'Recife', 'state': 'PE'})
    bad = c.post('/api/eng', json={'name': 'Rita', 'phone': '99'})
    assert bad.status_code == 409 and 'DDD' in bad.json()['detail']
    r = c.post('/api/eng', json={'name': 'Rita Alves', 'phone': '(81) 98888-1111', 'address': 'Rua Nova, 5', 'city': 'Recife', 'kwp': 5, 'leadId': lid, 'start': 'visita', 'date': day(1), 'time': '09:00', 'tech': 'Beto'})
    assert r.status_code == 201, r.text
    x = r.json()
    oid1, link = x['id'], x['link']
    assert x['manual'] and x['state']['visit']['date'] == day(1) and x['info']['phone'] == '5581988881111' and x['leadId'] == lid
    assert [o['id'] for o in c.get('/api/eng').json()['obras']] == [oid1]
    assert c.patch('/api/eng/' + oid1, json={'kwp': 6.2, 'utility': 'Neoenergia'}).json()['info']['kwp'] == 6.2
    finish(c, oid1)
    assert c.get('/api/eng/' + oid1).json()['view']['phase'] == 'parecer'
    assert c.get('/api/r/engineering').json() == []  # sem venda não cria cadastro solto
    guest = TestClient(server.app)
    seen = guest.get('/api/acompanhar', headers={'x-obra-token': link.split('#')[1]}).json()
    assert seen['name'] == 'Rita' and all(q['date'] or q['plan'] for q in seen['steps']) and seen['finish']
    # a venda do mesmo cliente é liberada: a obra continua de onde estava, com o mesmo link e os mesmos arquivos
    eid = record(c, 'equipment', {'name': 'Módulo 620 W', 'price': 500, 'stock': 50, 'power': 620})
    pid, ids = sale(c, lid, eid)
    monkeypatch.setattr(server, 'sv_ops_admin_released', lambda d, o, rid: rid == ids['contracts'])
    board = c.get('/api/eng').json()['obras']
    assert [o['id'] for o in board] == [pid] and not board[0]['manual'] and board[0]['view']['phase'] == 'parecer'
    now = c.get('/api/eng/' + pid).json()
    assert now['link'] == link and len(now['files']) == len(x['files']) + len(eng_core.FLOW['surveyPhotos']) + len(eng_core.FLOW['projectDocs'])
    assert any('Módulo' in i['name'] for i in now['state']['goods']['items'])
    assert guest.get('/api/acompanhar', headers={'x-obra-token': link.split('#')[1]}).status_code == 200
    assert c.delete('/api/eng/' + pid).status_code == 409


def test_manual_projects_belong_to_the_company_and_can_be_deleted():
    a, _, _ = account()
    b, oid, _ = account()
    pid = a.post('/api/eng', json={'name': 'Casa Um', 'start': 'instalacao', 'date': day(2), 'team': 'Equipe 1'}).json()['id']
    assert a.get('/api/eng/' + pid).json()['state']['work']['team'] == 'Equipe 1'
    assert b.get('/api/eng/' + pid).status_code == 404 and b.delete('/api/eng/' + pid).status_code == 404
    tech = member(b, oid, 'technician', 'Beto')
    assert tech.post('/api/eng', json={'name': 'X'}).status_code == 403
    send(a, pid, 'outro')
    assert a.delete('/api/eng/' + pid).status_code == 200 and a.get('/api/eng').json()['obras'] == []


def test_contacts_calendar_feed_and_invite(obra, monkeypatch):
    c, oid, pid, _ = obra
    record(c, 'suppliers', {'name': 'Distribuidora Leste', 'phone': '81 97777-6666'})
    cfg = c.get('/api/eng-settings').json()['settings']
    cfg['contacts'] = [{'name': 'Beto Campo', 'kind': 'equipe', 'phone': '(81) 98888-1111', 'email': 'beto@example.com'}, {'name': 'beto campo', 'kind': 'equipe'}, {'name': '', 'phone': '1'}, {'name': 'Loja', 'kind': 'x', 'phone': '12', 'email': 'ruim'}]
    cfg['links'] = {'utility': 'javascript:alert(1)', 'art': 'https://crea.example.org/art'}
    out = c.put('/api/eng-settings', json=cfg).json()
    assert out['settings']['contacts'] == [{'name': 'Beto Campo', 'kind': 'equipe', 'phone': '5581988881111', 'email': 'beto@example.com'}, {'name': 'Loja', 'kind': 'outro', 'phone': '', 'email': ''}]
    assert out['settings']['links']['utility'].startswith('https://') and out['settings']['links']['art'] == 'https://crea.example.org/art'
    assert [x['name'] for x in c.get('/api/eng').json()['suppliers']] == ['Distribuidora Leste']
    tech = member(c, oid, 'technician', 'Beto Campo')
    seen = tech.get('/api/eng').json()
    assert seen['suppliers'] == [] and seen['settings']['contacts'] == []

    sent = []

    class Mail:
        def __init__(self, *a, **k): pass
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def starttls(self, **k): pass
        def send_message(self, e): sent.append(e)
    monkeypatch.setattr('engineering_flow.smtplib.SMTP', Mail)
    act(c, pid, 'visit.schedule', {'date': day(1), 'time': '09:00', 'tech': 'Beto Campo'})
    assert sent == []  # sem o e-mail da empresa conectado, nada sai
    monkeypatch.setenv('SMTP_HOST', 'smtp.example.com')
    monkeypatch.setenv('SMTP_FROM', 'CRM <crm@example.com>')
    act(c, pid, 'visit.schedule', {'date': day(2), 'time': '14:30', 'tech': 'Beto Campo'})
    invites = [e for e in sent if e['To'] == 'beto@example.com']
    assert len(invites) == 1
    ics = next(x for x in invites[0].walk() if x.get_content_type() == 'text/calendar')
    body = ics.get_payload(decode=True).decode()
    assert ics.get_param('method') == 'REQUEST' and 'T173000Z' in body and 'Joana Lima' in body and 'ORGANIZER:mailto:crm@example.com' in body
    cfg['auto']['invite'] = False
    c.put('/api/eng-settings', json=cfg)
    act(c, pid, 'visit.schedule', {'date': day(3), 'time': '08:00', 'tech': 'Beto Campo'})
    assert len([e for e in sent if e['To'] == 'beto@example.com']) == 1

    path = out['agendas']['Beto Campo']
    anon = TestClient(server.app)
    r = anon.get(path)
    assert r.status_code == 200 and 'Visita t' in r.text and day(3).replace('-', '') in r.text and all(len(x.encode()) <= 75 for x in r.text.split('\r\n'))
    assert anon.get(path.replace('.ics', 'x.ics')).status_code == 404
    cfg['contacts'] = []
    c.put('/api/eng-settings', json=cfg)
    assert anon.get(path).status_code == 404


def test_one_client_link_also_after_the_plant_is_on(obra):
    c, oid, pid, _ = obra
    x = c.get('/api/eng/' + pid).json()
    lid, token = x['leadId'], x['link'].split('#')[1]
    guest = TestClient(server.app)
    old = c.post('/api/advanced/portal-links', json={'leadId': lid, 'days': 30}).json()['path'].split('#')[1]
    seen = guest.get('/api/portal/view', headers={'x-portal-token': old}).json()
    assert [o['path'] for o in seen['obras']] == [x['link']]  # link antigo leva para a página única
    view = guest.get('/api/acompanhar', headers={'x-obra-token': token}).json()
    assert 'energy' not in view and 'price' not in json.dumps(view)
    with server.SessionLocal() as d:
        row = d.get(server.Base.registry._class_registry['Obra'], pid) if 'Obra' in server.Base.registry._class_registry else None
        assert row is not None
        st = json.loads(row.body)
        st['doneAt'] = day(-3)
        row.body = json.dumps(st)
        plant = server.Record(org_id=oid, kind='plants', body=json.dumps({'name': 'Usina', 'proposalId': pid, 'leadId': lid, 'status': 'Ativa', 'kwp': 5}))
        d.add(plant)
        d.flush()
        for n, kwh in ((-2, 20.5), (-1, 22), (-60, 999)):
            d.add(server.PlantReading(org_id=oid, plant_id=plant.id, day=day(n), generated_kwh=kwh, expected_kwh=20))
        d.commit()
    view = guest.get('/api/acompanhar', headers={'x-obra-token': token}).json()
    assert view['energy'] == {'days': 2, 'total': 42.5, 'last': 22.0, 'lastDay': day(-1)}
    q = guest.post('/api/acompanhar/act', headers={'x-obra-token': token}, json={'action': 'question', 'data': {'text': 'O inversor apagou'}})
    assert q.status_code == 200, q.text


def test_plant_made_by_hand_is_not_doubled_when_the_job_ends(obra):
    c, oid, pid, _ = obra
    x = c.get('/api/pos/plants').json()
    assert [(p['stage'], p['obra']) for p in x['coming']] == [('obra', pid)]
    b = c.post('/api/eng', json={'name': 'Cliente avulso', 'phone': '81999990000', 'city': 'Recife - PE', 'kwp': 4.4, 'start': 'instalacao'})
    assert b.status_code == 201, b.text
    who = next(w for w in c.get('/api/pos/plants/clients').json()['clients'] if w['name'] == 'Cliente avulso')
    oid2 = who['systems'][0]['obraId']
    mine = record(c, 'plants', {'name': 'Usina — Cliente avulso', 'kwp': 4.4, 'obraId': oid2, 'status': 'Ativa'})
    assert [r for r in c.get('/api/pos/plants').json()['coming'] if r['source'] == oid2] == []
    assert mine in [p['id'] for p in c.get('/api/pos/plants').json()['plants']]

def test_study_visit_and_utility_rules(obra):
    c, oid, pid, _ = obra
    url = '/api/eng/' + pid
    lead = c.get(url).json()['leadId']
    layout = {'photo': 'private', 'shapes': [{'kind': 'roof', 'points': [[0, 0], [4, 0], [4, 3]]}]}
    with server.SessionLocal() as d:
        d.add(server.PlatformConfig(id=f'solar-study:{oid}:{lead}', value=json.dumps({'revision': 2, 'layout': layout})))
        d.commit()
    config = {'surveyRequired': ['roofWidth', 'match', 'unknown'],
              'utilities': [{'name': 'Rede PE', 'required': ['art'], 'template': '{uc}'}]}
    assert c.put('/api/eng-settings', json=config).json()['settings']['surveyRequired'] == ['roofWidth', 'match']
    x = c.get(url).json()
    assert 'photo' not in x['study'] and x['surveyStudy']['revision'] == 2
    assert 'Conferência do estudo' in x['view']['surveyMissing']
    act(c, pid, 'visit.save', {'fields': {'roofWidth': 0}}, 409)
    act(c, pid, 'visit.save', {'fields': {'match': 'Confere'}, 'revision': 1}, 409)
    act(c, pid, 'visit.save', {'fields': {'roofWidth': 4, 'match': 'Confere'}, 'revision': 2})
    assert 'Conferência do estudo' not in c.get(url).json()['view']['surveyMissing']
    act(c, pid, 'project.save', {'utility': 'rede pe'})
    assert c.get(url).json()['utilityRules']['template'] == '{uc}'
    act(c, pid, 'project.na', {'id': 'art'}, 409)
    act(c, pid, 'project.save', {'utility': 'Outra'})
    assert not c.get(url).json()['utilityRules']

