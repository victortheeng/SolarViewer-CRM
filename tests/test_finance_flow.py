import json
import httpx, pytest
import server, finance_flow, fin_core as core
from helpers_v5 import test_account as account
from test_v17 import record

T = server.business_day


def ok(r, code=200):
    assert r.status_code == code, r.text
    return r.json()


def tx(b, name):
    return next(x for x in b['txs'] if x['name'] == name)


def test_accounts_statement_and_undo():
    c, oid, _ = account(); other, _, _ = account()
    lid = record(c, 'leads', {'name': 'Maria Souza', 'phone': '81999990000'})
    b = ok(c.post('/api/fin/tx', json={'type': 'Entrada', 'name': 'Parcela 1', 'amount': 1850, 'due': T(), 'leadId': lid}), 201)
    b = ok(c.post('/api/fin/tx', json={'type': 'Saída', 'name': 'Aluguel', 'amount': 900, 'due': T(), 'repeat': 3}), 201)
    assert len([x for x in b['txs'] if x['name'] == 'Aluguel']) == 3 and b['cash'] is None
    assert c.post('/api/fin/tx', json={'type': 'Saída', 'name': 'x', 'amount': 0}).status_code == 422
    assert c.post('/api/fin/tx', json={'type': 'Saída', 'name': 'x', 'amount': 5, 'bankLineId': 'l'}).json()
    rows = [{'fitid': 'a', 'day': T(), 'amount': 185000, 'text': 'PIX RECEBIDO MARIA SOUZA'}, {'fitid': 'b', 'day': T(), 'amount': -90000, 'text': 'PAGAMENTO BOLETO IMOBILIARIA'},
            {'fitid': 'c', 'day': T(), 'amount': -1290, 'text': 'TARIFA PACOTE 11'}, {'fitid': 'd', 'day': T(), 'amount': -1290, 'text': 'TARIFA PACOTE 12'}]
    send = lambda r: ok(c.post('/api/fin/statement', json={'bank': 'BANCO X', 'number': '12345-6', 'rows': r, 'balance': 500000, 'balanceDay': T()}))
    b = send(rows)
    assert b['result']['added'] == 4 and b['result']['matched'] == 2 and b['cash'] == 500000 and b['accounts'][0]['name'].endswith('3456')
    assert tx(b, 'Parcela 1')['paid'] is True and tx(b, 'Parcela 1')['settledOn'] == T() and tx(b, 'Parcela 1')['method'] == 'Pix'
    again = send(rows)
    assert again['result']['added'] == 0 and again['result']['repeated'] == 4 and len(again['accounts']) == 1 and len(again['lines']) == 4
    # a regra ensinada resolve a outra tarifa na hora
    fee = next(l for l in b['lines'] if l['text'].endswith('11'))
    b = ok(c.post('/api/fin/lines/' + fee['id'], json={'do': 'create', 'name': 'Tarifa do banco', 'category': 'Banco', 'always': True}))
    assert not [l for l in b['lines'] if l['state'] == 'new'] and len(b['rules']) == 1 and len([x for x in b['txs'] if x['name'] == 'Tarifa do banco']) == 2
    line = next(l for l in b['lines'] if l['amount'] > 0)
    assert c.post(f"/api/fin/tx/{tx(b, 'Parcela 1')['id']}/reopen", json={}).status_code == 409
    b = ok(c.post('/api/fin/lines/' + line['id'], json={'do': 'undo'}))
    assert tx(b, 'Parcela 1')['paid'] is False and next(l for l in b['lines'] if l['id'] == line['id'])['options'] == [tx(b, 'Parcela 1')['id']]
    assert other.post('/api/fin/lines/' + line['id'], json={'do': 'ignore'}).status_code == 404
    assert not ok(other.get('/api/fin'))['lines']
    # valor recebido depois do saldo do extrato entra na conta do caixa só pelo banco
    ok(c.post('/api/fin/accounts', json={'id': b['accounts'][0]['id'], 'balance': 6000}))
    b = ok(c.post(f"/api/fin/tx/{tx(b, 'Parcela 1')['id']}/settle", json={}))
    assert b['cash'] == 785000
    b = ok(c.post(f"/api/fin/tx/{tx(b, 'Parcela 1')['id']}/reopen", json={}))
    assert b['cash'] == 600000


def test_part_several_accounts_and_links():
    c, _, _ = account()
    lid = record(c, 'leads', {'name': 'Pedro Alves'})
    rid = record(c, 'commissions', {'name': 'Comissão Pedro', 'leadId': lid, 'sellerId': 'Vera', 'amount': 250, 'status': 'Pendente'})
    ok(c.post(f'/api/v23/commercial-finance/commissions/{rid}/release', json={}))
    b = ok(c.post('/api/fin/tx', json={'type': 'Entrada', 'name': 'Venda A', 'amount': 1000, 'due': T(), 'leadId': lid}), 201)
    b = ok(c.post(f"/api/fin/tx/{tx(b, 'Venda A')['id']}/part", json={'amount': 300}))
    assert tx(b, 'Venda A')['amount'] == 300 and tx(b, 'Venda A (restante)')['amount'] == 700 and tx(b, 'Venda A (restante)')['paid'] is False
    com = tx(b, 'Comissão Pedro')
    assert c.post(f"/api/fin/tx/{com['id']}/part", json={'amount': 10}).status_code == 409
    assert c.patch(f"/api/fin/tx/{com['id']}", json={'amount': 1}).status_code == 409
    ok(c.post('/api/fin/tx', json={'type': 'Entrada', 'name': 'Venda B', 'amount': 300, 'due': T()}), 201)
    b = ok(c.post('/api/fin/statement', json={'rows': [{'fitid': '1', 'day': T(), 'amount': 100000, 'text': 'DEPOSITO'}, {'fitid': '2', 'day': T(), 'amount': -25000, 'text': 'PIX VERA'}]}))
    assert c.get('/api/v23/commercial-finance/commissions').json()['rows'][0]['state'] == 'Pago'
    up = next(l for l in b['lines'] if l['amount'] > 0)
    both = [tx(b, 'Venda A (restante)')['id'], tx(b, 'Venda B')['id']]
    assert c.post('/api/fin/lines/' + up['id'], json={'do': 'match', 'txs': [both[0]]}).status_code == 409
    b = ok(c.post('/api/fin/lines/' + up['id'], json={'do': 'match', 'txs': both}))
    assert tx(b, 'Venda B')['bankLineId'] == up['id'] and tx(b, 'Venda A (restante)')['paid'] is True
    down = next(l for l in b['lines'] if l['amount'] < 0)
    ok(c.post('/api/fin/lines/' + down['id'], json={'do': 'undo'}))
    assert c.get('/api/v23/commercial-finance/commissions').json()['rows'][0]['state'] == 'Liberada'


def test_recurring_income():
    c, _, _ = account()
    first = core.add_days(T(), -3)
    b = ok(c.post('/api/fin/subs', json={'name': 'Limpeza anual', 'monthly': 90, 'start': first}), 201)
    mine = lambda b: sorted(x['due'] for x in b['txs'] if x.get('subscriptionId'))
    assert mine(b)[0] == first and len(mine(b)) == 2
    assert mine(ok(c.get('/api/fin'))) == mine(b)
    sid = b['subs'][0]['id']
    b = ok(c.patch('/api/fin/subs/' + sid, json={'monthly': 120}))
    assert {x['due'] == first: x['amount'] for x in b['txs']} == {True: 90, False: 120} and len(mine(b)) == 2
    b = ok(c.patch('/api/fin/subs/' + sid, json={'status': 'Pausada'}))
    assert mine(b) == [first]
    b = ok(c.patch('/api/fin/subs/' + sid, json={'status': 'Ativa'}))
    assert len(mine(b)) == 2


def test_manager_does_not_see_the_bank():
    c, oid, _ = account()
    ok(c.post('/api/fin/accounts', json={'name': 'Itaú', 'balance': 100}))
    with server.SessionLocal() as d:
        u = d.query(server.User).filter_by(org_id=oid).one(); u.role = 'manager'; d.commit()
    b = ok(c.get('/api/fin'))
    assert b['cash'] is None and not b['accounts'] and not b['banker']
    for path in ('/api/fin/accounts', '/api/fin/statement', '/api/fin/bank/sync'):
        assert c.post(path, json={'rows': [{}]}).status_code == 403
    with server.SessionLocal() as d:
        d.query(server.User).filter_by(org_id=oid).one().role = 'seller'; d.commit()
    assert c.get('/api/fin').status_code == 403


def bank(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_inter_reads_only_the_statement():
    seen = []

    def handler(r):
        seen.append((r.method, r.url.path))
        if r.url.path == '/oauth/v2/token':
            assert b'scope=extrato.read' in r.content
            return httpx.Response(200, json={'access_token': 't'})
        assert r.method == 'GET' and r.headers['x-conta-corrente'] == '123456'
        if r.url.path == '/banking/v2/saldo':
            return httpx.Response(200, json={'disponivel': 1234.56})
        p = int(r.url.params['pagina'])
        return httpx.Response(200, json={'ultimaPagina': p == 1, 'totalPaginas': 2, 'transacoes': [{'idTransacao': f'i{p}', 'dataTransacao': '2026-12-19', 'tipoOperacao': 'CD'[p], 'valor': '10.50', 'titulo': 'Pix recebido', 'detalhes': {'nomePagador': 'MARIA', 'txId': 'sv1'}}]})
    out = finance_flow.read_inter({'clientId': 'a', 'clientSecret': 'b', 'account': '12345-6'}, '2026-12-01', '2026-12-22', bank(handler))
    assert out[0]['balance'] == 123456 and [x['amount'] for x in out[0]['rows']] == [1050, -1050] and 'MARIA' in out[0]['rows'][0]['text'] and out[0]['rows'][0]['doc'] == 'sv1'
    assert {m for m, p in seen if p != '/oauth/v2/token'} == {'GET'}
    with pytest.raises(finance_flow.BankError):
        finance_flow.read_inter({'clientId': 'a', 'clientSecret': 'b'}, '2026-12-01', '2026-12-22', bank(lambda r: httpx.Response(403)))


def test_pluggy_pages_and_sync(monkeypatch):
    c, oid, _ = account()
    from cryptography.fernet import Fernet
    monkeypatch.setattr(server, 'FERNET', Fernet(Fernet.generate_key()))

    def handler(r):
        path = r.url.path
        if path == '/auth':
            return httpx.Response(200, json={'apiKey': 'k'})
        assert r.headers['x-api-key'] == 'k'
        if path == '/accounts':
            return httpx.Response(200, json={'results': [{'id': 'c1', 'type': 'CREDIT'}, {'id': 'a1', 'type': 'BANK', 'name': 'Conta PJ', 'balance': 50.5}]})
        assert path == '/v2/transactions'
        if 'after' not in r.url.params:
            return httpx.Response(200, json={'next': '?accountId=a1&after=x%3D', 'results': [{'id': 'p1', 'date': T() + 'T12:00:00.000Z', 'amount': -20, 'type': 'DEBIT', 'status': 'POSTED', 'description': 'Tarifa'}, {'id': 'p9', 'date': T() + 'T12:00:00.000Z', 'amount': 1, 'type': 'CREDIT', 'status': 'PENDING'}]})
        assert r.url.params['after'] == 'x='
        return httpx.Response(200, json={'next': None, 'results': [{'id': 'p2', 'date': T() + 'T00:00:00.000Z', 'amount': 70, 'type': 'CREDIT', 'status': 'POSTED', 'description': 'Pix', 'paymentData': {'payer': {'name': 'ANA'}}}]})
    with server.SessionLocal() as d:
        d.add(server.SecretSetting(org_id=oid, key='fin_bank', encrypted_value=server.FERNET.encrypt(json.dumps({'provider': 'pluggy', 'clientId': 'a', 'clientSecret': 'segredo', 'items': ['i']}).encode()).decode())); d.commit()
    assert server.sv_fin_sync(oid, bank(handler))['added'] == 2
    assert server.sv_fin_sync(oid, bank(handler))['added'] == 0
    r = c.get('/api/fin'); b = ok(r)
    assert b['cash'] == 5050 and [a['name'] for a in b['accounts']] == ['Conta PJ'] and 'segredo' not in r.text
    assert server.sv_fin_sync(oid, bank(lambda r: httpx.Response(500)))['error']
    assert ok(c.get('/api/fin'))['bank']['error']
    ok(c.delete('/api/fin/bank'))
    assert c.post('/api/fin/bank/sync').status_code == 409


def test_automatic_charge_once_a_day(monkeypatch):
    c, oid, _ = account()
    lid = record(c, 'leads', {'name': 'Rita Melo', 'phone': '81988887777'})
    ok(c.put('/api/fin-settings', json={'pix': {'kind': 'email', 'key': 'pix@empresa.com', 'name': 'Empresa', 'city': 'Recife'}, 'charge': {'auto': True, 'before': 1, 'after': 3}}))
    ok(c.post('/api/fin/tx', json={'type': 'Entrada', 'name': 'Parcela 2', 'amount': 500, 'due': core.add_days(T(), 1), 'leadId': lid}), 201)
    ok(c.post('/api/fin/tx', json={'type': 'Entrada', 'name': 'Parcela 3', 'amount': 500, 'due': core.add_days(T(), 9), 'leadId': lid}), 201)
    sent = []
    monkeypatch.setitem(server.__dict__, 'read_secret', lambda d, o, k: 'x' if k.startswith('whatsapp') else '')
    monkeypatch.setattr(finance_flow.httpx, 'post', lambda url, **k: sent.append(k['json']) or httpx.Response(200, request=httpx.Request('POST', url)))
    assert server.sv_fin_charge(oid) == 1 and server.sv_fin_charge(oid) == 0
    text = sent[0]['text']['body']
    assert text.startswith('Olá, Rita!') and 'R$ 500,00' in text and 'br.gov.bcb.pix' in text and sent[0]['to'] == '5581988887777'
    assert c.put('/api/fin-settings', json={'pix': {'key': 'chave ruim'}}).status_code == 422


def test_commission_released_when_sale_is_paid():
    c, oid, _ = account()
    lid = record(c, 'leads', {'name': 'Cliente'})
    eq = record(c, 'equipment', {'name': 'Painel', 'price': 500, 'stock': 20})
    with server.SessionLocal() as d:
        seller = d.query(server.User).filter_by(org_id=oid).one().name
    ok(c.patch('/api/r/leads/' + lid, json={'data': {'owner': seller}}))
    prefs = c.get('/api/v23/preferences').json()
    ok(c.put('/api/v23/preferences', json={**prefs, 'commissionPct': 5}))
    ok(c.put('/api/v23/commercial-finance/rules', json={'sellerId': seller, 'mode': 'percent', 'value': 5, 'releaseAfterReceipt': True}))
    q = ok(c.post('/api/v17/quotes', json={'leadId': lid, 'kwp': 5, 'items': [{'equipmentId': eq, 'quantity': 10}], 'commercialVersion': 2, 'pricingMode': 'cash', 'systemType': 'On-grid', 'sizingMode': 'kwp', 'phases': 'Monofásico', 'deliveryCity': 'Recife - PE', 'roofType': 'Cerâmico'}), 201)
    ok(c.post(f"/api/v23/proposals/{q['id']}/sold", json={}))
    b = ok(c.get('/api/fin'))
    com = lambda: c.get('/api/v23/commercial-finance/commissions').json()['rows'][0]['state']
    assert com() == 'Pendente'
    for x in b['txs']:
        if x['type'] == 'Entrada':
            ok(c.post(f"/api/fin/tx/{x['id']}/settle", json={}))
    ok(c.get('/api/fin'))
    assert com() == 'Liberada'
