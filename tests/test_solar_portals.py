"""Portais dos fabricantes, com respostas falsas no formato da documentação de cada um. Nenhum teste sai para a internet."""
import base64, hashlib, hmac, json
from datetime import datetime, timezone
import httpx, pytest
import solar_portals as P


@pytest.fixture
def net(monkeypatch):
    seen = []

    def use(handler):
        def wrap(req):
            seen.append(req)
            return handler(req)
        monkeypatch.setattr(P, 'TRANSPORT', httpx.MockTransport(wrap))
        monkeypatch.setattr(P, 'PAUSE', 0)
        return seen
    return use


def test_growatt(net):
    def h(r):
        assert r.headers['token'] == 'T' and str(r.url).startswith('https://openapi.growatt.com/v1/')
        if r.url.path.endswith('plant/list'):
            return httpx.Response(200, json={'error_code': 0, 'data': {'count': 1, 'plants': [{'plant_id': 77, 'name': 'Casa', 'peak_power': 6.2, 'city': 'Olinda'}]}})
        a = r.url.params['start_date']
        return httpx.Response(200, json={'error_code': 0, 'data': {'energys': [{'date': a, 'energy': '21.5'}, {'date': '2030-01-01', 'energy': 9}, {'date': a, 'energy': 'x'}]}})
    seen = net(h)
    assert P.growatt_stations({'token': 'T'}) == [{'id': '77', 'name': 'Casa', 'kwp': 6.2, 'online': None, 'city': 'Olinda'}]
    assert P.growatt_days({'token': 'T'}, '77', '2026-12-01', '2026-12-15') == [('2026-12-01', 21.5), ('2026-12-08', 21.5), ('2026-12-15', 21.5)]
    assert len(seen) == 4  # no máximo 7 dias por consulta
    net(lambda r: httpx.Response(200, json={'error_code': 10011, 'error_msg': 'segredo'}))
    with pytest.raises(P.PortalError) as e:
        P.growatt_stations({'token': 'T'})
    assert 'segredo' not in str(e.value) and 'token' in str(e.value)


def test_solis_signature_and_units(net):
    def h(r):
        raw = r.content
        md5 = base64.b64encode(hashlib.md5(raw).digest()).decode()
        text = f"POST\n{md5}\napplication/json\n{r.headers['Date']}\n{r.url.path}"
        assert r.headers['Content-MD5'] == md5 and r.headers['Date'].endswith('GMT')
        assert r.headers['Authorization'] == 'API K:' + base64.b64encode(hmac.new(b'S', text.encode(), hashlib.sha1).digest()).decode()
        if 'List' in r.url.path:
            return httpx.Response(200, json={'code': '0', 'data': {'page': {'records': [{'id': '1298491919448', 'stationName': 'Loja', 'capacity': 12.4, 'state': 2}]}}})
        m = json.loads(raw)['month']
        return httpx.Response(200, json={'code': '0', 'data': [{'dateStr': m + '-20', 'energy': 40, 'energyStr': 'kWh'}, {'date': int(datetime(2026, 12, 21, 12, tzinfo=timezone.utc).timestamp() * 1000), 'energy': .05, 'energyStr': 'MWh'}]})
    net(h)
    cfg = {'keyId': 'K', 'keySecret': 'S'}
    assert P.solis_stations(cfg)[0] == {'id': '1298491919448', 'name': 'Loja', 'kwp': 12.4, 'online': False, 'city': ''}
    assert P.solis_days(cfg, '1', '2026-11-15', '2026-12-22') == [('2026-11-20', 40), ('2026-12-20', 40), ('2026-12-21', 50)]


def test_huawei(net):
    def h(r):
        assert r.url.host == 'la5.fusionsolar.huawei.com'
        p = r.url.path
        if p.endswith('login'):
            assert json.loads(r.content) == {'userName': 'api', 'systemCode': 'C'}
            return httpx.Response(200, json={'success': True}, headers={'xsrf-token': 'X'})
        assert r.headers['XSRF-TOKEN'] == 'X'
        if p.endswith('stations'):
            return httpx.Response(200, json={'success': True, 'data': {'pageCount': 1, 'list': [{'plantCode': 'NE=1', 'plantName': 'Clínica', 'capacity': 30}]}})
        if p.endswith('getStationRealKpi'):
            return httpx.Response(200, json={'success': True, 'data': [{'stationCode': 'NE=1', 'dataItemMap': {'real_health_state': 1}}]})
        return httpx.Response(200, json={'success': True, 'data': [{'collectTime': int(datetime(2026, 12, 20, 3, tzinfo=timezone.utc).timestamp() * 1000), 'dataItemMap': {'inverter_power': 118.2, 'PVYield': None}}]})
    net(h)
    cfg = {'host': 'https://la5.fusionsolar.huawei.com/uni', 'user': 'api', 'code': 'C'}
    assert P.huawei_stations(cfg) == [{'id': 'NE=1', 'name': 'Clínica', 'kwp': 30, 'online': False, 'city': ''}]
    assert P.huawei_days(cfg, 'NE=1', '2026-12-01', '2026-12-22') == [('2026-12-20', 118.2)]
    for bad in ('evil.com', 'fusionsolar.huawei.com.evil.com', '127.0.0.1', 'x@evil.com'):
        with pytest.raises(P.PortalError):
            P.huawei_stations({**cfg, 'host': bad})


def test_solaredge(net):
    def h(r):
        if r.url.path == '/sites/list':
            return httpx.Response(200, json={'sites': {'count': 1, 'site': [{'id': 9, 'name': 'Sítio', 'peakPower': 8.1, 'location': {'city': 'Gravatá'}}]}})
        assert r.url.path == '/site/9/energy' and r.url.params['timeUnit'] == 'DAY'
        return httpx.Response(200, json={'energy': {'unit': 'Wh', 'values': [{'date': '2026-12-20 00:00:00', 'value': 31250.0}, {'date': '2026-12-21 00:00:00', 'value': None}]}})
    net(h)
    assert P.solaredge_stations({'apiKey': 'A'})[0]['city'] == 'Gravatá'
    assert P.solaredge_days({'apiKey': 'A'}, '9', '2026-12-01', '2026-12-22') == [('2026-12-20', 31.25)]
    with pytest.raises(P.PortalError):
        P.solaredge_days({'apiKey': 'A'}, '../x', '2026-12-01', '2026-12-02')


@pytest.mark.parametrize('status,word', [(403, 'chave'), (429, 'esperar'), (500, '500')])
def test_errors_never_leak(net, status, word):
    net(lambda r: httpx.Response(status, text='api_key=A'))
    with pytest.raises(P.PortalError) as e:
        P.solaredge_stations({'apiKey': 'A'})
    assert word in str(e.value) and 'api_key' not in str(e.value) and 'http' not in str(e.value)
