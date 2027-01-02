from pathlib import Path
import subprocess

from helpers_v5 import test_account as account, admin_account
from test_v17 import record
from test_engineering_flow import member


def test_geometry():
    subprocess.run(['node', str(Path(__file__).with_name('study_check.js'))], check=True)


def test_solar_study_access_save_and_edit_conflict():
    c, oid, _ = account()
    other, _, _ = account()
    lid = record(c, 'leads', {'name': 'Estudo Recife'})
    url = '/api/solar-studies/' + lid
    layout = dict(origin=[-8, -35], shapes=[dict(kind='roof', points=[[0, 0], [10, 0], [10, 6], [0, 6]])],
                  watts=620, width=1.134, height=2.382, gap=.02, margin=.5,
                  hsp=4.3, losses=20, consumption=500, surface='group:laje', module='', inverter='')
    assert c.get(url).json()['revision'] == 0
    assert other.get(url).status_code == 404
    body = dict(revision=0, layout=layout)
    assert other.put(url, json=body).status_code == 404
    assert member(c, oid, 'viewer', 'Leitura').put(url, json=body).status_code == 403
    assert c.put(url, json=body).json() == {'revision': 1}
    assert c.get(url).json()['layout']['shapes'][0]['points'] == layout['shapes'][0]['points']
    assert c.put(url, json=body).status_code == 409
    body['revision'] = 1
    layout['width'] = 0
    assert c.put(url, json=body).status_code == 422
    layout['width'] = 1.2
    layout['design'] = {'tracks': 1.2}
    assert c.put(url, json=body).status_code == 422
    layout['design'] = {'voc': 51, 'plan': '1 1 1 1 14'}
    assert c.put(url, json=body).json() == {'revision': 2}
    assert c.get(url).json()['layout']['design']['voc'] == 51
    assert c.get(url).json()['layout']['width'] == 1.2
    layout['shapes'][0].update(moves={'0-1': [0.05, 0]}, rise=3)
    body['revision'] = 2
    assert c.put(url, json=body).status_code == 200
    assert c.get(url).json()['layout']['shapes'][0]['moves'] == {'0-1': [0.05, 0]}
    setting = dict(public_key='testOnly123')
    assert other.put(url + '/map', json=setting).status_code == 404
    assert member(c, oid, 'seller', 'Vendas').put(url + '/map', json=setting).status_code == 403
    assert c.put(url + '/map', json=setting).status_code == 403
    assert c.get(url).json()['manageMap'] is False
    assert c.get(url).json()['manageProfiles'] is True
    body.update(revision=3)
    layout['photo'] = {'width': 30, 'ratio': 1, 'data': 'data:text/html;base64,AAAA'}
    assert c.put(url, json=body).status_code == 422


def test_study_multiple_inverters_in_work_order():
    import eng_core
    info = eng_core.manual(dict(name='Teste', inverter='INV', inverterCount=4, panels=14))
    assert [item['qty'] for item in eng_core.kit(info)] == [14, 4]
    assert eng_core.kit(eng_core.manual(dict(name='Teste', inverter='INV')))[0]['qty'] == 1

def test_company_profiles_restricted_and_isolated():
    c, oid, _ = account()
    other, _, _ = account()
    seller = member(c, oid, 'seller', 'Vendas')
    url = '/api/solar-studies/equipment/profiles'
    data = dict(source='Ficha técnica', voc=51, vmp=40, imp=15.5, isc=16, system=1500,
                bv=-.25, bm=-.3, ai=.05, plan='1 1 1 1 14', cold=10)
    body = dict(ref='ft:abc', kind='module', watts=620, width=1.1, height=2.3, data=data)
    assert seller.put(url, json=body).status_code == 403
    assert c.put(url, json={**body, 'watts': 400}).status_code == 422
    assert c.put(url, json=body).status_code == 200
    row = seller.get(url).json()[0]
    assert row['ref'] == 'ft:abc' and row['data']['voc'] == 51
    assert 'plan' not in row['data'] and 'cold' not in row['data']
    assert other.get(url).json() == []



def test_platform_maptiler_global_and_restricted(monkeypatch):
    import server
    from fastapi.testclient import TestClient
    config_id = 'study-map:platform'
    monkeypatch.setenv('SV_MAPTILER_PUBLIC_KEY', 'envOnly123')
    a, oid, _ = account()
    b, _, _ = account()
    adm = admin_account()
    url = '/api/platform/maptiler'
    one = '/api/solar-studies/' + record(a, 'leads', {'name': 'Mapa A'})
    two = '/api/solar-studies/' + record(b, 'leads', {'name': 'Mapa B'})
    with server.SessionLocal() as d:
        old = d.get(server.PlatformConfig, config_id)
        old_value = old.value if old else None
        if old:
            d.delete(old)
        d.merge(server.PlatformConfig(id='study-map:' + oid, value='legacyOnly123'))
        d.commit()
    try:
        assert adm.get(url).json() == {'configured': True, 'source': 'environment'}
        assert a.get(one).json()['satelliteKey'] == 'envOnly123'
        assert b.get(two).json()['satelliteKey'] == 'envOnly123'
        assert TestClient(server.app).get(url).status_code == 401
        assert a.get(url).status_code == 401
        assert a.put(url, json={'public_key': 'tenantOnly123'}).status_code == 401
        assert adm.put(url, headers={'x-csrf-token': 'wrong'}, json={'public_key': 'globalOnly123'}).status_code == 403
        assert adm.put(url, json={'public_key': 'short'}).status_code == 422
        assert adm.put(url, json={'public_key': 'globalOnly123'}).json() == {'configured': True, 'source': 'platform'}
        assert a.get(one).json()['satelliteKey'] == 'globalOnly123'
        assert b.get(two).json()['satelliteKey'] == 'globalOnly123'
        assert a.put(one + '/map', json={'public_key': 'tenantOnly123'}).status_code == 403
        assert a.get(two).status_code == 404
        future, _, _ = account()
        three = '/api/solar-studies/' + record(future, 'leads', {'name': 'Mapa C'})
        assert future.get(three).json()['satelliteKey'] == 'globalOnly123'
        assert adm.put(url, json={'public_key': ''}).json() == {'configured': False, 'source': 'platform'}
        assert a.get(one).json()['satelliteKey'] == ''
        assert b.get(two).json()['satelliteKey'] == ''
    finally:
        with server.SessionLocal() as d:
            row = d.get(server.PlatformConfig, config_id)
            if row:
                d.delete(row)
            legacy = d.get(server.PlatformConfig, 'study-map:' + oid)
            if legacy:
                d.delete(legacy)
            d.flush()
            if old_value is not None:
                d.add(server.PlatformConfig(id=config_id, value=old_value))
            d.commit()
