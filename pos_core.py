"""Pós-venda V820: a saúde da usina, igual a static/pos-core.js.

Só conta: sem banco e sem rede. tests/test_pos_core.py roda os dois lados com os mesmos dados e confere.
O servidor precisa disto para criar o aviso do sino mesmo com o CRM fechado.
"""
import unicodedata
from datetime import date, timedelta

SUN = {'N': 4.9, 'NE': 5.5, 'CO': 5.4, 'SE': 5.1, 'S': 4.6}
UFS = {'N': 'AC AP AM PA RO RR TO', 'NE': 'AL BA CE MA PB PE PI RN SE', 'CO': 'DF GO MT MS', 'SE': 'ES MG RJ SP', 'S': 'PR RS SC'}
YEAR = {'N': [.95, .95, .96, .95, .97, 1, 1.05, 1.12, 1.1, 1.04, .98, .93], 'NE': [1.06, 1.05, 1.03, .95, .86, .81, .84, .95, 1.05, 1.12, 1.15, 1.13],
        'CO': [1.03, 1.03, 1, .97, .92, .89, .94, 1.05, 1.03, 1.06, 1.05, 1.03], 'SE': [1.15, 1.17, 1.04, .94, .81, .75, .8, .95, .98, 1.08, 1.15, 1.18],
        'S': [1.32, 1.24, 1.08, .89, .71, .6, .65, .8, .9, 1.11, 1.32, 1.38]}
PR = .78
LIMITS = {'low': (40, 90, 70), 'clean': (0, 36, 6), 'check': (0, 36, 12), 'quote': (1, 30, 3), 'lead': (0, 15, 1), 'tariff': (.1, 5, .95)}
OFF = ('lead', 'novo', 'proposta', 'agenda', 'obra', 'ordem', 'usina', 'cuidado', 'receber', 'doc', 'resumo')


def norm(s):
    return ''.join(c for c in unicodedata.normalize('NFD', str(s or '')) if unicodedata.category(c) != 'Mn').lower().strip()


def add_days(d, n):
    return (date.fromisoformat(d[:10]) + timedelta(days=n)).isoformat()


def diff(a, b):
    return (date.fromisoformat(b[:10]) - date.fromisoformat(a[:10])).days


def num(v):
    try:
        return float(v or 0)
    except (TypeError, ValueError):
        return 0.0


def settings(s=None):
    s = s if isinstance(s, dict) else {}
    out = {k: d for k, (_, _, d) in LIMITS.items()}
    for k, (lo, hi, _) in LIMITS.items():
        if k in s and not isinstance(s[k], bool):
            try:
                out[k] = min(hi, max(lo, float(s[k])))
            except (TypeError, ValueError):
                pass
            if k != 'tariff':
                out[k] = int(out[k])
    out['careOwner'] = str(s.get('careOwner') or '')[:120]
    off = s.get('off') if isinstance(s.get('off'), dict) else {}
    out['off'] = {k: True for k in OFF if off.get(k)}
    return out


def region(uf):
    uf = str(uf or '').upper()
    return next((r for r, v in UFS.items() if uf in v.split()), 'NE')


def sun_of(p, m):
    s = p.get('sun')
    return s[m] if isinstance(s, list) and len(s) == 12 and s[m] > 0 else SUN[region(p.get('uf'))] * YEAR[region(p.get('uf'))][m]


def expected(p, d):
    m = int(d[5:7]) - 1
    target = num(p.get('targetKwh'))
    if target > 0:
        return target / 30.4 * (sun_of(p, m) / (sum(sun_of(p, i) for i in range(12)) / 12))
    return num(p.get('kwp')) * sun_of(p, m) * PR


def mean(a):
    return sum(a) / len(a) if a else 0


def health(p, today, cfg=None, near=None):
    cfg, near, rows = settings(cfg), near or {}, []
    for r in p.get('days') or []:
        if r[0] < today:
            e = expected(p, r[0])
            rows.append({'d': r[0], 'k': r[1], 'e': e, 'r': r[1] / e if e > 0 else 0})
    month = [r['r'] for r in rows if r['d'] >= add_days(today, -30)]
    out = {'id': 'none', 'since': '', 'ratio': mean(month) if month else None, 'lost': 0, 'last': rows[-1]['d'] if rows else ''}
    if not rows:
        return out
    auto, gap = bool(p.get('portal')), diff(out['last'], today) - 1

    def sky(d):
        return 0 < near.get(d, 0) < .7

    def streak(test):
        i = len(rows)
        while i > 0 and test(rows[i - 1]):
            i -= 1
        return rows[i:]

    def lost(a):
        return sum(max(0, r['e'] - r['k']) for r in a)
    if gap >= (2 if auto else 35) or (auto and p.get('online') is False and gap >= 1):
        return {**out, 'id': 'mute', 'since': add_days(out['last'], 1)}
    dead = streak(lambda r: r['r'] < .05)
    if dead:
        return {**out, 'id': 'stop', 'since': dead[0]['d'], 'lost': lost(dead)}
    real = [r for r in streak(lambda r: r['r'] < cfg['low'] / 100 or sky(r['d'])) if not sky(r['d'])]
    if len(real) >= 3:
        return {**out, 'id': 'low', 'since': real[0]['d'], 'lost': lost(real)}
    rows = [r for r in rows if not sky(r['d'])]
    if len(rows) >= 40:
        a, b = mean([r['r'] for r in rows[-10:]]), mean([r['r'] for r in rows[-50:-20]])
        if b > 0 and a < .9 and a / b < .88:
            return {**out, 'id': 'dirty', 'since': rows[-10]['d'], 'drop': 1 - a / b, 'lost': sum(max(0, r['e'] * b - r['k']) for r in rows[-10:])}
    return {**out, 'id': 'ok'}


def neighbors(plants, today):
    """Quanto as outras usinas da mesma cidade renderam em cada dia: tempo fechado não é defeito."""
    by = {}
    for p in plants:
        c = norm(p.get('city'))
        for r in (p.get('days') or [])[-30:]:
            e = expected(p, r[0])
            if c and e > 0 and r[0] < today:
                by.setdefault(c, {}).setdefault(r[0], []).append((p['id'], r[1] / e))

    def of(p):
        out = {}
        for d, rows in by.get(norm(p.get('city')), {}).items():
            v = sorted(x for i, x in rows if i != p['id'])
            if len(v) >= 2:
                out[d] = v[len(v) >> 1]
        return out
    return of
