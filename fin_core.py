"""Regras do financeiro que o servidor precisa: conferir extrato com as contas e criar mensalidades.

São as mesmas de static/fin-core.js, usadas na demonstração. tests/test_fin_core.py compara os dois.
"""
import calendar, re, unicodedata
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP

STOP = set('pix ted doc tef transf transferencia recebido recebida recebimento enviado enviada pagamento pagto pgto boleto cobranca credito debito conta para pelo pela com por das dos ltda eireli mei sa epp banco parcela entrada venda solar energia compra cliente mensalidade exemplo'.split())


def norm(value):
    return ''.join(c for c in unicodedata.normalize('NFD', str(value if value is not None else '')) if not '\u0300' <= c <= '\u036f').lower().strip()


def cents(value):
    try:
        return int((Decimal(str(value or 0)) * 100).quantize(Decimal(1), rounding=ROUND_HALF_UP))
    except ArithmeticError:
        return 0


def is_day(value):
    try:
        return bool(re.fullmatch(r'\d{4}-\d{2}-\d{2}', value or '')) and date.fromisoformat(value).isoformat() == value
    except ValueError:
        return False


def add_days(day, n):
    return (date.fromisoformat(day) + timedelta(days=n)).isoformat()


def add_months(day, n, anchor=None):
    d = date.fromisoformat(day)
    y, m = divmod(d.year * 12 + d.month - 1 + n, 12)
    return date(y, m + 1, min(anchor or d.day, calendar.monthrange(y, m + 1)[1])).isoformat()


def diff(a, b):
    return (date.fromisoformat(b) - date.fromisoformat(a)).days


def direction(x):
    return 'in' if norm(x.get('type')) in ('entrada', 'receita') else 'out'


def state(x):
    s = norm(x.get('status'))
    if s in ('cancelado', 'cancelada', 'estornado', 'estornada'):
        return 'cancelled'
    if x.get('paid') not in (None, ''):
        return 'paid' if x['paid'] is True or norm(x['paid']) in ('true', '1', 'sim') else 'pending'
    return 'paid' if s in ('pago', 'paga', 'recebido', 'recebida', 'quitado', 'quitada', 'liquidado', 'liquidada') else 'pending'


def words(value):
    return {w for w in re.sub(r'[^a-z0-9]+', ' ', norm(value)).split(' ') if len(w) > 2 and not w.isdigit() and w not in STOP}


def flat(value):
    return re.sub(r'[^a-z0-9]', '', norm(value))


def code(x):
    """Identificador que vai no Pix copia e cola desta conta."""
    return 'sv' + flat(x['id'])[:23]


def hits(text, x):
    return len(words((x.get('clientName') or '') + ' ' + (x.get('payee') or '') + ' ' + (x.get('name') or '')) & words(text))


def rule_key(text):
    return ' '.join([w for w in re.sub(r'[^a-z ]+', ' ', norm(text)).split(' ') if len(w) > 1][:4])


def candidates(line, txs, used=()):
    out = []
    for x in txs:
        st = state(x)
        if x['id'] in used or x.get('bankLineId') or st == 'cancelled' or direction(x) != ('in' if line['amount'] > 0 else 'out') or cents(x.get('amount')) != abs(line['amount']):
            continue
        ref = str((x.get('settledOn') if st == 'paid' else x.get('due')) or '')[:10]
        days = abs(diff(ref, line['day'])) if ref else None
        if st == 'paid' and (days is None or days > 5):
            continue
        sure = code(x) in flat((line.get('text') or '') + (line.get('doc') or ''))
        n = hits(line.get('text'), x)
        out.append({'id': x['id'], 'sure': sure, 'hits': n, 'days': days, 'paid': st == 'paid',
                    'score': (1000 if sure else 0) + min(n, 3) * 40 + (0 if days is None else max(0, 30 - days)) + (5 if st == 'paid' else 0)})
    return sorted(out, key=lambda c: (-c['score'], c['id']))


def decide(line, c):
    if not c:
        return None
    a, b = c[0], c[1] if len(c) > 1 else None
    if a['sure'] or a['hits'] and (not b or b['hits'] < a['hits']):
        return a
    # parcelas iguais: vale a do vencimento mais perto, quando a outra está longe
    near = a['days'] is not None and a['days'] <= (10 if a['hits'] else 5)
    if b and not (near and b['hits'] == a['hits'] and (b['days'] is None or b['days'] - a['days'] >= 15)):
        return None
    if a['paid'] and not b or a['hits']:
        return a
    return a if line['amount'] < 0 and near else None


def reconcile(lines, txs, rules):
    used, out = set(), []
    for l in sorted(lines, key=lambda l: (l['day'], l['id'])):
        c = candidates(l, txs, used)
        hit = decide(l, c)
        if hit:
            used.add(hit['id'])
            out.append({'id': l['id'], 'do': 'match', 'tx': hit['id'], 'paid': hit['paid']})
            continue
        side = 'in' if l['amount'] > 0 else 'out'
        r = None if c else next((r for r in rules or [] if r.get('key') and r['key'] == rule_key(l.get('text')) and r.get('dir') == side), None)
        out.append({'id': l['id'], 'do': 'rule', 'rule': r['key']} if r else {'id': l['id'], 'do': 'ask', 'options': [x['id'] for x in c[:4]]})
    return out


def active(s):
    return norm(s.get('status')) not in ('cancelada', 'cancelado', 'pausada', 'pausado', 'inativo', 'inativa', 'encerrada', 'encerrado')


def dues(s, today, ahead=35):
    nxt, out = str(s.get('nextDue') or s.get('start') or '')[:10], []
    if not active(s) or not is_day(nxt) or cents(s.get('monthly')) <= 0:
        return {'list': out, 'next': nxt}
    start = str(s.get('start') or '')[:10]
    anchor = int((start if is_day(start) else nxt)[8:10])
    while nxt < add_days(today, -31):
        nxt = add_months(nxt, 1, anchor)
    while nxt <= add_days(today, ahead):
        out.append(nxt)
        nxt = add_months(nxt, 1, anchor)
    return {'list': out, 'next': nxt}


def split_part(total, part):
    t, p = cents(total), cents(part)
    return None if p <= 0 or p >= t else [p / 100, (t - p) / 100]
