"""Tarefas que nascem sozinhas, metas calculadas, leitura das usinas e chamados."""
import json
from datetime import date, timedelta
import httpx, pytest
from fastapi.testclient import TestClient
import server, solar_portals
from helpers_v5 import test_account as account
from test_v17 import record
from test_operations_workspace import sale
from test_engineering_flow import member

T = server.business_day()


def day(n):
    return (date.fromisoformat(T) + timedelta(days=n)).isoformat()


@pytest.fixture
def key(monkeypatch):
    from cryptography.fernet import Fernet
    monkeypatch.setattr(server, 'FERNET', Fernet(Fernet.generate_key()))


def ok(r, code=200):
    assert r.status_code == code, r.text
    return r.json()


def plant(c, **k):
    return record(c, 'plants', {'name': 'Usina — Maria', 'kwp': 6, 'status': 'Ativa', 'city': 'Olinda', 'state': 'PE', 'installedAt': day(-200), **k})


def test_day_brings_facts_and_respects_roles():
    c, oid, _ = account()
    lid = record(c, 'leads', {'name': 'Ana', 'phone': '81999990000', 'next_contact': day(-1), 'source': 'Instagram'})
    record(c, 'tasks', {'title': 'Comprar cabo', 'due': T})
    record(c, 'transactions', {'name': 'Parcela 1', 'amount': 500, 'type': 'Entrada', 'due': day(-3), 'leadId': lid})
    record(c, 'transactions', {'name': 'Paga', 'amount': 500, 'type': 'Entrada', 'due': day(-3), 'paid': True})
    x = ok(c.get('/api/pos/day'))
    assert [l['name'] for l in x['leads']] == ['Ana'] and [t['title'] for t in x['tasks']] == ['Comprar cabo']
    assert [(o['name'], o['client']) for o in x['owed']] == [('Parcela 1', 'Ana')]
    s = member(c, oid, 'seller', 'Vendedor')
    y = ok(s.get('/api/pos/day'))
    assert y['leads'] == [] and y['owed'] == [] and y['plants'] == [] and y['tasks'] == []
    assert ok(member(c, oid, 'technician', 'Beto').get('/api/pos/day'))['owed'] == []


def test_finish_return_moves_the_client_and_undo_restores():
    c, _, _ = account()
    other, _, _ = account()
    lid = record(c, 'leads', {'name': 'Ana', 'next_contact': T})
    k = f'lead:{lid}:{T}'
    assert other.post('/api/pos/auto', json={'key': k, 'action': 'done'}).status_code == 404
    ok(c.post('/api/pos/auto', json={'key': k, 'action': 'done', 'next': day(3), 'title': 'Falar com Ana'}))
    lead = ok(c.get('/api/r/leads/' + lid))
    assert lead['next_contact'] == day(3) and lead['lastContactAt'] == T
    assert ok(c.get('/api/pos/day'))['marks'][k]['done'] == T
    ok(c.post('/api/pos/auto', json={'key': k, 'action': 'undo'}))
    assert ok(c.get('/api/r/leads/' + lid))['next_contact'] == T and ok(c.get('/api/pos/day'))['marks'] == {}
    for bad in ({'key': 'x:1', 'action': 'done'}, {'key': k, 'action': 'apagar'}, {'key': k, 'action': 'snooze', 'until': T}, {'key': k, 'action': 'snooze', 'until': day(-2)}, {'key': k, 'action': 'assign', 'who': 'Ninguém'}):
        assert c.post('/api/pos/auto', json=bad).status_code == 422
    ok(c.post('/api/pos/auto', json={'key': k, 'action': 'snooze', 'until': day(1)}))
    ok(c.post('/api/pos/auto', json={'key': k, 'action': 'assign', 'who': 'Teste proprietário'}))
    assert ok(c.get('/api/pos/day'))['marks'][k] == {'until': day(1), 'who': 'Teste proprietário'}


def test_goals_count_real_sales():
    c, oid, _ = account()
    lid = record(c, 'leads', {'name': 'Cliente'})
    eid = record(c, 'equipment', {'name': 'Painel', 'price': 500, 'stock': 10})
    sale(c, lid, eid)
    record(c, 'goals', {'name': 'Vendas do mês', 'metric': 'vendas', 'every': 'mes', 'target': 50000})
    x = ok(c.get('/api/pos/goals'))
    assert x['goals'][0]['metric'] == 'vendas' and len(x['sales']) == 1 and x['sales'][0]['d'] == T and x['sales'][0]['v'] > 0 and x['sales'][0]['k'] == 3
    assert x['leads'] == [{'d': T, 'who': 'Teste proprietário'}]
    s = member(c, oid, 'seller', 'Vendedor')
    assert ok(s.get('/api/pos/goals'))['goals'] == []
    record(c, 'goals', {'name': 'Meta do vendedor', 'metric': 'leads', 'every': 'mes', 'target': 10, 'owner': 'Vendedor'})
    y = ok(s.get('/api/pos/goals'))
    assert [g['owner'] for g in y['goals']] == ['Vendedor'] and y['sales'] == [] and y['leads'] == []


def test_readings_alert_and_never_override_the_portal():
    c, oid, _ = account()
    other, _, _ = account()
    pid = plant(c)
    url = f'/api/pos/plants/{pid}/readings'
    assert ok(c.post(url, json={'rows': [[day(-n), 25] for n in range(1, 20)]}))['saved'] == 19
    x = ok(c.get('/api/pos/plants'))['plants'][0]
    assert (x['client'], x['city'], x['uf'], x['kwp']) == ('Maria', 'Olinda', 'PE', 6) and len(x['days']) == 19 and x['days'][0][2] == 'manual'
    assert ok(c.get('/api/r/alerts')) == []
    ok(c.post(url, json={'rows': [[day(-1), 0], [day(-2), 0]]}))
    a = ok(c.get('/api/r/alerts'))
    assert [z['name'] for z in a] == ['Usina parada: Maria'] and a[0]['date'] == day(-2) and a[0]['severity'] == 'Crítica'
    ok(c.post(url, json={'rows': [[day(-1), 26], [day(-2), 26]]}))
    assert ok(c.get('/api/r/alerts'))[0]['status'] == 'Resolvido'
    with server.SessionLocal() as d:
        d.add(server.PlantReading(org_id=oid, plant_id=pid, day=T, generated_kwh=12, expected_kwh=30, source='growatt'))
        d.commit()
    assert ok(c.post(url, json={'rows': [[T, 99 / 9]]}))['saved'] == 0
    ok(c.post(url, json={'rows': [[day(-1), None]]}))
    assert len(ok(c.get('/api/pos/plants'))['plants'][0]['days']) == 19
    for bad in ([[day(1), 5]], [[day(-1), 900]], [[day(-1), -1]], [['2026-02-31', 5]], [], [['x', 1]], [[day(-1), 'nan']]):
        assert c.post(url, json={'rows': bad}).status_code == 422, bad
    assert other.post(url, json={'rows': [[day(-1), 5]]}).status_code == 404
    assert member(c, oid, 'seller', 'V').get('/api/pos/plants').status_code == 403


def test_care_becomes_order_and_order_closes_care():
    c, oid, _ = account()
    pid = plant(c)
    m = ok(c.post('/api/pos/care', json={'plantId': pid, 'name': 'Usina parada', 'type': 'Corretiva', 'origin': 'monitor', 'found': 'stop'}), 201)
    assert c.post('/api/pos/care', json={'plantId': pid, 'name': 'Usina parada', 'type': 'Corretiva', 'origin': 'monitor'}).status_code == 409
    url = '/api/pos/care/' + m['id']
    assert ok(c.post(url, json={'action': 'steps', 'steps': [1, 0]}))['status'] == 'Em andamento'
    assert c.post(url, json={'action': 'order', 'scheduled': day(-1) + 'T09:00'}).status_code == 422
    x = ok(c.post(url, json={'action': 'order', 'scheduled': day(1) + 'T09:00', 'who': 'Beto'}))
    o = ok(c.get('/api/r/workorders/' + x['orderId']))
    assert (o['type'], o['status'], o['technician'], o['name']) == ('Manutenção', 'Agendada', 'Beto', 'Maria') and x['due'] == day(1)
    again = ok(c.post(url, json={'action': 'order', 'scheduled': day(2) + 'T10:00', 'who': 'Beto'}))
    assert again['orderId'] == x['orderId'] and len(ok(c.get('/api/r/workorders'))) == 1
    beto = member(c, oid, 'technician', 'Beto')
    assert [z['id'] for z in ok(beto.get('/api/pos/day'))['orders']] == [x['orderId']]
    checks = ok(beto.get('/api/advanced/field'))['checks']
    ok(beto.post('/api/advanced/field/' + x['orderId'], json={'checklist': checks, 'result': 'Troquei o disjuntor', 'complete': True}))
    z = ok(c.get('/api/pos/plants'))['care'][0]
    assert (z['status'], z['result'], z['doneAt']) == ('Concluída', 'Troquei o disjuntor', T)
    assert c.post(url, json={'action': 'done'}).status_code == 409


def test_cancelled_order_returns_the_case():
    c, _, _ = account()
    m = ok(c.post('/api/pos/care', json={'plantId': plant(c), 'name': 'Limpeza', 'type': 'Limpeza', 'origin': 'plano'}), 201)
    x = ok(c.post('/api/pos/care/' + m['id'], json={'action': 'order', 'scheduled': day(1) + 'T09:00', 'who': ''}))
    ok(c.patch('/api/r/workorders/' + x['orderId'], json={'data': {'status': 'Cancelada'}}))
    z = ok(c.get('/api/pos/plants'))['care'][0]
    assert z['status'] == 'Pendente' and z['orderId'] == ''
    ok(c.post('/api/pos/care/' + m['id'], json={'action': 'done', 'result': 'Cliente limpou'}))
    assert ok(c.get('/api/pos/plants'))['care'][0]['doneAt'] == T


def test_portal_reads_daily_and_hides_the_key(key, monkeypatch):
    c, oid, _ = account()
    pid = plant(c)
    calls = []

    def h(r):
        calls.append(r.url.path)
        assert r.headers['token'] == 'segredo-growatt'
        if r.url.path.endswith('list'):
            return httpx.Response(200, json={'error_code': 0, 'data': {'plants': [{'plant_id': 5, 'name': 'Casa Maria', 'peak_power': 6.1}, {'plant_id': 6, 'name': 'Loja', 'peak_power': 12, 'city': 'Recife - PE'}]}})
        a = date.fromisoformat(r.url.params['start_date'])
        b = date.fromisoformat(r.url.params['end_date'])
        return httpx.Response(200, json={'error_code': 0, 'data': {'energys': [{'date': (a + timedelta(days=i)).isoformat(), 'energy': 24} for i in range((b - a).days + 1)]}})
    monkeypatch.setattr(solar_portals, 'TRANSPORT', httpx.MockTransport(h))
    monkeypatch.setattr(solar_portals, 'PAUSE', 0)
    assert c.post('/api/pos/links/growatt', json={}).status_code == 422
    r = c.post('/api/pos/links/growatt', json={'token': 'segredo-growatt'})
    x = ok(r)
    assert 'segredo' not in r.text and [s['name'] for s in x['loose']] == ['Casa Maria', 'Loja']
    with server.SessionLocal() as d:
        raw = d.execute(server.select(server.Base.metadata.tables['sv_pos_links'].c.cred)).scalars().all()
    assert raw and all('segredo' not in z for z in raw)
    ok(c.post('/api/pos/links/growatt/station', json={'stationId': '5', 'plantId': pid}))
    new = ok(c.post('/api/pos/links/growatt/station', json={'stationId': '6'}))['id']
    assert c.post('/api/pos/links/growatt/station', json={'stationId': '6'}).status_code == 409
    x = ok(c.get('/api/pos/plants'))
    rows = {p['id']: p for p in x['plants']}
    assert rows[pid]['portal'] == 'growatt' and len(rows[pid]['days']) == 61 and rows[pid]['days'][-1] == [T, 24, 'growatt'] and rows[pid]['readAt']
    assert (rows[new]['city'], rows[new]['uf'], rows[new]['kwp']) == ('Recife', 'PE', 12) and x['loose'] == []
    n = len(calls)
    ok(c.post('/api/pos/links/sync'))
    assert len(calls) == n  # acabou de ler: não insiste no portal
    monkeypatch.setattr(solar_portals, 'TRANSPORT', httpx.MockTransport(lambda r: httpx.Response(403)))
    with server.SessionLocal() as d:
        d.query(server.Base.metadata.tables['sv_pos_links']).update({'synced': None})
        d.commit()
    x = ok(c.post('/api/pos/links/sync'))
    assert 'recusou a chave' in next(p for p in x['portals'] if p['id'] == 'growatt')['error'] and len(x['plants'][0]['days']) == 61
    v = member(c, oid, 'manager', 'Sup')
    assert v.post('/api/pos/links/growatt', json={'token': 'z'}).status_code == 403 and v.delete('/api/pos/links/growatt').status_code == 403
    assert not next(p for p in ok(c.delete('/api/pos/links/growatt'))['portals'] if p['id'] == 'growatt')['connected']


def test_settings_and_modules():
    c, oid, _ = account()
    s = ok(c.put('/api/pos-settings', json={'low': 60, 'off': {'doc': True}, 'lixo': 1}))
    assert s['low'] == 60 and s['off'] == {'doc': True} and ok(c.get('/api/pos/day'))['settings'] == s
    assert member(c, oid, 'seller', 'V').put('/api/pos-settings', json={}).status_code == 403
    import account_modules as A
    full = A.ALL
    for path in ('/api/pos/day', '/api/pos/auto', '/api/pos/goals', '/api/pos/plants', '/api/pos/plants/x/readings', '/api/pos/care', '/api/pos/care/x', '/api/pos/links/sync', '/api/pos-settings'):
        A.require_path(full, path, 'GET')
    with pytest.raises(Exception):
        A.require_path({'commercial'}, '/api/pos/plants', 'GET')


def test_tick_runs_for_new_company():
    c, oid, _ = account()
    server.sv_pos_tick(oid)
    pid = plant(c)
    ok(c.post(f'/api/pos/plants/{pid}/readings', json={'rows': [[day(-1), 0]]}))
    server.sv_pos_tick(oid)
    assert len(ok(c.get('/api/r/alerts'))) == 1


def quote(c, lid, **k):
    return record(c, 'proposals', {'leadId': lid, 'kwp': 5.4, 'price': 20000, 'panels': 9, 'inverter': 'Inversor 5 kW', 'status': 'Enviada', **k})


def test_plant_shows_up_alone_from_the_quote_and_one_link_follows_it():
    c, oid, _ = account()
    other, _, _ = account()
    public = TestClient(server.app)
    lid = record(c, 'leads', {'name': 'Joana Lima Souza', 'phone': '81988887777', 'city': 'Olinda', 'state': 'PE', 'address': 'Rua Secreta, 20'})
    assert ok(c.get('/api/pos/plants'))['coming'] == []
    pid = quote(c, lid)
    x = ok(c.get('/api/pos/plants'))
    way = x['coming'][0]
    assert x['plants'] == [] and (way['stage'], way['client'], way['kwp'], way['panels'], way['city'], way['proposalId']) == ('proposta', 'Joana Lima Souza', 5.4, 9, 'Olinda', pid)
    path = ok(c.post(f"/api/pos/plants/{way['id']}/share", json={}))['path']
    assert other.post(f"/api/pos/plants/{way['id']}/share", json={}).status_code == 404
    head = {'x-usina-token': path.split('#')[1]}
    v = public.get('/api/usina', headers=head)
    assert v.status_code == 200 and v.json()['plant']['stage'] == 'proposta' and v.json()['plant']['client'] == 'Joana'
    assert not any(t in v.text for t in ('Souza', '8888', 'Secreta', '20000', lid, pid))
    who = ok(c.get('/api/pos/plants/clients'))['clients'][0]
    assert who['leadId'] == lid and not who['has'] and who['systems'][0]['proposalId'] == pid and who['systems'][0]['inverter'] == 'Inversor 5 kW'
    real = plant(c, name='Usina — Joana', leadId=lid, obraId=pid, kwp=5.4)
    x = ok(c.get('/api/pos/plants'))
    assert x['coming'] == [] and x['plants'][0]['id'] == real and ok(c.get('/api/pos/plants/clients'))['clients'][0]['has']
    ok(c.post(f'/api/pos/plants/{real}/readings', json={'rows': [[day(-1), 20]]}))
    seen = public.get('/api/usina', headers=head).json()
    assert seen['plant']['stage'] == '' and seen['plant']['days'] == [[day(-1), 20]]
    assert ok(c.post(f'/api/pos/plants/{real}/share', json={}))['path'] == path
    ok(c.delete(f'/api/pos/plants/{real}/share'))
    assert public.get('/api/usina', headers=head).status_code == 401
    assert public.get('/api/usina', headers={'x-usina-token': 'x' * 43}).status_code == 401 and public.get('/usina').status_code == 200


def test_lost_quote_leaves_the_list():
    c, _, _ = account()
    lid = record(c, 'leads', {'name': 'Rui', 'city': 'Olinda', 'state': 'PE'})
    quote(c, lid, status='Perdida')
    assert ok(c.get('/api/pos/plants'))['coming'] == []


def test_simulation_stays_out_of_alerts_tasks_and_goals():
    c, oid, _ = account()
    pid = plant(c, name='Usina — Cliente Inventado', sim=True)
    ok(c.post(f'/api/pos/plants/{pid}/readings', json={'rows': [[day(-n), 25] for n in range(4, 20)] + [[day(-n), 0] for n in (1, 2, 3)]}))
    server.sv_pos_tick(oid)
    assert c.get('/api/r/alerts').json() == [] and ok(c.get('/api/pos/day'))['plants'] == []
    x = ok(c.get('/api/pos/plants'))['plants'][0]
    assert x['sim'] and ok(c.get('/api/pos/plants/clients'))['clients'] == []
    path = ok(c.post(f'/api/pos/plants/{pid}/share', json={}))['path']
    assert TestClient(server.app).get('/api/usina', headers={'x-usina-token': path.split('#')[1]}).json()['plant']['sim']
