"""Financeiro V900: contas, extrato do banco com baixa automática, mensalidades e cobrança.

O CRM nunca movimenta dinheiro: lê o extrato (arquivo ou ligação só de leitura) e registra a baixa.
Os lançamentos continuam sendo os mesmos registros 'transactions'; comissão e financiamento acompanham a baixa como antes.
"""
import hashlib, json, logging, os, re, ssl, tempfile, threading, unicodedata, uuid
from datetime import datetime, timedelta
from types import SimpleNamespace
from urllib.parse import parse_qs, quote, urlsplit
import httpx
from fastapi import Body, Depends, HTTPException
from sqlalchemy import Column, DateTime, Integer, String, Text, UniqueConstraint, select
import fin_core as core

LOG = logging.getLogger('uvicorn.error')
TEAM = {'owner', 'admin', 'manager'}
BANKERS = {'owner', 'admin'}  # saldo e extrato são da empresa inteira, não da equipe de um gerente
CHARGE = 'Olá, {cliente}! Aqui é da {empresa}. {conta}, no valor de {valor}, com vencimento em {vencimento}.{pix}'
INTER = 'https://cdpj.partners.bancointer.com.br'
PLUGGY = 'https://api.pluggy.ai'


def S(v, n=200):
    return ' '.join(str(v if v is not None else '').split())[:n]


def brl(c):
    return 'R$ ' + f'{c / 100:,.2f}'.replace(',', '_').replace('.', ',').replace('_', '.')


def whole(v, lo, hi, default):
    try:
        return max(lo, min(hi, int(v)))
    except (TypeError, ValueError):
        return default


def clean_settings(raw):
    r = raw if isinstance(raw, dict) else {}
    pix, ch, auto = r.get('pix') or {}, r.get('charge') or {}, r.get('auto') or {}
    return {'pix': {k: S(pix.get(k), n) for k, n in (('kind', 10), ('key', 77), ('name', 60), ('city', 40))},
            'charge': {'text': str(ch.get('text') or CHARGE).strip()[:900], 'auto': ch.get('auto') is True, 'before': whole(ch.get('before'), 0, 15, 1), 'after': whole(ch.get('after'), 1, 30, 3), 'template': S(ch.get('template'), 100)},
            'auto': {'match': auto.get('match') is not False, 'subs': auto.get('subs') is not False, 'commissions': auto.get('commissions') is not False}}


# ---------- pix copia e cola (o mesmo de fin-core.js, para a cobrança que sai sozinha) ----------
def pix_code(key, name, city, value, txid):
    tlv = lambda i, v: i + f'{len(v):02d}' + v
    plain = lambda s, n: re.sub(r'[^A-Za-z0-9 .-]', '', ''.join(c for c in unicodedata.normalize('NFD', s) if not '\u0300' <= c <= '\u036f')).strip()[:n]
    p = tlv('00', '01') + tlv('26', tlv('00', 'br.gov.bcb.pix') + tlv('01', key)) + tlv('52', '0000') + tlv('53', '986') + tlv('54', f'{value / 100:.2f}') + tlv('58', 'BR') + tlv('59', plain(name, 25) or 'Recebedor') + tlv('60', plain(city, 15) or 'BRASIL') + tlv('62', tlv('05', txid[:25] or '***')) + '6304'
    c = 0xFFFF
    for ch in p.encode():
        c ^= ch << 8
        for _ in range(8):
            c = (c << 1 ^ 0x1021) & 0xFFFF if c & 0x8000 else c << 1 & 0xFFFF
    return p + f'{c:04X}'


# ---------- leitura do banco ----------
class BankError(Exception):
    pass


def get_json(client, method, url, **k):
    try:
        r = client.request(method, url, **k)
    except httpx.HTTPError:
        raise BankError('O banco não respondeu. O CRM tenta de novo mais tarde.') from None
    if r.status_code in (400, 401, 403):
        raise BankError('O banco recusou a chave. Confira os dados e a permissão de extrato.')
    if r.status_code >= 400:
        raise BankError(f'O banco respondeu com erro {r.status_code}. O CRM tenta de novo mais tarde.')
    try:
        return r.json()
    except ValueError:
        raise BankError('O banco devolveu uma resposta que o CRM não entendeu.') from None


def read_inter(cfg, start, today, client=None):
    """API Banking do Inter Empresas, escopo extrato.read (só leitura), com o certificado da integração."""
    own = client is None
    if own:
        ctx = ssl.create_default_context()
        with tempfile.TemporaryDirectory() as tmp:
            cert, key = os.path.join(tmp, 'c.pem'), os.path.join(tmp, 'k.pem')
            for path, text in ((cert, cfg['cert']), (key, cfg['key'])):
                with open(os.open(path, os.O_WRONLY | os.O_CREAT, 0o600), 'w') as f:
                    f.write(text)
            try:
                ctx.load_cert_chain(cert, key)
            except (ssl.SSLError, OSError, ValueError):
                raise BankError('O certificado e a chave não combinam. Baixe os dois de novo no Inter.') from None
        client = httpx.Client(verify=ctx, timeout=25)
    try:
        token = get_json(client, 'POST', INTER + '/oauth/v2/token', data={'client_id': cfg['clientId'], 'client_secret': cfg['clientSecret'], 'grant_type': 'client_credentials', 'scope': 'extrato.read'}).get('access_token')
        if not token:
            raise BankError('O Inter não liberou o acesso ao extrato.')
        head = {'Authorization': 'Bearer ' + token}
        if cfg.get('account'):
            head['x-conta-corrente'] = re.sub(r'\D', '', cfg['account'])
        rows, page = [], 0
        while page < 40:
            x = get_json(client, 'GET', INTER + '/banking/v2/extrato/completo', headers=head, params={'dataInicio': start, 'dataFim': today, 'pagina': page, 'tamanhoPagina': 1000})
            for t in x.get('transacoes') or []:
                day, value = str(t.get('dataTransacao') or t.get('dataInclusao') or '')[:10], abs(core.cents(t.get('valor')))
                if not core.is_day(day) or not value:
                    continue
                det = t.get('detalhes') if isinstance(t.get('detalhes'), dict) else {}
                out = str(t.get('tipoOperacao') or '').upper().startswith('D')
                who = det.get('nomeRecebedor' if out else 'nomePagador') or ''
                rows.append({'fitid': S(t.get('idTransacao'), 120), 'day': day, 'amount': -value if out else value, 'text': S(' '.join(dict.fromkeys(str(p) for p in (t.get('titulo'), who, t.get('descricao')) if p)), 300), 'doc': S(det.get('txId') or t.get('numeroDocumento'), 80)})
            page += 1
            if x.get('ultimaPagina') is not False or page >= whole(x.get('totalPaginas'), 0, 40, 0):
                break
        bal = get_json(client, 'GET', INTER + '/banking/v2/saldo', headers=head)
        return [{'ext': 'inter', 'name': 'Banco Inter', 'balance': core.cents(bal.get('disponivel')) if bal.get('disponivel') is not None else None, 'rows': rows}]
    finally:
        if own:
            client.close()


def pluggy_key(cfg, client):
    key = get_json(client, 'POST', PLUGGY + '/auth', json={'clientId': cfg['clientId'], 'clientSecret': cfg['clientSecret']}).get('apiKey')
    if not key:
        raise BankError('A Pluggy não liberou o acesso.')
    return {'X-API-KEY': key}


def read_pluggy(cfg, start, today, client=None):
    """Open Finance pela Pluggy: contas e movimentos dos bancos que a pessoa autorizou no banco dela."""
    own = client is None
    client = client or httpx.Client(timeout=25)
    try:
        head, out = pluggy_key(cfg, client), []
        for item in cfg.get('items') or []:
            for a in get_json(client, 'GET', PLUGGY + '/accounts', headers=head, params={'itemId': item}).get('results') or []:
                if a.get('type') != 'BANK':
                    continue  # cartão de crédito não é caixa
                rows, params = [], {'accountId': a['id'], 'dateFrom': start}
                for _ in range(60):
                    x = get_json(client, 'GET', PLUGGY + '/v2/transactions', headers=head, params=params)
                    for t in x.get('results') or []:
                        raw, value = str(t.get('date') or ''), abs(core.cents(t.get('amount')))
                        try:
                            when = datetime.fromisoformat(raw.replace('Z', '+00:00'))
                        except ValueError:
                            continue
                        day = raw[:10] if when.hour == when.minute == 0 else (when - timedelta(hours=3)).date().isoformat()
                        if t.get('status') == 'PENDING' or not value or day > today:
                            continue
                        pay, debit = t.get('paymentData') or {}, t.get('type') == 'DEBIT'
                        who = ((pay.get('receiver') if debit else pay.get('payer')) or {}).get('name') or ''
                        rows.append({'fitid': S(t.get('providerId') or t.get('id'), 120), 'day': day, 'amount': -value if debit else value, 'text': S(' '.join(dict.fromkeys(p for p in (t.get('descriptionRaw') or t.get('description'), who) if p)), 300), 'doc': S(pay.get('receiverReferenceId') or pay.get('referenceNumber'), 80)})
                    after = parse_qs(urlsplit(x.get('next') or '').query).get('after')
                    if not after:
                        break
                    params = {'accountId': a['id'], 'dateFrom': start, 'after': after[0]}
                out.append({'ext': 'pluggy:' + a['id'], 'name': S(a.get('marketingName') or a.get('name') or 'Conta', 60), 'balance': core.cents(a.get('balance')) if a.get('balance') is not None else None, 'rows': rows})
        return out
    finally:
        if own:
            client.close()


READERS = {'inter': read_inter, 'pluggy': read_pluggy}


def install(app, g):
    Base, R = g['Base'], g['Record']
    ctx, utc, role, audit, serial, today = g['context'], g['utc'], g['req_role'], g['add_audit'], g['serialize'], g['business_day']
    Session, Secret = g['SessionLocal'], g['SecretSetting']

    class Fin(Base):
        __tablename__ = 'sv_fin_settings'
        org_id = Column(String, primary_key=True)
        body = Column(Text, nullable=False)  # {settings, accounts, rules, bank}

    class Line(Base):
        __tablename__ = 'sv_fin_lines'
        id = Column(String, primary_key=True)
        org_id = Column(String, nullable=False, index=True)
        account = Column(String, nullable=False)
        fitid = Column(String(120), nullable=False)
        day = Column(String(10), nullable=False)
        amount = Column(Integer, nullable=False)
        text = Column(String(300), nullable=False, default='')
        doc = Column(String(80), nullable=False, default='')
        state = Column(String(12), nullable=False, default='new')
        how = Column(String(12), nullable=False, default='')
        txs = Column(Text, nullable=False, default='[]')
        batch = Column(String, nullable=False, default='')
        created = Column(DateTime, nullable=False)
        __table_args__ = (UniqueConstraint('org_id', 'account', 'fitid', name='uq_sv_fin_line'),)
    Base.metadata.create_all(g['engine'])

    # ---------- guardar ----------
    def load(d, oid, lock=False):
        q = select(Fin).where(Fin.org_id == oid)
        row = d.scalar(q.with_for_update() if lock else q)
        x = json.loads(row.body) if row else {}
        return row, {'settings': clean_settings(x.get('settings')), 'accounts': x.get('accounts') or [], 'rules': x.get('rules') or [], 'bank': x.get('bank') or {}}

    def store(d, oid, x, row=None):
        row = row or d.get(Fin, oid)
        if row:
            row.body = json.dumps(x, ensure_ascii=False)
        else:
            d.add(Fin(org_id=oid, body=json.dumps(x, ensure_ascii=False)))
        d.flush()

    def secret(d, oid, value=None):
        """Chaves do banco: cifradas, nunca voltam para a tela."""
        row = d.scalar(select(Secret).where(Secret.org_id == oid, Secret.key == 'fin_bank'))
        if value is None:
            raw = g['read_secret'](d, oid, 'fin_bank')
            return json.loads(raw) if raw else None
        if value == '':
            if row:
                d.delete(row)
            return None
        if not g['FERNET']:
            raise HTTPException(503, 'O servidor ainda não tem a chave de criptografia (APP_ENCRYPTION_KEY).')
        enc = g['FERNET'].encrypt(json.dumps(value).encode()).decode()
        if row:
            row.encrypted_value = enc
        else:
            d.add(Secret(org_id=oid, key='fin_bank', encrypted_value=enc))

    def names(d, oid):
        out = {}
        for r in d.scalars(select(R).where(R.org_id == oid, R.kind == 'leads').execution_options(yield_per=400)):
            x = json.loads(r.body)
            out[r.id] = {'id': r.id, 'name': S(x.get('name'), 160), 'phone': re.sub(r'\D', '', str(x.get('phone') or ''))}
        return out

    def txs_of(d, oid, people):
        out, seller = [], {r.id: S(json.loads(r.body).get('sellerId'), 100) for r in d.scalars(select(R).where(R.org_id == oid, R.kind == 'commissions'))}
        for r in d.scalars(select(R).where(R.org_id == oid, R.kind == 'transactions').execution_options(yield_per=400)):
            x = serial(r)
            x['clientName'] = people.get(x.get('leadId'), {}).get('name', '')
            if x.get('commissionId'):
                x['payee'] = seller.get(x['commissionId'], '')
            out.append(x)
        return out

    def row_of(d, oid, rid, kind='transactions'):
        r = d.scalar(select(R).where(R.org_id == oid, R.kind == kind, R.id == rid).with_for_update())
        if not r:
            raise HTTPException(404, 'Conta não encontrada. Atualize a página.' if kind == 'transactions' else 'Mensalidade não encontrada. Atualize a página.')
        return r, json.loads(r.body)

    def write(r, x):
        r.body = json.dumps(x, ensure_ascii=False)
        r.updated = utc()

    LINKED = ('commissionId', 'financingId', 'purchaseId')

    # ---------- baixa e volta atrás ----------
    def settle(d, oid, r, x, day, method='', account='', line=''):
        if core.state(x) != 'pending':
            raise HTTPException(409, 'Esta conta já teve baixa ou foi cancelada.')
        if x.get('externalId'):
            raise HTTPException(409, 'Esta cobrança é de um provedor externo; a baixa vem dele.')
        x.update(paid=True, status='Pago', settledOn=day, method=method or x.get('method', ''))
        if account:
            x['bankAccount'] = account
        if line:
            x['bankLineId'] = line
        write(r, x)
        g['sv_cf_settled'](d, SimpleNamespace(org_id=oid), r, x)

    def reopen(d, oid, r, x):
        if x.get('externalId'):
            raise HTTPException(409, 'Esta cobrança é de um provedor externo.')
        x.update(paid=False, status='Previsto')
        for k in ('settledOn', 'bankLineId'):
            x.pop(k, None)
        write(r, x)
        for key, kind, back in (('commissionId', 'commissions', 'Liberada'), ('financingId', 'financings', 'Aprovado')):
            if x.get(key):
                o = d.scalar(select(R).where(R.org_id == oid, R.kind == kind, R.id == x[key]))
                if o:
                    b = json.loads(o.body)
                    b['status'] = back
                    b.pop('settledOn', None)
                    write(o, b)

    def split_off(d, oid, r, x, part):
        """Fica nesta conta o que foi pago; o resto vira outra conta, com o mesmo vencimento."""
        if any(x.get(k) for k in LINKED) or x.get('externalId'):
            raise HTTPException(409, 'Esta conta nasceu em outra página e só aceita o valor inteiro.')
        both = core.split_part(x.get('amount'), part)
        if not both:
            raise HTTPException(422, 'Informe um valor menor que o da conta.')
        rest = {k: v for k, v in x.items() if k not in ('bankLineId', 'settledOn', 'chargedOn', 'charges')}
        rest.update(name=S(re.sub(r' \(restante\)$', '', x.get('name') or 'Conta'), 280) + ' (restante)', amount=both[1], paid=False, status='Previsto')
        x['amount'] = both[0]
        d.add(R(org_id=oid, kind='transactions', body=json.dumps(rest, ensure_ascii=False)))

    # ---------- extrato ----------
    def guess(text):
        t = ' ' + re.sub(r'[^a-z]+', ' ', core.norm(text)) + ' '
        return 'Pix' if ' pix ' in t else 'Boleto' if ' boleto ' in t or ' cobranca ' in t else 'Transferência' if ' ted ' in t or ' doc ' in t or ' transf' in t else ''

    def new_tx(oid, line, name, category, account):
        body = {'name': S(name, 280) or line.text, 'type': 'Entrada' if line.amount > 0 else 'Saída', 'amount': abs(line.amount) / 100, 'category': S(category, 80), 'due': line.day, 'settledOn': line.day, 'paid': True, 'status': 'Pago', 'method': guess(line.text), 'bankAccount': account, 'bankLineId': line.id}
        return R(id=str(uuid.uuid4()), org_id=oid, kind='transactions', body=json.dumps(body, ensure_ascii=False))

    def run_match(d, oid, x, ids=None):
        """Confere os movimentos que ainda não têm conta. Só dá baixa sozinho quando não há dúvida."""
        lines = [l for l in d.scalars(select(Line).where(Line.org_id == oid, Line.state == 'new')) if ids is None or l.id in ids]
        if not lines or not x['settings']['auto']['match']:
            return 0
        by = {l.id: l for l in lines}
        acc = {a['id']: a['name'] for a in x['accounts']}
        txs = [t for t in txs_of(d, oid, names(d, oid)) if not (t.get('externalId') and core.state(t) == 'pending')]
        done = 0
        for p in core.reconcile([{'id': l.id, 'day': l.day, 'amount': l.amount, 'text': l.text, 'doc': l.doc} for l in lines], txs, x['rules']):
            l = by[p['id']]
            if p['do'] == 'match':
                r, b = row_of(d, oid, p['tx'])
                if p['paid']:
                    b['bankLineId'] = l.id
                    write(r, b)
                    l.how = 'link'
                else:
                    settle(d, oid, r, b, l.day, guess(l.text), acc.get(l.account, ''), l.id)
                    l.how = 'auto'
                l.state, l.txs = 'matched', json.dumps([r.id])
                done += 1
            elif p['do'] == 'rule':
                rule = next(q for q in x['rules'] if q['key'] == p['rule'] and q['dir'] == ('in' if l.amount > 0 else 'out'))
                l.how = 'rule'
                if rule.get('ignore'):
                    l.state = 'ignored'
                else:
                    r = new_tx(oid, l, rule.get('name'), rule.get('category'), acc.get(l.account, ''))
                    d.add(r)
                    l.state, l.txs = 'created', json.dumps([r.id])
                done += 1
        d.flush()
        return done

    def take(d, oid, x, account, rows, balance, balance_day, source):
        """Guarda movimentos novos (repetido não entra duas vezes) e atualiza o saldo."""
        clean = []
        for q in rows[:5000]:
            day, amount, fit = str(q.get('day') or ''), q.get('amount'), S(q.get('fitid'), 120)
            if core.is_day(day) and isinstance(amount, int) and not isinstance(amount, bool) and 0 < abs(amount) < 10**12 and fit and day <= core.add_days(today(), 1):
                clean.append({'day': day, 'amount': amount, 'fitid': fit, 'text': S(q.get('text'), 300) or 'Movimento', 'doc': S(q.get('doc'), 80)})
        have, fits = set(), list({q['fitid'] for q in clean})
        for i in range(0, len(fits), 400):
            have |= set(d.scalars(select(Line.fitid).where(Line.org_id == oid, Line.account == account['id'], Line.fitid.in_(fits[i:i + 400]))))
        fresh, batch = [], uuid.uuid4().hex
        for q in clean:
            if q['fitid'] in have:
                continue
            have.add(q['fitid'])
            l = Line(id=str(uuid.uuid4()), org_id=oid, account=account['id'], batch=batch, created=utc(), state='new', how='', txs='[]', **q)
            d.add(l)
            fresh.append(l)
        if isinstance(balance, int) and not isinstance(balance, bool) and core.is_day(balance_day or '') and balance_day >= (account.get('day') or '') and balance_day <= core.add_days(today(), 1):
            account.update(balance=balance, day=balance_day, stamp=utc().isoformat(), source=source)
        account['lastImport'] = today()
        d.flush()
        store(d, oid, x)
        done = run_match(d, oid, x, {l.id for l in fresh})
        return {'added': len(fresh), 'repeated': len(clean) - len(fresh), 'matched': done, 'batch': batch}

    # ---------- o que acontece sozinho ----------
    def make_dues(d, oid):
        made = 0
        for r in d.scalars(select(R).where(R.org_id == oid, R.kind == 'subscriptions')).all():
            s = json.loads(r.body)
            plan = core.dues(s, today())
            for due in plan['list']:
                tid = str(uuid.uuid5(uuid.NAMESPACE_URL, f'solarviewer:sub:{oid}:{r.id}:{due}'))
                if d.get(R, tid):
                    continue
                body = {'name': s.get('name') or 'Mensalidade', 'type': 'Entrada', 'amount': s['monthly'], 'category': 'Receita recorrente', 'due': due, 'paid': False, 'status': 'Previsto', 'subscriptionId': r.id}
                for k in ('leadId', 'ownerUserId'):
                    if s.get(k):
                        body[k] = s[k]
                d.add(R(id=tid, org_id=oid, kind='transactions', body=json.dumps(body, ensure_ascii=False)))
                made += 1
            if plan['next'] and plan['next'] != str(s.get('nextDue') or '')[:10]:
                s['nextDue'] = plan['next']
                r.body = json.dumps(s, ensure_ascii=False)
        d.flush()
        return made

    def release_commissions(d, oid):
        """Vendedor com a regra 'só depois que o cliente pagar': a comissão é liberada assim que a venda termina de ser paga."""
        n = 0
        for r in d.scalars(select(R).where(R.org_id == oid, R.kind == 'commissions')).all():
            x = json.loads(r.body)
            if x.get('releaseAfterReceipt') is True and not x.get('transactionId') and g['sv_cf_state'](d, oid, 'commissions', x) == 'Pendente':
                try:
                    with d.begin_nested():
                        g['sv_cf_release'](d, oid, r)
                    n += 1
                except HTTPException:
                    continue
        return n

    def send_text(d, oid, phone, text, template):
        token, pid = g['read_secret'](d, oid, 'whatsapp_token'), g['read_secret'](d, oid, 'whatsapp_phone_id')
        if not token or not pid or not phone:
            return False
        body = {'type': 'template', 'template': {'name': template, 'language': {'code': 'pt_BR'}, 'components': [{'type': 'body', 'parameters': [{'type': 'text', 'text': re.sub(r'\s+', ' ', text)}]}]}} if template else {'type': 'text', 'text': {'body': text}}
        try:
            httpx.post(f'https://graph.facebook.com/v23.0/{quote(pid, safe="")}/messages', headers={'Authorization': 'Bearer ' + token}, json={'messaging_product': 'whatsapp', 'to': phone, **body}, timeout=16).raise_for_status()
            return True
        except httpx.HTTPError:
            LOG.warning('Financeiro: cobrança não enviada pelo WhatsApp.')
            return False

    def wa(phone):
        n = re.sub(r'\D', '', str(phone or '')).lstrip('0')
        return '55' + n if len(n) in (10, 11) else n if 12 <= len(n) <= 15 else ''

    def charge_text(cfg, x, company):
        p, due = cfg['pix'], x.get('due') or ''
        code = pix_code(p['key'], p['name'] or company, p['city'], core.cents(x['amount']), core.code(x)) if p['key'] else ''
        data = {'{cliente}': (x.get('clientName') or '').split(' ')[0], '{empresa}': company, '{conta}': x.get('name') or 'Sua conta', '{valor}': brl(core.cents(x['amount'])), '{vencimento}': '/'.join(reversed(due.split('-'))), '{pix}': '\n\nPix copia e cola:\n' + code if code else ''}
        text = cfg['charge']['text']
        for k, v in data.items():
            text = text.replace(k, v)
        return text.strip()

    def auto_charge(oid):
        """Cobrança pelo WhatsApp oficial, só quando a empresa ligou: um aviso antes de vencer e até três depois."""
        with Session() as d:
            _, x = load(d, oid)
            cfg = x['settings']
            if not cfg['charge']['auto'] or not g['read_secret'](d, oid, 'whatsapp_token'):
                return 0
            people, t, sent = names(d, oid), today(), 0
            company = d.get(g['Org'], oid).name
            for tx in txs_of(d, oid, people):
                if core.state(tx) != 'pending' or core.direction(tx) != 'in' or tx.get('financingId') or not core.is_day(str(tx.get('due') or '')[:10]) or tx.get('chargedOn') == t:
                    continue
                late, times = core.diff(tx['due'][:10], t), len(tx.get('charges') or [])
                every = cfg['charge']['after']
                if not (late == -cfg['charge']['before'] or late > 0 and late % every == 0 and late <= every * 3):
                    continue
                phone = wa(people.get(tx.get('leadId'), {}).get('phone'))
                if phone and send_text(d, oid, phone, charge_text(cfg, tx, company), cfg['charge']['template']):
                    r, b = row_of(d, oid, tx['id'])
                    b.update(chargedOn=t, charges=[*(b.get('charges') or []), t][-12:])
                    write(r, b)
                    d.add(R(org_id=oid, kind='messages', body=json.dumps({'content': charge_text(cfg, tx, company), 'leadId': tx.get('leadId'), 'channel': 'WhatsApp', 'phone': phone, 'direction': 'Enviada', 'status': 'Enviada'}, ensure_ascii=False)))
                    d.commit()
                    sent += 1
            return sent

    def sync_bank(oid, client=None):
        """Puxa o extrato da ligação. Só leitura: o escopo pedido não permite pagar nem transferir."""
        with Session() as d:
            cfg = secret(d, oid)
            _, x = load(d, oid)
        if not cfg:
            raise HTTPException(409, 'Nenhum banco ligado.')
        start = core.add_days(max(x['bank'].get('lastDay') or '', core.add_days(today(), -60)), -5)
        try:
            found, error = READERS[cfg['provider']](cfg, start, today(), client), ''
        except BankError as e:
            found, error = [], str(e)
        total = {'added': 0, 'repeated': 0, 'matched': 0}
        with Session() as d:
            row, x = load(d, oid, True)
            for a in found:
                acc = next((q for q in x['accounts'] if q.get('ext') == a['ext']), None)
                if not acc:
                    acc = {'id': uuid.uuid4().hex, 'name': a['name'], 'ext': a['ext'], 'balance': None, 'day': ''}
                    x['accounts'].append(acc)
                for k, v in take(d, oid, x, acc, a['rows'], a['balance'], today(), 'bank').items():
                    if k in total:
                        total[k] += v
            x['bank'].update(error=error, checkedAt=utc().isoformat() + 'Z')
            if not error:
                x['bank']['lastDay'] = today()
            store(d, oid, x)
            d.commit()
        return {**total, 'error': error}

    def tick(oid):
        with Session() as d:
            if not g['paid_access'](d, oid) or not g['module_enabled'](d, oid, 'transactions'):
                return
            _, x = load(d, oid)
            if x['settings']['auto']['subs']:
                make_dues(d, oid)
            if x['settings']['auto']['commissions']:
                release_commissions(d, oid)
            d.commit()
            last = x['bank'].get('checkedAt') or ''
        if x['bank'].get('provider') and (not last or datetime.fromisoformat(last.rstrip('Z')) < utc() - timedelta(hours=2)):
            sync_bank(oid)
        if 9 <= (utc() - timedelta(hours=3)).hour < 18:
            auto_charge(oid)
    g['sv_fin_tick'], g['sv_fin_sync'], g['sv_fin_charge'] = tick, sync_bank, auto_charge

    stop = threading.Event()

    @app.on_event('startup')
    def start_tick():
        if os.getenv('SV_FIN_TICK_ENABLED', '1') != '1':
            return
        stop.clear()

        def loop():
            while not stop.wait(900):
                try:
                    with Session() as d:
                        orgs = list(d.scalars(select(g['Org'].id)))
                except Exception:
                    LOG.warning('Financeiro: rotina automática indisponível agora.')
                    continue
                for oid in orgs:
                    if stop.is_set():
                        break
                    try:
                        tick(oid)
                    except Exception:
                        LOG.warning('Financeiro: rotina automática adiada para uma empresa.')
        threading.Thread(target=loop, daemon=True, name='sv-fin-tick').start()

    @app.on_event('shutdown')
    def stop_tick():
        stop.set()

    # ---------- telas ----------
    def cash_now(d, oid, accounts):
        known = [a for a in accounts if a.get('balance') is not None and a.get('day')]
        if not known:
            return None
        main, by, total = known[0], {a['id']: a for a in known}, sum(a['balance'] for a in known)
        after = {l.id: l for l in d.scalars(select(Line).where(Line.org_id == oid, Line.day > min(a['day'] for a in known)))}
        for r in d.scalars(select(R).where(R.org_id == oid, R.kind == 'transactions').execution_options(yield_per=400)):
            x = json.loads(r.body)
            day = str(x.get('settledOn') or '')[:10]
            if core.state(x) != 'paid' or not day:
                continue
            l = after.get(x.get('bankLineId'))
            if x.get('bankLineId'):
                count = bool(l and l.account in by and l.day > by[l.account]['day'])
            else:
                count = day > main['day'] or day == main['day'] and main.get('source') == 'manual' and r.updated.isoformat() > (main.get('stamp') or '')
            if count:
                total += (1 if core.direction(x) == 'in' else -1) * core.cents(x.get('amount'))
        return total

    def board(d, u):
        oid, banker = u.org_id, u.role in BANKERS
        _, x = load(d, oid)
        people = names(d, oid)
        old = core.add_days(today(), -400)
        txs = [t for t in txs_of(d, oid, people) if core.state(t) == 'pending' or str(t.get('settledOn') or t.get('due') or t['created'])[:10] >= old]
        subs = [serial(r) for r in d.scalars(select(R).where(R.org_id == oid, R.kind == 'subscriptions').order_by(R.created))]
        lines, cash, bank = [], None, {}
        if banker:
            lines = [{'id': l.id, 'account': l.account, 'day': l.day, 'amount': l.amount, 'text': l.text, 'state': l.state, 'how': l.how, 'txs': json.loads(l.txs), 'batch': l.batch} for l in d.scalars(select(Line).where(Line.org_id == oid, Line.day >= old).order_by(Line.day.desc()))]
            with Session() as free:
                cash = cash_now(free, oid, x['accounts'])
            bank = {k: x['bank'].get(k) for k in ('provider', 'error', 'checkedAt', 'items')}
            bank['items'] = len(bank['items'] or [])
        new = [l for l in lines if l['state'] == 'new']
        asks = {p['id']: p['options'] if p['do'] == 'ask' else [p['tx']] for p in core.reconcile(new, txs, [])}
        for l in new:
            l['options'] = asks.get(l['id'], [])
        wired = bool(g['read_secret'](d, oid, 'whatsapp_token') and g['read_secret'](d, oid, 'whatsapp_phone_id'))
        return {'today': today(), 'company': d.get(g['Org'], oid).name, 'txs': txs, 'subs': subs, 'people': sorted(people.values(), key=lambda p: core.norm(p['name'])), 'settings': x['settings'], 'whatsapp': wired,
                'banker': banker, 'cash': cash, 'accounts': [{k: a.get(k) for k in ('id', 'name', 'balance', 'day', 'source', 'lastImport')} for a in x['accounts']] if banker else [], 'lines': lines, 'rules': x['rules'] if banker else [], 'bank': bank}

    @app.get('/api/fin')
    def get_board(c=Depends(ctx)):
        d, u, _ = c
        role(u, TEAM)
        with Session() as free:  # criar mensalidade é da empresa toda, não do recorte de quem abriu
            _, x = load(free, u.org_id)
            if x['settings']['auto']['subs']:
                make_dues(free, u.org_id)
            if x['settings']['auto']['commissions']:
                release_commissions(free, u.org_id)
            free.commit()
        return board(d, u)

    @app.put('/api/fin-settings')
    def put_settings(b: dict = Body(...), c=Depends(ctx)):
        d, u, _ = c
        role(u, BANKERS)
        row, x = load(d, u.org_id, True)
        new = clean_settings(b)
        if new['pix']['key'] and not re.fullmatch(r'\+55\d{11}|\d{11}|\d{14}|[^\s@]+@[^\s@]+\.[^\s@]+|[0-9a-f-]{36}', new['pix']['key']):
            raise HTTPException(422, 'Confira a chave Pix.')
        x['settings'] = new
        if isinstance(b.get('rules'), list):  # só dá para apagar regra por aqui; ela nasce na conferência
            keep = {(q.get('key'), q.get('dir')) for q in b['rules'] if isinstance(q, dict)}
            x['rules'] = [q for q in x['rules'] if (q['key'], q['dir']) in keep]
        store(d, u.org_id, x, row)
        audit(d, u, u.org_id, 'finance.settings', {})
        d.commit()
        return board(d, u)

    def tx_body(d, u, b, old=None):
        base = {k: b[k] for k in ('name', 'type', 'amount', 'category', 'due', 'leadId', 'method', 'payCode', 'settledOn') if k in b}
        x = g['clean']('transactions', base, partial=old is not None)
        if old is None and x.get('type') not in ('Entrada', 'Saída'):
            raise HTTPException(422, 'Escolha se é para receber ou pagar.')
        if 'amount' in x and core.cents(x['amount']) <= 0:
            raise HTTPException(422, 'Informe o valor.')
        g['validate_links'](d, u, 'transactions', {**(old or {}), **x})
        return x

    @app.post('/api/fin/tx', status_code=201)
    def add_tx(b: dict = Body(...), c=Depends(ctx)):
        d, u, _ = c
        role(u, TEAM)
        g['write_kind']('transactions', u)
        x = tx_body(d, u, b)
        times = whole(b.get('repeat'), 1, 60, 1)
        if b.get('paid') is True:
            times = 1
            x.update(due=x.get('due') or today(), settledOn=today())
        if times > 1 and not x.get('due'):
            raise HTTPException(422, 'Informe o primeiro vencimento.')
        g['sv351_stamp'](d, u, 'transactions', x)
        for i in range(times):
            one = {**x, 'paid': b.get('paid') is True, 'status': 'Pago' if b.get('paid') is True else 'Previsto'}
            if times > 1:
                one['due'] = core.add_months(x['due'], i)
                if i:
                    one.pop('payCode', None)
            d.add(R(org_id=u.org_id, kind='transactions', body=json.dumps(one, ensure_ascii=False)))
        audit(d, u, u.org_id, 'transactions.create', {'count': times})
        d.commit()
        return board(d, u)

    @app.patch('/api/fin/tx/{rid}')
    def edit_tx(rid: str, b: dict = Body(...), c=Depends(ctx)):
        d, u, _ = c
        role(u, TEAM)
        r, old = row_of(d, u.org_id, rid)
        x = tx_body(d, u, b, old)
        changed = {k for k, v in x.items() if (old.get(k) or '') != (v or '')}
        paid = core.state(old) == 'paid'
        free = {'name', 'category', 'leadId', 'method'} | ({'settledOn'} if not old.get('bankLineId') else set()) if paid else {'name', 'amount', 'category', 'due', 'leadId', 'method', 'payCode'}
        if any(old.get(k) for k in LINKED):
            free = {'due', 'method', 'payCode'} - ({'due'} if paid else set())
        if changed - free:
            raise HTTPException(409, 'Desfaça a baixa antes de mudar o valor ou a data.' if paid else 'Esta conta nasceu em outra página. Mude o valor por lá.')
        if x.get('settledOn', '') > today():
            raise HTTPException(422, 'A data da baixa não pode ser no futuro.')
        write(r, {**old, **x})
        audit(d, u, u.org_id, 'transactions.update', {'id': rid, 'changed': sorted(changed)})
        d.commit()
        return board(d, u)

    @app.post('/api/fin/tx/{rid}/{action}')
    def act_tx(rid: str, action: str, b: dict = Body(default={}), c=Depends(ctx)):
        d, u, _ = c
        role(u, TEAM)
        r, x = row_of(d, u.org_id, rid)
        day = str(b.get('day') or today())[:10]
        if action in ('settle', 'part'):
            if not core.is_day(day) or day > today():
                raise HTTPException(422, 'Escolha uma data até hoje.')
            if action == 'part':
                if core.state(x) != 'pending':
                    raise HTTPException(409, 'Esta conta já teve baixa ou foi cancelada.')
                split_off(d, u.org_id, r, x, b.get('amount'))
            settle(d, u.org_id, r, x, day, S(b.get('method'), 60))
        elif action == 'reopen':
            if x.get('bankLineId'):
                raise HTTPException(409, 'Esta baixa veio do extrato. Desfaça em Caixa e banco.')
            reopen(d, u.org_id, r, x)
        elif action == 'cancel':
            if any(x.get(k) for k in LINKED) or core.state(x) != 'pending':
                raise HTTPException(409, 'Só dá para cancelar conta em aberto criada aqui.')
            x.update(status='Cancelado', paid=False)
            write(r, x)
        elif action == 'charged':
            x.update(chargedOn=today(), charges=[*(x.get('charges') or []), today()][-12:])
            write(r, x)
        else:
            raise HTTPException(404, 'Ação desconhecida.')
        audit(d, u, u.org_id, 'finance.' + action, {'id': rid})
        d.commit()
        return board(d, u)

    # ---------- mensalidades ----------
    def future_out(d, oid, sid, after):
        """Tira as contas futuras ainda abertas de uma mensalidade, para nascerem de novo com o valor certo."""
        first = ''
        for r in d.scalars(select(R).where(R.org_id == oid, R.kind == 'transactions')).all():
            x = json.loads(r.body)
            due = str(x.get('due') or '')
            if x.get('subscriptionId') == sid and core.state(x) == 'pending' and due > after:
                first = min(first or due, due)
                d.delete(r)
        d.flush()
        return first

    def sub_body(d, u, b, old=None):
        s = g['clean']('subscriptions', {k: b[k] for k in ('name', 'leadId', 'monthly', 'start', 'status', 'plan', 'plantId') if k in b}, partial=old is not None)
        full = {**(old or {}), **s}
        if core.cents(full.get('monthly')) <= 0:
            raise HTTPException(422, 'Informe o valor por mês.')
        if not core.is_day(str(full.get('start') or full.get('nextDue') or '')[:10]):
            raise HTTPException(422, 'Informe o primeiro vencimento.')
        g['validate_links'](d, u, 'subscriptions', full)
        return s

    @app.post('/api/fin/subs', status_code=201)
    def add_sub(b: dict = Body(...), c=Depends(ctx)):
        d, u, _ = c
        role(u, TEAM)
        s = {**sub_body(d, u, b), 'status': 'Ativa'}
        s['nextDue'] = s['start']
        g['sv351_stamp'](d, u, 'subscriptions', s)
        d.add(R(org_id=u.org_id, kind='subscriptions', body=json.dumps(s, ensure_ascii=False)))
        d.flush()
        make_dues(d, u.org_id)
        audit(d, u, u.org_id, 'subscriptions.create', {})
        d.commit()
        return board(d, u)

    @app.patch('/api/fin/subs/{sid}')
    def edit_sub(sid: str, b: dict = Body(...), c=Depends(ctx)):
        d, u, _ = c
        role(u, TEAM)
        r, old = row_of(d, u.org_id, sid, 'subscriptions')
        s = {**old, **sub_body(d, u, b, old)}
        first = future_out(d, u.org_id, sid, today())
        nxt = min(x for x in (first, str(old.get('nextDue') or '')[:10]) if x) if first or old.get('nextDue') else s['start']
        if s.get('start') != old.get('start') and core.is_day(str(s['start'])[:10]):
            nxt = s['start'] if s['start'] > nxt else core.add_months(nxt, 0, int(s['start'][8:10]))
        if core.active(s) and not core.active(old):  # voltou da pausa: não cobra o tempo parado
            while nxt < today():
                nxt = core.add_months(nxt, 1, int(str(s.get('start') or nxt)[8:10]))
        s['nextDue'] = nxt
        write(r, s)
        d.flush()
        make_dues(d, u.org_id)
        audit(d, u, u.org_id, 'subscriptions.update', {'id': sid})
        d.commit()
        return board(d, u)

    # ---------- caixa e banco ----------
    @app.post('/api/fin/accounts')
    def put_account(b: dict = Body(...), c=Depends(ctx)):
        d, u, _ = c
        role(u, BANKERS)
        row, x = load(d, u.org_id, True)
        a = next((a for a in x['accounts'] if a['id'] == b.get('id')), None)
        if b.get('remove') and a:
            if d.scalar(select(Line.id).where(Line.org_id == u.org_id, Line.account == a['id']).limit(1)):
                raise HTTPException(409, 'Esta conta já tem extrato guardado e não pode ser apagada.')
            x['accounts'].remove(a)
        else:
            if not a:
                a = {'id': uuid.uuid4().hex, 'name': 'Conta principal', 'balance': None, 'day': ''}
                x['accounts'].append(a)
            a['name'] = S(b.get('name'), 60) or a['name']
            if b.get('balance') not in (None, ''):
                a.update(balance=core.cents(b['balance']), day=today(), stamp=utc().isoformat(), source='manual')
        store(d, u.org_id, x, row)
        audit(d, u, u.org_id, 'finance.account', {})
        d.commit()
        return board(d, u)

    @app.post('/api/fin/statement')
    def statement(b: dict = Body(...), c=Depends(ctx)):
        d, u, _ = c
        role(u, BANKERS)
        rows = b.get('rows')
        if not isinstance(rows, list) or not rows or not all(isinstance(q, dict) for q in rows):
            raise HTTPException(422, 'Não achei movimentos neste arquivo.')
        with Session() as free:
            row, x = load(free, u.org_id, True)
            tag = hashlib.sha256((u.org_id + '|' + S(b.get('bank'), 60) + '|' + S(b.get('number'), 40)).encode()).hexdigest()[:20] if b.get('number') else ''
            a = next((a for a in x['accounts'] if a['id'] == b.get('account')), None) or next((a for a in x['accounts'] if tag and a.get('tag') == tag), None)
            if not a:
                plain = [q for q in x['accounts'] if not q.get('ext') and not q.get('tag')]
                a = plain[0] if len(plain) == 1 else None
            if not a:
                end = re.sub(r'\D', '', S(b.get('number'), 40))[-4:]
                a = {'id': uuid.uuid4().hex, 'name': (S(b.get('bank'), 40).title() or 'Conta') + (' final ' + end if end else ''), 'balance': None, 'day': ''}
                x['accounts'].append(a)
            if tag:
                a['tag'] = tag
            out = take(free, u.org_id, x, a, rows, b.get('balance'), b.get('balanceDay'), 'file')
            audit(free, u, u.org_id, 'finance.statement', {k: out[k] for k in ('added', 'repeated', 'matched')})
            free.commit()
        d.expire_all()
        return {**board(d, u), 'result': out}

    def undo_line(d, oid, l):
        for tid in json.loads(l.txs):
            r = d.scalar(select(R).where(R.org_id == oid, R.kind == 'transactions', R.id == tid))
            if not r:
                continue
            x = json.loads(r.body)
            if l.state == 'created':
                d.delete(r)
            elif l.how == 'link':
                x.pop('bankLineId', None)
                write(r, x)
            else:
                reopen(d, oid, r, x)
        l.state, l.how, l.txs = 'new', '', '[]'

    @app.post('/api/fin/lines/{lid}')
    def act_line(lid: str, b: dict = Body(...), c=Depends(ctx)):
        d, u, _ = c
        role(u, BANKERS)
        oid, do = u.org_id, b.get('do')
        with Session() as free:
            l = free.scalar(select(Line).where(Line.org_id == oid, Line.id == lid).with_for_update())
            if not l:
                raise HTTPException(404, 'Movimento não encontrado.')
            row, x = load(free, oid, True)
            acc = next((a['name'] for a in x['accounts'] if a['id'] == l.account), '')
            if do == 'undo':
                undo_line(free, oid, l)
            elif l.state != 'new':
                raise HTTPException(409, 'Este movimento já foi resolvido.')
            elif do == 'match':
                ids = list(dict.fromkeys(b.get('txs') or []))[:30]
                pairs = [row_of(free, oid, i) for i in ids]
                side, total = 'in' if l.amount > 0 else 'out', sum(core.cents(q.get('amount')) for _, q in pairs)
                if not pairs or any(core.direction(q) != side or q.get('bankLineId') for _, q in pairs):
                    raise HTTPException(409, 'Escolha uma conta do mesmo lado: entrada com entrada, saída com saída.')
                paid = [core.state(q) == 'paid' for _, q in pairs]
                if total != abs(l.amount):
                    if len(pairs) != 1 or total < abs(l.amount) or paid[0]:
                        raise HTTPException(409, f'A soma das contas ({brl(total)}) não bate com o movimento ({brl(abs(l.amount))}).')
                    split_off(free, oid, *pairs[0], abs(l.amount) / 100)
                if any(paid) and not all(paid):
                    raise HTTPException(409, 'Escolha só contas em aberto, ou só contas que já tinham baixa.')
                for (r, q), was in zip(pairs, paid):
                    if was:
                        q['bankLineId'] = l.id
                        write(r, q)
                    else:
                        settle(free, oid, r, q, l.day, guess(l.text), acc, l.id)
                l.state, l.how, l.txs = 'matched', 'link' if all(paid) else 'user', json.dumps(ids)
            elif do in ('create', 'ignore'):
                name, category = S(b.get('name'), 280) or l.text, S(b.get('category'), 80)
                l.how = 'user'
                if do == 'create':
                    r = new_tx(oid, l, name, category, acc)
                    free.add(r)
                    l.state, l.txs = 'created', json.dumps([r.id])
                else:
                    l.state = 'ignored'
                key, side = core.rule_key(l.text), 'in' if l.amount > 0 else 'out'
                if b.get('always') is True and key:
                    x['rules'] = [q for q in x['rules'] if (q['key'], q['dir']) != (key, side)][-199:] + [{'key': key, 'dir': side, 'name': name, 'category': category, 'ignore': do == 'ignore'}]
                    store(free, oid, x, row)
                    free.flush()
                    run_match(free, oid, x)
            else:
                raise HTTPException(422, 'Ação desconhecida.')
            audit(free, u, oid, 'finance.line', {'id': lid, 'do': do})
            free.commit()
        d.expire_all()
        return board(d, u)

    # ---------- ligação com o banco ----------
    @app.put('/api/fin/bank')
    def put_bank(b: dict = Body(...), c=Depends(ctx)):
        d, u, _ = c
        role(u, BANKERS)
        kind = b.get('provider')
        keys = {'inter': ('clientId', 'clientSecret', 'cert', 'key'), 'pluggy': ('clientId', 'clientSecret')}.get(kind)
        if not keys:
            raise HTTPException(422, 'Escolha o banco.')
        cfg = {k: str(b.get(k) or '').strip()[:20000] for k in keys}
        if not all(cfg.values()):
            raise HTTPException(422, 'Preencha todos os campos.')
        cfg.update(provider=kind, account=S(b.get('account'), 30))
        try:
            if kind == 'pluggy':
                old = secret(d, u.org_id) or {}
                cfg['items'] = old.get('items') or [] if old.get('clientId') == cfg['clientId'] else []
                with httpx.Client(timeout=25) as client:
                    pluggy_key(cfg, client)
            else:
                read_inter(cfg, core.add_days(today(), -1), today())
        except BankError as e:
            raise HTTPException(409, str(e)) from None
        secret(d, u.org_id, cfg)
        row, x = load(d, u.org_id, True)
        x['bank'] = {'provider': kind, 'items': cfg.get('items') or []}
        store(d, u.org_id, x, row)
        audit(d, u, u.org_id, 'finance.bank', {'provider': kind})
        d.commit()
        out = sync_bank(u.org_id) if kind == 'inter' or cfg.get('items') else {}
        d.expire_all()
        return {**board(d, u), 'result': out}

    @app.post('/api/fin/bank/token')
    def bank_token(c=Depends(ctx)):
        d, u, _ = c
        role(u, BANKERS)
        cfg = secret(d, u.org_id)
        if not cfg or cfg['provider'] != 'pluggy':
            raise HTTPException(409, 'Salve as chaves da Pluggy primeiro.')
        try:
            with httpx.Client(timeout=25) as client:
                return {'token': get_json(client, 'POST', PLUGGY + '/connect_token', headers=pluggy_key(cfg, client), json={'options': {'clientUserId': hashlib.sha256(u.org_id.encode()).hexdigest()[:24], 'avoidDuplicates': True}}).get('accessToken')}
        except BankError as e:
            raise HTTPException(409, str(e)) from None

    @app.post('/api/fin/bank/item')
    def bank_item(b: dict = Body(...), c=Depends(ctx)):
        d, u, _ = c
        role(u, BANKERS)
        cfg, item = secret(d, u.org_id), str(b.get('item') or '')
        if not cfg or cfg['provider'] != 'pluggy' or not re.fullmatch(r'[0-9a-f-]{36}', item):
            raise HTTPException(422, 'A autorização do banco não chegou. Tente de novo.')
        cfg['items'] = [*[i for i in cfg.get('items') or [] if i != item], item][-20:]
        secret(d, u.org_id, cfg)
        row, x = load(d, u.org_id, True)
        x['bank']['items'] = cfg['items']
        store(d, u.org_id, x, row)
        d.commit()
        out = sync_bank(u.org_id)
        d.expire_all()
        return {**board(d, u), 'result': out}

    @app.post('/api/fin/bank/sync')
    def bank_sync(c=Depends(ctx)):
        d, u, _ = c
        role(u, BANKERS)
        out = sync_bank(u.org_id)
        d.expire_all()
        return {**board(d, u), 'result': out}

    @app.delete('/api/fin/bank')
    def bank_off(c=Depends(ctx)):
        d, u, _ = c
        role(u, BANKERS)
        secret(d, u.org_id, '')
        row, x = load(d, u.org_id, True)
        x['bank'] = {}
        store(d, u.org_id, x, row)
        audit(d, u, u.org_id, 'finance.bank.off', {})
        d.commit()
        return board(d, u)
