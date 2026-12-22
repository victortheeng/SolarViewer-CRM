"""A saúde da usina existe no servidor (aviso do sino) e no navegador (tela). Os dois precisam dizer a mesma coisa."""
import json, random, shutil, subprocess
from pathlib import Path
import pytest
import pos_core as C

ROOT, TODAY = Path(__file__).parents[1], '2026-12-22'


def plant(i, f, days=60, **k):
    p = {'id': f'p{i}', 'kwp': 6.2, 'city': 'Olinda', 'uf': 'PE', 'portal': '', **k}
    p['days'] = [[d, round(C.expected(p, d) * f(n), 2), 'manual'] for n in range(days, 0, -1) if f(n) is not None for d in [C.add_days(TODAY, -n)]]
    return p


def node(plants, settings=None, days=('2026-01-10', '2026-07-03')):
    if not shutil.which('node'):
        pytest.skip('sem Node')
    r = subprocess.run(['node', str(ROOT / 'tests/pos_core_runner.js')], input=json.dumps({'plants': plants, 'today': TODAY, 'settings': settings or {}, 'days': days}), capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


def same(plants, settings=None):
    near, js = C.neighbors(plants, TODAY), node(plants, settings)
    for p, x in zip(plants, js):
        h = C.health(p, TODAY, settings, near(p))
        assert {k: v if not isinstance(v, float) else pytest.approx(v) for k, v in h.items()} == x['health'], p['id']
        assert x['near'] == pytest.approx(near(p))
        assert x['expected'] == pytest.approx([C.expected(p, d) for d in ('2026-01-10', '2026-07-03')])


def test_each_situation():
    def ids(p, **k):
        return C.health(p, TODAY, **k)['id']
    assert ids(plant(1, lambda n: 1)) == 'ok'
    assert ids(plant(2, lambda n: 0 if n <= 2 else 1)) == 'stop'
    assert ids(plant(3, lambda n: .55 if n <= 4 else 1)) == 'low'
    assert ids(plant(3, lambda n: .55 if n <= 2 else 1)) == 'ok'  # dois dias fracos ainda são nuvem
    assert ids(plant(4, lambda n: None if n <= 4 else 1, portal='growatt')) == 'mute'
    assert ids(plant(4, lambda n: None if n <= 4 else 1)) == 'ok'  # leitura digitada não é diária
    assert ids(plant(5, lambda n: .8 if n <= 12 else .97)) == 'dirty'
    assert ids({'id': 'x', 'kwp': 5, 'days': []}) == 'none'
    low = C.health(plant(3, lambda n: .55 if n <= 4 else 1), TODAY)
    assert low['since'] == '2026-12-18' and low['lost'] > 30


def test_bad_weather_is_not_a_defect():
    rows = [plant(i, lambda n: .4 if n <= 5 else 1) for i in range(4)]
    near = C.neighbors(rows, TODAY)
    assert C.health(rows[0], TODAY)['id'] == 'low' and C.health(rows[0], TODAY, None, near(rows[0]))['id'] == 'ok'
    same(rows)


def test_server_and_browser_agree():
    rnd = random.Random(7)
    rows = []
    for i in range(60):
        a, b, cut, gap = rnd.random() * 1.1, .6 + rnd.random() * .5, rnd.randint(0, 20), rnd.choice([0, 0, 0, 1, 3, 40])
        rows.append(plant(i, lambda n: None if n <= gap else max(0, (a if n <= cut else b) + rnd.uniform(-.05, .05)), days=rnd.choice([5, 45, 60]), city=rnd.choice(['Olinda', 'Recife', '']), uf=rnd.choice(['PE', 'SP', 'RS', 'AM', '']),
                          portal=rnd.choice(['', 'solis']), online=rnd.choice([True, False, None]), targetKwh=rnd.choice([0, 700]), sun=rnd.choice([None, [5.5, 5.6, 5.4, 4.9, 4.4, 4.1, 4.3, 5, 5.6, 6, 6.1, 5.8]])))
    same(rows)
    same(rows, {'low': 50})


def test_settings_reject_garbage():
    s = C.settings({'low': 'abc', 'clean': 500, 'tariff': .8, 'off': {'lead': 1, 'zzz': 1}, 'x': 1})
    assert s == {'low': 70, 'clean': 36, 'check': 12, 'quote': 3, 'lead': 1, 'tariff': .8, 'careOwner': '', 'off': {'lead': True}}
    assert C.settings(None)['off'] == {}
