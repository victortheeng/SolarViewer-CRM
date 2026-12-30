"""Engenharia V800: regras da esteira da obra (sem banco e sem rede).

Espelho de static/eng-core.js, que o navegador usa na demonstração. A definição de etapas, fotos, documentos e
mensagens é uma só, em static/eng-flow.js. tests/test_eng_core.py roda o mesmo roteiro nos dois e exige o mesmo resultado.
"""
import json, math, re
from datetime import date, timedelta
from pathlib import Path

_raw = (Path(__file__).parent / 'static' / 'eng-flow.js').read_text(encoding='utf-8')
_raw = _raw[_raw.index('self.ENG_FLOW='):]
FLOW = json.loads(_raw[_raw.index('{'):_raw.rindex('}') + 1])
KEYS = ('visita', 'projeto', 'parecer', 'materiais', 'instalacao', 'vistoria')


class EngError(Exception):
    pass


def fail(message):
    raise EngError(message)


def S(v, n=300):
    return '' if v is None else str(v).strip()[:n]


def is_day(v):
    if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', str(v or '')):
        return False
    try:
        date.fromisoformat(v)
        return True
    except ValueError:
        return False


def day(v, label=''):
    v = S(v, 10)
    if not is_day(v):
        fail('Informe a data' + (' ' + label if label else '') + '.')
    return v


def past(v, env, label=''):
    v = day(v, label) if v else env['today']
    if v > env['today']:
        fail('A data ' + label + ' não pode ser no futuro.')
    return v


def add_days(d, n):
    return (date.fromisoformat(d) + timedelta(days=n)).isoformat()


def add_work(d, n):
    while n > 0:
        d = add_days(d, 1)
        if date.fromisoformat(d).weekday() < 5:
            n -= 1
    return d


def diff(a, b):
    return (date.fromisoformat(b) - date.fromisoformat(a)).days


def br(d):
    return d[8:10] + '/' + d[5:7] + '/' + d[:4] if d else ''


def N(v, label, top=100000):
    if v is None or v == '':
        return ''
    try:
        n = float(str(v).replace(',', '.', 1))
    except ValueError:
        fail('Valor inválido: ' + label + '.')
    if not math.isfinite(n) or n < 0 or n > top:
        fail('Valor inválido: ' + label + '.')
    n = math.floor(n * 100 + .5) / 100
    return int(n) if n == int(n) else n


def pick(v, options, label):
    v = S(v, 80)
    if v and v not in options:
        fail('Opção inválida: ' + label + '.')
    return v


# como chamar o cliente na mensagem: primeiro nome, tratamento junto do nome, e empresa pelo nome inteiro
TITLES = 'dona dom seu sr sra srta dr dra eng'.split()
PLACES = ('sítio sitio fazenda granja chácara chacara haras padaria panificadora mercado mercadinho mercearia supermercado farmácia farmacia igreja paróquia condomínio condominio edifício residencial posto escola colégio creche clínica clinica hospital laboratório loja restaurante lanchonete pizzaria bar pousada hotel motel empresa associação associacao cooperativa sindicato prefeitura academia oficina indústria industria fábrica fabrica construtora distribuidora auto grupo instituto centro casa').split()
FIRMS = 'ltda me mei epp eireli s/a sa'.split()


def first(name):
    words = re.sub(r'\([^)]*\)', ' ', S(name, 80)).split()
    keys = [re.sub(r'[.,]', '', w.lower()) for w in words]
    if not words:
        return 'Cliente'
    if len(words) > 1 and (keys[0] in PLACES or any(k in FIRMS for k in keys)):
        return ' '.join(words)
    return ' '.join(words[:2]) if keys[0] in TITLES and len(words) > 1 else words[0]


def some(names):
    return ', '.join(names[:2]) + ' e mais ' + str(len(names) - 2) if len(names) > 3 else ', '.join(names)


def field(v):
    if not v:
        fail('Preencha o texto.')
    return v


def _obj(v):
    return v if isinstance(v, dict) else {}


def _int(v):
    if isinstance(v, bool) or v is None or v == '':
        return None
    try:
        n = float(v)
    except (TypeError, ValueError):
        return None
    return int(n) if math.isfinite(n) and n == int(n) else None


def settings(raw):
    r = _obj(raw)
    out = {'days': {}, 'owners': {'designer': '', 'tech': '', 'team': ''}, 'phone': S(r.get('phone'), 20), 'template': S(r.get('template'), 100), 'quietDays': FLOW['quietDays'], 'msgs': {}, 'auto': {}}
    for k, base in FLOW['days'].items():
        v = _int(_obj(r.get('days')).get(k))
        out['days'][k] = v if v is not None and 1 <= v <= 180 else base
    for k in out['owners']:
        out['owners'][k] = S(_obj(r.get('owners')).get(k), 100)
    q = _int(r.get('quietDays'))
    if q is not None and 0 <= q <= 60:
        out['quietDays'] = q
    for m in FLOW['messages']:
        c = _obj(_obj(r.get('msgs')).get(m['id']))
        out['msgs'][m['id']] = {'on': c['on'] if isinstance(c.get('on'), bool) else m['on'], 'text': S(c.get('text'), 700) or m['text']}
    for a in FLOW['auto']:
        c = _obj(r.get('auto')).get(a['id'])
        out['auto'][a['id']] = c if isinstance(c, bool) else a['on']
    out['contacts'], seen = [], set()
    for q in (r.get('contacts') if isinstance(r.get('contacts'), list) else [])[:80]:
        c = _obj(q)
        name = S(c.get('name'), 80)
        if not name or name.lower() in seen:
            continue
        seen.add(name.lower())
        t = re.sub(r'[^0-9]', '', S(c.get('phone'), 30)).lstrip('0')
        n = '55' + t if len(t) in (10, 11) else t
        mail = S(c.get('email'), 120)
        out['contacts'].append({'name': name, 'kind': c['kind'] if c.get('kind') in ('equipe', 'fornecedor', 'outro') else 'outro', 'phone': n if 12 <= len(n) <= 15 else '', 'email': mail if re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+', mail) else ''})
    if isinstance(r.get('surveyRequired'), list):
        out['surveyRequired'] = [k for k in FLOW['surveyFields'] if k in r['surveyRequired']]
    if isinstance(r.get('utilities'), list):
        out['utilities'] = []
        for item in r['utilities'][:12]:
            item = _obj(item)
            name = S(item.get('name'), 80)
            if name and not any(a['name'].lower() == name.lower() for a in out['utilities']):
                req = item.get('required')
                out['utilities'].append({'name': name, 'template': str(item.get('template') or '').strip()[:3000],
                    'required': [a['id'] for a in FLOW['projectDocs'] if isinstance(req, list) and a['id'] in req]})
                portal = S(item.get('portal'), 300)
                if re.fullmatch(r'''https?://[^\s"'<>]+''', portal):
                    out['utilities'][-1]['portal'] = portal
    out['links'] = {}
    for k, base in FLOW['links'].items():
        u = S(_obj(r.get('links')).get(k), 300)
        out['links'][k] = u if re.fullmatch(r'''https?://[^\s"'<>]+''', u) else base
    return out


def new_id(st):
    st['seq'] += 1
    return 'n' + str(st['seq'])


def create(env):
    st = {'v': 1, 'seq': 0, 'created': env['today'], 'phase': 'visita', 'since': env['today'], 'hold': '', 'doneAt': '', 'mute': False,
          'visit': {'status': 'pendente', 'date': '', 'time': '', 'tech': '', 'confirmed': False, 'ask': '', 'route': '', 'fields': {}, 'fixes': [], 'doneAt': '', 'result': '', 'note': ''},
          'project': {'owner': '', 'due': '', 'startedAt': '', 'approvedAt': '', 'na': [], 'art': {'status': 'A emitir', 'number': '', 'due': ''}, 'notes': '', 'strings': '', 'protections': ''},
          'grid': {'utility': '', 'uc': '', 'protocol': '', 'sentAt': '', 'due': '', 'approvedAt': '', 'rejected': '', 'rounds': [], 'askedAt': '', 'askDue': '', 'inspectedAt': '', 'inspectionFails': [], 'meterAt': ''},
          'goods': {'items': [], 'orderedAt': '', 'eta': '', 'supplier': '', 'amount': '', 'shippedAt': '', 'carrier': '', 'tracking': '', 'receivedAt': '', 'receivedBy': '', 'issue': ''},
          'work': {'date': '', 'days': 1, 'team': '', 'confirmed': False, 'ask': '', 'route': '', 'startedAt': '', 'checks': [], 'serial': '', 'groundOhm': '', 'testKw': '', 'signedBy': '', 'signature': '', 'finishedAt': '', 'note': ''},
          'asks': [], 'questions': [], 'diary': [], 'events': [], 'messages': [], 'sent': {}, 'rating': None, 'lastNews': env['today']}
    for x in (env['info'].get('materials') or [])[:60]:
        st['goods']['items'].append({'id': new_id(st), 'name': S(x.get('name'), 160), 'qty': x.get('qty') or 0, 'unit': S(x.get('unit'), 6) or 'un', 'have': bool(x.get('have'))})
    owners = env['settings']['owners']
    st['visit']['tech'] = owners['tech']
    st['work']['team'] = owners['team']
    st['project']['owner'] = owners['designer']
    log(st, env, 'Obra entrou na engenharia', True)
    notify(st, env, 'inicio', {})
    return st


def log(st, env, text, client):
    st['events'].append({'id': new_id(st), 'at': env['now'], 'by': env.get('by') or '', 'text': S(text, 400), 'client': bool(client)})
    if len(st['events']) > 250:
        del st['events'][:len(st['events']) - 250]
    if client:
        st['lastNews'] = env['today']


def utility_name(st, env):
    return st['grid']['utility'] or env['info'].get('utility') or 'concessionária'


# ---------- mensagens ----------
KEEP = ('pendencia', 'pendencia_lembrete', 'resposta')


def retire(st, why, test):
    """O aviso novo aposenta os que ainda não saíram, para o cliente receber só a situação de agora."""
    for m in st['messages']:
        if m['status'] == 'fila' and test(m):
            m['status'], m['why'] = 'desligada', why


def settled(st, text):
    retire(st, 'O cliente já resolveu', lambda m: m['key'].startswith('pendencia') and text in m['text'])


def notify(st, env, key, v):
    m = env['settings']['msgs'].get(key)
    if not m:
        return
    if not m['on']:
        # mensagem desligada não vira registro: a novidade já está no link. Ela só tira da fila o aviso que ficou velho
        if key not in KEEP:
            retire(st, 'O link já mostra a situação nova', lambda q: q['key'] not in KEEP and q['key'] != 'inicio')
        return
    days = v.get('days')
    values = {'nome': first(env['info'].get('name')), 'empresa': env['info'].get('company') or 'nossa equipe', 'concessionaria': utility_name(st, env), 'data': br(v.get('date')), 'hora': ' às ' + v['time'] if v.get('time') else '',
              'tecnico': v.get('tech') or 'nosso técnico', 'prazo': br(v.get('due')) or 'a data combinada', 'dias': ('1 dia' if days == 1 else str(days) + ' dias') if days else '',
              'texto': S(v.get('text'), 300), 'etapa': v.get('stage') or '', 'link': '{link}'}
    text = re.sub(r'\{(\w+)\}', lambda q: values.get(q.group(1), q.group(0)), m['text'])
    text = re.sub(r' {2,}', ' ', re.sub(r'\s+\n', '\n', text)).strip()
    phone = env['info'].get('phone')
    on = bool(not st['mute'] and phone)
    why = '' if on else 'Cliente sem WhatsApp' if not phone else 'Avisos pausados nesta obra'
    if on and key not in KEEP:
        retire(st, 'Já tem aviso mais novo', lambda q: q['key'] not in KEEP)
    st['messages'].append({'id': new_id(st), 'at': env['now'], 'key': key, 'text': text, 'status': 'fila' if on else 'desligada', 'why': why, 'sentAt': ''})
    if len(st['messages']) > 120:
        del st['messages'][:len(st['messages']) - 120]


# ---------- leitura ----------
def count(env, cat):
    return sum(x['cat'] == cat for x in env.get('files') or [])


def survey_missing(st, env):
    out = [FLOW['surveyFields'][k] for k in env['settings'].get('surveyRequired', FLOW['surveyRequired']) if st['visit']['fields'].get(k) in (None, '')]
    for p in FLOW['surveyPhotos']:
        if not count(env, p['id']) and not (p.get('admin') and (env.get('admin') or {}).get(p['admin'])):
            out.append('Foto: ' + p['name'])
    return out


def utility_rules(st, env, name=''):
    key = (name or st['grid']['utility'] or env['info'].get('utility') or '').strip().lower()
    return next((a for a in env['settings'].get('utilities', []) if a['name'].lower() == key), {})


def docs(st, env):
    required = utility_rules(st, env).get('required', [])
    out = []
    for q in FLOW['projectDocs']:
        if q.get('when') and not (env['info'].get(q['when']) or 0) > 0:
            continue
        n = count(env, 'doc_' + q['id'])
        na = q['id'] not in required and q['id'] in st['project']['na']
        out.append({'id': q['id'], 'name': q['name'], 'files': n, 'na': na, 'ok': n > 0 or na})
        if q['id'] in required:
            out[-1]['required'] = True
    return out


def work_missing(st, env):
    out = [c['name'] for c in FLOW['installChecks'] if c['id'] not in st['work']['checks']]
    out += ['Foto: ' + p['name'] for p in FLOW['installPhotos'] if not count(env, p['id'])]
    if not st['work']['serial']:
        out.append('Número de série do inversor')
    return out


def done(st):
    return {'visita': st['visit']['status'] in ('aprovada', 'dispensada'), 'projeto': bool(st['project']['approvedAt']), 'parecer': bool(st['grid']['approvedAt']),
            'materiais': bool(st['goods']['receivedAt']) and not st['goods']['issue'], 'instalacao': bool(st['work']['finishedAt']), 'vistoria': bool(st['grid']['meterAt'])}


def phase_of(st):
    d = done(st)
    return next((k for k in KEYS if not d[k]), 'ligada')


def todos(st, env):
    t, d, today, days = [], done(st), env['today'], env['settings']['days']

    def add(phase, text, act, due='', wait='', who=''):
        due = due or ''
        late = bool(due) and due < today
        t.append({'phase': phase, 'text': text, 'act': act, 'due': due, 'late': late, 'days': diff(due, today) if late else 0, 'wait': wait, 'who': who or ''})

    def questions():
        for q in st['questions']:
            if not q['answer']:
                add(st['phase'], 'Responder dúvida: ' + q['text'][:80], 'answer', q['day'])
    if st['phase'] == 'ligada':
        questions()
        return t
    if st['hold']:
        add(st['phase'], 'Obra parada: ' + st['hold'], 'resume')
        return t
    questions()
    v, p, gr, g, w = st['visit'], st['project'], st['grid'], st['goods'], st['work']
    if not d['visita']:
        if v['ask']:
            add('visita', 'Cliente pediu outro horário: ' + v['ask'], 'visit.schedule', today, who=v['tech'])
        elif not v['date']:
            add('visita', 'Marcar a visita técnica', 'visit.schedule', add_days(st['since'], days['visita']))
        else:
            add('visita', 'Terminar a visita técnica' if v['status'] == 'campo' else 'Fazer a visita técnica', 'visit.open', v['date'], who=v['tech'])
    for x in v['fixes']:
        if not x['done'] and x['who'] == 'empresa' and d['visita']:
            add(st['phase'], 'Adequação: ' + x['text'], 'visit.fixes')
    if d['visita'] and not d['projeto']:
        miss = [x['name'] for x in docs(st, env) if not x['ok']]
        if p['art']['status'] == 'Aguardando pagamento':
            add('projeto', 'Pagar a ART', 'project.art', p['art']['due'])
        if miss:
            add('projeto', 'Falta no projeto: ' + some(miss), 'project.docs', p['due'], who=p['owner'])
        else:
            add('projeto', 'Aprovar o projeto', 'project.approve', p['due'], who=p['owner'])
    if d['projeto'] and not d['parecer']:
        if gr['rejected']:
            add('parecer', 'Corrigir e reenviar: ' + gr['rejected'], 'grid.send', add_days(gr['rounds'][-1]['rejectedAt'], 3), who=gr.get('owner') or p['owner'])
        elif not gr['sentAt']:
            add('parecer', 'Enviar o projeto para a concessionária', 'grid.send', add_days(p['approvedAt'], 2), who=gr.get('owner') or p['owner'])
        elif gr['due'] and gr['due'] < today:
            add('parecer', 'Cobrar o parecer da concessionária', 'grid.opinion', gr['due'], who=gr.get('owner') or p['owner'])
        else:
            add('parecer', 'Aguardando o parecer da concessionária', 'grid.opinion', gr['due'], wait='concessionária', who=gr.get('owner') or p['owner'])
    if d['projeto'] and not d['materiais']:
        if g['issue']:
            add('materiais', 'Resolver problema na entrega: ' + g['issue'], 'goods.receive', today)
        elif not g['orderedAt']:
            add('materiais', 'Comprar o que falta de material', 'goods.order', add_days(p['approvedAt'], min(5, days['materiais'])))
        elif g['eta'] and g['eta'] < today:
            add('materiais', 'Cobrar a entrega do material', 'goods.receive', g['eta'])
        else:
            add('materiais', 'Material a caminho' if g['shippedAt'] else 'Aguardando a entrega do material', 'goods.receive', g['eta'], wait='fornecedor')
    if not d['instalacao'] and ((d['projeto'] and d['materiais']) or w['date']):
        if w['ask']:
            add('instalacao', 'Cliente pediu outra data: ' + w['ask'], 'work.schedule', today, who=w['team'])
        elif not w['date']:
            add('instalacao', 'Marcar a instalação', 'work.schedule', add_days(g['receivedAt'] or today, min(3, days['instalacao'])))
        elif w['startedAt']:
            add('instalacao', 'Terminar a instalação', 'work.open', add_days(w['startedAt'], w['days'] - 1), who=w['team'])
        elif not d['parecer']:
            add('instalacao', 'Instalação aguardando o parecer da concessionária', 'work.open', w['date'], wait='concessionária', who=w['team'])
        else:
            add('instalacao', 'Fazer a instalação', 'work.open', w['date'], who=w['team'])
    if d['instalacao'] and d['parecer'] and not d['vistoria']:
        if not gr['askedAt']:
            add('vistoria', 'Corrigir e pedir nova vistoria: ' + gr['inspectionFails'][-1]['reason'] if gr['inspectionFails'] else 'Pedir a vistoria', 'grid.ask', add_days(st['since'], 1), who=gr.get('owner') or p['owner'])
        elif not gr['inspectedAt']:
            if gr['askDue'] < today:
                add('vistoria', 'Cobrar a vistoria da concessionária', 'grid.inspect', gr['askDue'], who=gr.get('owner') or p['owner'])
            else:
                add('vistoria', 'Aguardando a vistoria', 'grid.inspect', gr['askDue'], wait='concessionária', who=gr.get('owner') or p['owner'])
        else:
            add('vistoria', 'Registrar a troca do medidor e ligar a usina', 'grid.meter', add_days(gr['inspectedAt'], 2), who=gr.get('owner') or p['owner'])
    for a in st['asks']:
        if not a['doneAt']:
            add(st['phase'], 'Cliente precisa: ' + a['text'], 'asks', add_days(a['day'], 3), wait='cliente')
    return sorted(t, key=lambda x: (bool(x['wait']), not x['late'], x['due'] or '9999'))


def forecast(st, env):
    """Previsão de cada etapa que falta. Uma etapa atrasada empurra as seguintes, então a data do cliente nunca fica no passado."""
    today, days, d, out = env['today'], env['settings']['days'], done(st), {}
    if st['hold'] or st['phase'] == 'ligada':
        return out
    v, p, g, m, w = st['visit'], st['project'], st['grid'], st['goods'], st['work']

    def soon(x, n):
        return x if x >= today else add_work(today, n)
    visita = (v['doneAt'] or today) if d['visita'] else soon(v['date'], 1) if v['date'] else soon(add_days(st['since'] if st['phase'] == 'visita' else today, days['visita']), 2)
    projeto = p['approvedAt'] if d['projeto'] else p['due'] if p['due'] and p['due'] >= max(visita, today) else soon(add_days(visita, days['projeto']), 2)
    parecer = g['approvedAt'] if d['parecer'] else soon(g['due'], 3) if g['sentAt'] and not g['rejected'] else add_days(add_work(today, 2) if g['rejected'] else add_days(max(projeto, today), 2), days['parecer'])
    materiais = m['receivedAt'] if d['materiais'] else add_work(today, 3) if m['issue'] else soon(m['eta'], 2) if m['orderedAt'] else max(add_days(projeto, days['materiais']), add_work(today, 5))
    booked = bool(w['date']) and not w['startedAt'] and w['date'] >= today
    instalacao = w['finishedAt'] if d['instalacao'] else soon(add_days(w['startedAt'], w['days'] - 1), 1) if w['startedAt'] else add_days(w['date'], w['days'] - 1) if booked else add_days(max(parecer, materiais, today), days['instalacao'])
    vistoria = g['meterAt'] if d['vistoria'] else soon(add_work(g['inspectedAt'], 2), 2) if g['inspectedAt'] else soon(g['askDue'], 2) if g['askedAt'] else add_work(max(instalacao, parecer, today), days['vistoria'] + 1)
    for k, x in (('visita', visita), ('projeto', projeto), ('parecer', parecer), ('materiais', materiais), ('instalacao', w['date'] if booked else instalacao), ('vistoria', vistoria)):
        if not d[k]:
            out[k] = x
    out['ligada'] = vistoria
    return out


def parts(st, env):
    """Dentro de cada etapa: o que já foi feito e o que falta, com a data quando existe."""
    v, p, g, m, w, util, d = st['visit'], st['project'], st['grid'], st['goods'], st['work'], utility_name(st, env), done(st)

    def x(text, ok, date=''):
        return {'text': text, 'done': bool(ok), 'date': (date or '') if ok else ''}

    def doc(k):
        return k in p['na'] or count(env, 'doc_' + k) > 0
    return {
        'visita': [x('Data marcada', v['date'] or d['visita']), x('Medidas e fotos no local', d['visita'], v['doneAt'])],
        'projeto': [x('Desenho e memorial do sistema', d['projeto'] or doc('unifilar') and doc('memorial')), x('Responsabilidade técnica (ART)', d['projeto'] or p['art']['status'] == 'Paga' or doc('art')), x('Projeto revisado', d['projeto'], p['approvedAt'])],
        'parecer': [x('Projeto enviado para a ' + util, d['parecer'] or g['sentAt'] and not g['rejected'], g['sentAt']), x('Resposta da ' + util, d['parecer'], g['approvedAt'])],
        'materiais': [x('Compra dos equipamentos', m['orderedAt'], m['orderedAt']), x('Saída para entrega', m['shippedAt'] or d['materiais'], m['shippedAt']), x('Recebimento conferido', d['materiais'], m['receivedAt'])],
        'instalacao': [x('Data marcada', w['date'] or d['instalacao']), x('Início da montagem', w['startedAt'] or d['instalacao'], w['startedAt']), x('Montagem e testes concluídos', d['instalacao'], w['finishedAt'])],
        'vistoria': [x('Vistoria pedida', g['askedAt'] or d['vistoria'], g['askedAt']), x('Vistoria aprovada', g['inspectedAt'], g['inspectedAt']), x('Medidor trocado', g['meterAt'], g['meterAt'])],
        'ligada': []}


def view(st, env):
    d, t = done(st), todos(st, env)
    n = sum(d.values())
    late = [x for x in t if x['late'] and x['wait'] != 'cliente']
    gr, w = st['grid'], st['work']
    r = gr['rounds']
    is_open = st['phase'] != 'ligada'
    return {'phase': st['phase'], 'since': st['since'], 'stuck': diff(st['since'], env['today']) if is_open else 0, 'done': d, 'percent': math.floor(n / 6 * 100 + .5), 'todos': t, 'next': t[0] if t else None,
            'forecast': forecast(st, env), 'linkAt': max((m['sentAt'] for m in st['messages'] if m['status'] == 'enviada'), default='')[:10],
            'late': bool(late), 'lateDays': max([x['days'] for x in late], default=0), 'hold': st['hold'],
            'surveyMissing': survey_missing(st, env), 'docs': docs(st, env), 'workMissing': work_missing(st, env),
            'warn': ('Instalação iniciada antes do parecer da concessionária. Confira a situação da obra.' if w['startedAt'] else 'A instalação está marcada antes do parecer da concessionária. O início fica bloqueado até a aprovação.') if not d['parecer'] and (w['date'] or w['startedAt']) and not d['instalacao'] else '',
            'stats': {'firstPass': (not any(x['rejectedAt'] for x in r)) if gr['approvedAt'] and r else None, 'rounds': len(r), 'toSend': diff(st['project']['startedAt'], r[0]['sentAt']) if r and st['project']['startedAt'] else None,
                      'opinion': diff(r[0]['sentAt'], gr['approvedAt']) if gr['approvedAt'] and r else None, 'build': diff(w['startedAt'] or w['finishedAt'], w['finishedAt']) + 1 if w['finishedAt'] else None,
                      'inspection': diff(w['finishedAt'], gr['meterAt']) if gr['meterAt'] and w['finishedAt'] else None, 'total': diff(st['created'], st['doneAt']) if st['doneAt'] else None,
                      'doneAt': st['doneAt'], 'stars': st['rating']['stars'] if st['rating'] else None}}


# ---------- o que o cliente vê ----------
def client(st, env):
    d, util, p, today, info = done(st), utility_name(st, env), st['phase'], env['today'], env['info']
    v, gr, g, w = st['visit'], st['grid'], st['goods'], st['work']
    when = ''

    def ahead(x):
        return x if x and x >= today else ''
    if st['hold'] and p != 'ligada':
        title, text = 'Sua obra está em pausa', 'Nossa equipe está resolvendo um ponto para continuar. Qualquer dúvida, fale com a gente.'
    elif p == 'visita':
        if v['route'] and v['route'] == today:
            title, text = 'O técnico está a caminho', 'Ele vai conferir o telhado, a entrada de energia e o lugar do inversor.'
        elif v['date']:
            title, text, when = 'Visita técnica marcada', 'Alguém precisa estar em casa para liberar o acesso ao telhado e ao quadro de energia.', v['date']
        else:
            title, text = 'Vamos marcar sua visita técnica', 'Nossa equipe vai escolher uma data e você confirma por aqui.'
    elif p == 'projeto':
        title, text, when = 'Projeto em elaboração', 'Nossa engenharia está desenhando o seu sistema e preparando os documentos da ' + util + '.', ahead(st['project']['due'])
    elif p == 'parecer':
        if gr['rejected']:
            title, text = 'Ajustando o projeto', 'A ' + util + ' pediu um ajuste e nossa engenharia já está corrigindo.'
        elif gr['sentAt']:
            title, text, when = 'Projeto em análise na ' + util, 'O prazo desta etapa é da ' + util + '. Nós acompanhamos e avisamos assim que ela responder.', ahead(gr['due'])
        else:
            title, text = 'Projeto pronto', 'Agora ele segue para a aprovação da ' + util + '.'
    elif p == 'materiais':
        if g['shippedAt']:
            title, text = 'Seus equipamentos estão a caminho', ', '.join(x for x in (g['carrier'], 'código ' + g['tracking'] if g['tracking'] else '') if x) or 'Avisamos assim que chegarem.'
        elif g['orderedAt']:
            title, text = 'Equipamentos comprados', 'Assim que chegarem, marcamos a sua instalação.'
        else:
            title, text = 'Separando seus equipamentos', 'Estamos separando os módulos, o inversor e o restante do material.'
        when = ahead(g['eta'])
    elif p == 'instalacao':
        if w['startedAt']:
            title, text = 'Instalação em andamento', 'Nossa equipe está montando o seu sistema.'
        elif w['route'] and w['route'] == today:
            title, text = 'A equipe está a caminho', 'Deixe livre o acesso ao telhado e ao quadro de energia.'
        elif w['date']:
            title, text, when = 'Instalação marcada', 'Deixe livre o acesso ao telhado e ao quadro de energia.', w['date']
        else:
            title, text = 'Vamos marcar sua instalação', 'Os equipamentos já estão prontos. Nossa equipe vai escolher uma data e você confirma por aqui.'
    elif p == 'vistoria':
        if gr['inspectedAt']:
            title, text = 'Vistoria aprovada', 'Falta só a ' + util + ' trocar o medidor para ligar a sua usina.'
        elif gr['askedAt']:
            title, text, when = 'Aguardando a vistoria da ' + util, 'Um técnico da ' + util + ' vai até a sua casa conferir a instalação e o medidor.', ahead(gr['askDue'])
        else:
            title, text = 'Instalação pronta', 'Agora pedimos a vistoria da ' + util + '. Por enquanto, deixe o sistema desligado.'
    else:
        title, text = 'Sua usina está ligada', 'Seu sistema está gerando energia. Obrigado pela confiança!'
    at = {'visita': v['doneAt'], 'projeto': st['project']['approvedAt'], 'parecer': gr['approvedAt'], 'materiais': g['receivedAt'], 'instalacao': w['finishedAt'], 'vistoria': gr['meterAt'], 'ligada': st['doneAt']}
    # etapa feita antes de a obra entrar aqui não tem data certa, então não inventamos uma
    plan, old, inside = forecast(st, env), st.get('before') or [], parts(st, env)
    at = {k: '' if k in old else x for k, x in at.items()}
    fixed = {'visita': bool(v['date']) and plan.get('visita') == v['date'], 'instalacao': bool(w['date']) and not w['startedAt'] and plan.get('instalacao') == w['date']}
    way = p == 'visita' and v['route'] == today or p == 'instalacao' and not w['startedAt'] and w['route'] == today
    if not when and not way and p != 'ligada':
        when = plan.get(p, '')
    steps = []
    for x in FLOW['phases']:
        k = x['id']
        ok = d.get(k, False)
        state = ('feito' if p == 'ligada' else 'depois') if k == 'ligada' else 'feito' if ok else 'agora' if k == p else 'depois'
        steps.append({'id': k, 'name': x['client'], 'about': x['about'], 'state': state, 'date': at[k] if k == 'ligada' or ok else '', 'plan': plan.get(k, '') if not ok else '', 'set': fixed.get(k, False), 'parts': [] if ok and k in old else inside[k]})
    visit_open = not d['visita'] and ahead(v['date'])
    work_open = not d['instalacao'] and ahead(w['date']) and not w['startedAt']
    shown = {f for x in st['diary'] if x['client'] for f in x['files']}
    return {'name': first(info.get('name')), 'company': info.get('company') or '', 'phone': env['settings']['phone'], 'city': info.get('city') or '', 'kwp': info.get('kwp') or 0, 'panels': info.get('panels') or '', 'inverter': info.get('inverter') or '',
            'title': title, 'text': text, 'when': when, 'set': fixed.get(p, False), 'finish': plan.get('ligada', ''), 'paused': bool(st['hold']) and p != 'ligada', 'percent': math.floor(sum(d.values()) / 6 * 100 + .5), 'finished': p == 'ligada', 'steps': steps,
            'visit': {'date': v['date'], 'time': v['time'], 'who': v['tech'], 'confirmed': v['confirmed'], 'asked': bool(v['ask'])} if visit_open else None,
            'work': {'date': w['date'], 'days': w['days'], 'who': w['team'], 'confirmed': w['confirmed'], 'asked': bool(w['ask'])} if work_open else None,
            'asks': [{'id': a['id'], 'text': a['text'], 'kind': a['kind'], 'done': bool(a['doneAt'])} for a in st['asks']],
            'questions': [{'id': q['id'], 'text': q['text'], 'answer': q['answer'], 'day': q['day']} for q in st['questions']],
            'diary': [{'id': x['id'], 'day': x['day'], 'text': x['text'], 'files': x['files']} for x in reversed(st['diary']) if x['client']],
            'news': [{'at': x['at'], 'text': x['text']} for x in reversed([x for x in st['events'] if x['client']][-12:])],
            'files': [{'id': x['id'], 'name': x['name'], 'mime': x['mime']} for x in env.get('files') or [] if x.get('client') and x['id'] not in shown],
            'rating': st['rating']}


# ---------- ações ----------
TEAM, CLIENT = {}, {}


def action(name, table=TEAM):
    def put(fn):
        table[name] = fn
        return fn
    return put


def by_id(rows, rid, message):
    x = next((q for q in rows if q['id'] == rid), None)
    if not x:
        fail(message)
    return x


def remove(rows, rid, message):
    x = by_id(rows, rid, message)
    rows.remove(x)


def open_ask(st, env, text, kind):
    if sum(not a['doneAt'] for a in st['asks']) >= 12:
        fail('Já existem muitos itens abertos para o cliente.')
    st['asks'].append({'id': new_id(st), 'text': text, 'kind': kind, 'day': env['today'], 'doneAt': '', 'note': '', 'reminded': 0})
    log(st, env, 'Precisamos de você: ' + text, True)
    notify(st, env, 'pendencia', {'text': text})


def start_project(st, env):
    p = st['project']
    p['startedAt'] = p['startedAt'] or env['today']
    if not env['settings']['auto']['startProject']:
        return
    if not p['due']:
        p['due'] = add_days(env['today'], env['settings']['days']['projeto'])
    if not p['owner']:
        p['owner'] = env['settings']['owners']['designer']


def cables(st):
    f, g = st['visit']['fields'], st['goods']

    def put(name, m):
        if m > 0 and not g['orderedAt'] and not any(i['name'] == name for i in g['items']):
            g['items'].append({'id': new_id(st), 'name': name, 'qty': m, 'unit': 'm', 'have': False})
    # ida e volta do cabo solar e percurso do cabo CA, com 10% de folga
    put('Cabo solar CC, vermelho e preto (estimado pela visita)', math.ceil(math.floor(float(f.get('distRoof') or 0) * 220 + .5) / 100))
    put('Cabo CA, percurso até o quadro (estimado pela visita)', math.ceil(math.floor(float(f.get('distPanel') or 0) * 110 + .5) / 100))


@action('visit.schedule')
def _(st, x, env):
    v = st['visit']
    if done(st)['visita']:
        fail('A visita já foi concluída.')
    again, d = bool(v['date']), day(x.get('date'), 'da visita')
    if d < env['today']:
        fail('Escolha uma data a partir de hoje.')
    time = str(x.get('time') or '')
    v.update(date=d, time=time if re.fullmatch(r'([01]\d|2[0-3]):[0-5]\d', time) else '', tech=S(x.get('tech'), 100), confirmed=False, ask='', route='', status='marcada')
    st['sent'].pop('visita_lembrete', None)
    log(st, env, ('Visita técnica remarcada para ' if again else 'Visita técnica marcada para ') + br(d) + (' às ' + v['time'] if v['time'] else ''), True)
    notify(st, env, 'visita_agendada', {'date': d, 'time': v['time'], 'tech': v['tech']})


@action('visit.route')
def _(st, x, env):
    v = st['visit']
    if not v['date'] or done(st)['visita']:
        fail('Marque a visita antes.')
    if v['route'] == env['today']:
        fail('O cliente já foi avisado.')
    v.update(route=env['today'], status='campo')
    log(st, env, 'Técnico a caminho', True)
    notify(st, env, 'a_caminho', {})


RULE = {'roof': lambda q: pick(q, FLOW['roofs'], 'telhado'), 'structure': lambda q: pick(q, FLOW['structures'], 'estrutura'), 'shadow': lambda q: pick(q, FLOW['shadows'], 'sombra'),
        'entry': lambda q: pick(q, FLOW['entries'], 'entrada'), 'sea': lambda q: pick(q, FLOW['yesno'], 'mar'), 'ground': lambda q: pick(q, FLOW['yesno'], 'aterramento'), 'wifi': lambda q: pick(q, FLOW['yesno'], 'Wi-Fi'),
        'tilt': lambda q: N(q, 'inclinação', 90), 'breaker': lambda q: N(q, 'disjuntor', 2000), 'cable': lambda q: N(q, 'cabo de entrada', 500),
        'distRoof': lambda q: N(q, 'distância até o inversor', 1000), 'distPanel': lambda q: N(q, 'distância até o quadro', 1000), 'notes': lambda q: S(q, 1000)}


def roof_size(value):
    n = N(value, 'medida do telhado', 10000)
    if n == 0:
        fail('Informe uma medida positiva.')
    return n


RULE.update(roofWidth=roof_size, roofLength=roof_size,
            match=lambda v: pick(v, ['Confere', 'Revisar', 'Sem estudo'], 'conferência'))


@action('visit.save')
def _(st, x, env):
    v = st['visit']
    if done(st)['visita']:
        fail('Reabra a visita para mudar os dados.')
    for k, value in _obj(x.get('fields')).items():
        if k not in RULE:
            fail('Campo desconhecido.')
        v['fields'][k] = RULE[k](value)
    if v['status'] != 'campo' and v['date'] and v['date'] <= env['today']:
        v['status'] = 'campo'


@action('visit.fix')
def _(st, x, env):
    if len(st['visit']['fixes']) >= 15:
        fail('Limite de 15 adequações.')
    who, text = 'cliente' if x.get('who') == 'cliente' else 'empresa', field(S(x.get('text'), 200))
    st['visit']['fixes'].append({'id': new_id(st), 'text': text, 'who': who, 'done': False})
    if done(st)['visita'] and who == 'cliente' and env['settings']['auto']['clientFixes']:
        open_ask(st, env, text, 'ok')


@action('visit.fixDone')
def _(st, x, env):
    a = by_id(st['visit']['fixes'], x.get('id'), 'Item não encontrado.')
    a['done'] = not a['done']


@action('visit.fixRemove')
def _(st, x, env):
    remove(st['visit']['fixes'], x.get('id'), 'Item não encontrado.')


@action('visit.finish')
def _(st, x, env):
    v = st['visit']
    if done(st)['visita']:
        fail('A visita já foi concluída.')
    miss = survey_missing(st, env)
    if miss and not x.get('force'):
        fail('Falta: ' + ', '.join(miss) + '.')
    v.update(status='aprovada', doneAt=env['today'], result='Aprovada com adequações' if v['fixes'] else 'Aprovada', date=v['date'] or env['today'])
    log(st, env, 'Visita técnica concluída', True)
    if miss:
        log(st, env, 'Visita fechada com itens faltando: ' + ', '.join(miss), False)
    notify(st, env, 'visita_concluida', {})
    if env['settings']['auto']['clientFixes']:
        for a in v['fixes']:
            if a['who'] == 'cliente' and not a['done']:
                open_ask(st, env, a['text'], 'ok')
    if env['settings']['auto']['cables']:
        cables(st)
    start_project(st, env)


@action('visit.skip')
def _(st, x, env):
    if done(st)['visita']:
        fail('A visita já foi concluída.')
    st['visit'].update(status='dispensada', doneAt=env['today'], result='Dispensada')
    log(st, env, 'Visita técnica dispensada', False)
    start_project(st, env)


@action('visit.reopen')
def _(st, x, env):
    if not done(st)['visita']:
        fail('A visita já está aberta.')
    if st['project']['approvedAt']:
        fail('O projeto já foi aprovado. Reabra o projeto antes.')
    st['visit'].update(status='campo' if st['visit']['date'] else 'pendente', doneAt='', result='')
    log(st, env, 'Visita técnica reaberta', False)


@action('project.save')
def _(st, x, env):
    p = st['project']
    if 'owner' in x:
        p['owner'] = S(x['owner'], 100)
    if 'due' in x:
        p['due'] = day(x['due'], 'do prazo') if x['due'] else ''
    for k, n in (('notes', 1500), ('strings', 300), ('protections', 300)):
        if k in x:
            p[k] = S(x[k], n)
    if 'utility' in x:
        st['grid']['utility'] = S(x['utility'], 80)
    if 'uc' in x:
        st['grid']['uc'] = S(x['uc'], 40)
    if 'gridOwner' in x:
        st['grid']['owner'] = S(x['gridOwner'], 100)
    if 'inspectionDate' in x:
        g = st['grid']
        at = day(x['inspectionDate'], 'da vistoria agendada') if x['inspectionDate'] else ''
        if not g['askedAt'] or g['inspectedAt'] or (at and at < g['askedAt']):
            fail('Confira o pedido e a data agendada da vistoria.')
        g['inspectionDate'] = at


@action('project.na')
def _(st, x, env):
    if not any(q['id'] == x.get('id') for q in FLOW['projectDocs']):
        fail('Documento desconhecido.')
    if x.get('id') in utility_rules(st, env).get('required', []):
        fail('Anexo obrigatório para esta concessionária.')
    na = st['project']['na']
    st['project']['na'] = [q for q in na if q != x['id']] if x['id'] in na else na + [x['id']]


@action('project.art')
def _(st, x, env):
    a = st['project']['art']
    if 'status' in x:
        a['status'] = pick(x['status'], FLOW['artStatus'], 'ART') or 'A emitir'
    if 'number' in x:
        a['number'] = S(x['number'], 40)
    if 'due' in x:
        a['due'] = day(x['due'], 'do boleto') if x['due'] else ''
    if 'status' in x:
        log(st, env, 'ART: ' + a['status'], False)


@action('project.approve')
def _(st, x, env):
    p = st['project']
    if not done(st)['visita']:
        fail('Conclua ou dispense a visita técnica antes.')
    if p['approvedAt']:
        fail('O projeto já foi aprovado.')
    miss = [q['name'] for q in docs(st, env) if not q['ok']]
    if miss:
        fail('Falta: ' + ', '.join(miss) + '.')
    p['approvedAt'] = env['today']
    p['startedAt'] = p['startedAt'] or env['today']
    log(st, env, 'Projeto pronto', True)


@action('project.reopen')
def _(st, x, env):
    g = st['grid']
    if not st['project']['approvedAt']:
        fail('O projeto já está aberto.')
    if st['work']['startedAt']:
        fail('A instalação já começou.')
    if g['sentAt'] and not g['rejected']:
        fail('O projeto está na concessionária. Registre a resposta antes de reabrir.')
    st['project']['approvedAt'] = ''
    log(st, env, 'Projeto reaberto', False)


@action('grid.send')
def _(st, x, env):
    g = st['grid']
    if not st['project']['approvedAt']:
        fail('Aprove o projeto antes de enviar.')
    if g['approvedAt']:
        fail('A concessionária já aprovou.')
    if g['sentAt'] and not g['rejected']:
        fail('O projeto já está em análise.')
    at, protocol = past(x.get('date'), env, 'do envio'), field(S(x.get('protocol'), 60))
    required = utility_rules(st, env, S(x.get('utility'), 80)).get('required', [])
    for item in docs(st, env):
        if item['id'] in required and not item['files']:
            fail('Anexo obrigatório: ' + item['name'])
    due = day(x['due'], 'da resposta') if x.get('due') else add_days(at, env['settings']['days']['parecer'])
    if due < at:
        fail('O prazo não pode ser anterior ao protocolo.')
    g.update(protocol=protocol, sentAt=at, rejected='', due=due)
    if x.get('utility'):
        g['utility'] = S(x['utility'], 80)
    g['rounds'].append({'n': len(g['rounds']) + 1, 'protocol': protocol, 'sentAt': at, 'reason': '', 'note': '', 'rejectedAt': ''})
    log(st, env, ('Projeto corrigido e reenviado' if len(g['rounds']) > 1 else 'Projeto enviado') + ' para a ' + utility_name(st, env), True)
    notify(st, env, 'projeto_enviado', {'due': g['due']})


@action('grid.approve')
def _(st, x, env):
    g = st['grid']
    if not g['sentAt'] or g['rejected']:
        fail('Registre o envio antes.')
    if g['approvedAt']:
        fail('O parecer já foi registrado.')
    at = past(x.get('date'), env, 'do parecer')
    if at < g['sentAt']:
        fail('O parecer não pode ser antes do envio.')
    g['approvedAt'] = at
    log(st, env, 'Projeto aprovado pela ' + utility_name(st, env), True)
    notify(st, env, 'parecer_aprovado', {})


@action('grid.reject')
def _(st, x, env):
    g = st['grid']
    if not g['sentAt'] or g['rejected'] or g['approvedAt']:
        fail('Não há projeto em análise.')
    reason, at = field(pick(x.get('reason'), FLOW['rejectReasons'], 'motivo')), past(x.get('date'), env, 'da resposta')
    if at < g['sentAt']:
        fail('A resposta não pode ser antes do envio.')
    r = g['rounds'][-1]
    r.update(reason=reason, note=S(x.get('note'), 400), rejectedAt=at)
    g.update(rejected=reason, due='')
    log(st, env, 'A concessionária pediu um ajuste no projeto', True)
    log(st, env, 'Motivo: ' + reason + ('. ' + r['note'] if r['note'] else ''), False)
    notify(st, env, 'parecer_ajuste', {})


@action('grid.ask')
def _(st, x, env):
    g = st['grid']
    if not st['work']['finishedAt']:
        fail('Conclua a instalação antes de pedir a vistoria.')
    if not g['approvedAt']:
        fail('Falta o parecer da concessionária.')
    if g['askedAt']:
        fail('A vistoria já foi pedida.')
    at = past(x.get('date'), env, 'do pedido')
    due = day(x['due'], 'da vistoria') if x.get('due') else add_work(at, env['settings']['days']['vistoria'])
    if due < at or at < st['work']['finishedAt'] or at < g['approvedAt']:
        fail('Confira a data do pedido e o prazo da vistoria.')
    g.update(askedAt=at, askDue=due)
    if x.get('protocol'):
        g['inspectionProtocol'] = S(x['protocol'], 60)
    log(st, env, 'Vistoria pedida para a concessionária', True)
    notify(st, env, 'vistoria_solicitada', {'due': g['askDue']})


@action('grid.inspect')
def _(st, x, env):
    g = st['grid']
    if not g['askedAt']:
        fail('Peça a vistoria antes.')
    if g['inspectedAt']:
        fail('A vistoria já foi aprovada.')
    at = past(x.get('date'), env, 'da vistoria')
    if at < g['askedAt']:
        fail('A vistoria não pode ser antes do pedido.')
    if x.get('ok'):
        g['inspectedAt'] = at
        log(st, env, 'Vistoria aprovada', True)
        return
    reason = field(pick(x.get('reason'), FLOW['inspectionReasons'], 'motivo'))
    entry = {'at': at, 'reason': reason, 'note': S(x.get('note'), 400)}
    if g.get('inspectionProtocol'):
        entry['protocol'] = g.pop('inspectionProtocol')
    g['inspectionFails'].append(entry)
    g.update(askedAt='', askDue='')
    g.pop('inspectionDate', None)
    log(st, env, 'A concessionária pediu um ajuste na vistoria', True)
    log(st, env, 'Motivo: ' + reason, False)
    notify(st, env, 'vistoria_ajuste', {})


@action('grid.meter')
def _(st, x, env):
    g = st['grid']
    if not g['inspectedAt']:
        fail('Registre a vistoria aprovada antes.')
    at = past(x.get('date'), env, 'da troca')
    if at < g['inspectedAt']:
        fail('A troca não pode ser antes da vistoria.')
    if g['meterAt']:
        fail('A conexão já foi registrada.')
    if x.get('meter'):
        g['meterNumber'] = S(x['meter'], 80)
    g['meterAt'] = st['doneAt'] = at
    log(st, env, 'Medidor trocado e usina ligada', True)
    notify(st, env, 'usina_ligada', {})


@action('goods.add')
def _(st, x, env):
    items = st['goods']['items']
    if len(items) >= 80:
        fail('Limite de 80 itens.')
    q = N(x.get('qty'), 'quantidade')
    if not q:
        fail('Informe a quantidade.')
    rid = new_id(st)
    items.append({'id': rid, 'name': field(S(x.get('name'), 160)), 'qty': q, 'unit': 'm' if x.get('unit') == 'm' else 'un', 'have': False})


@action('goods.have')
def _(st, x, env):
    i = by_id(st['goods']['items'], x.get('id'), 'Item não encontrado.')
    i['have'] = not i['have']


@action('goods.remove')
def _(st, x, env):
    remove(st['goods']['items'], x.get('id'), 'Item não encontrado.')


@action('goods.order')
def _(st, x, env):
    g = st['goods']
    if not st['project']['approvedAt']:
        fail('Aprove o projeto antes de comprar.')
    if g['orderedAt']:
        fail('A compra já foi registrada.')
    if not g['items']:
        fail('Adicione os materiais antes.')
    if all(i['have'] for i in g['items']):
        g.update(orderedAt=env['today'], receivedAt=env['today'], receivedBy=env.get('by') or '')
        log(st, env, 'Equipamentos separados do nosso estoque', True)
        notify(st, env, 'materiais_entregues', {})
        return
    eta = day(x.get('eta'), 'prevista de chegada')
    if eta < env['today']:
        fail('A previsão não pode ser no passado.')
    amount = N(x.get('amount'), 'valor', 1e9)
    g.update(orderedAt=env['today'], eta=eta, supplier=S(x.get('supplier'), 120), amount=amount)
    log(st, env, 'Equipamentos comprados, chegada prevista para ' + br(eta), True)
    notify(st, env, 'materiais_comprados', {'due': eta})


@action('goods.ship')
def _(st, x, env):
    g = st['goods']
    if not g['orderedAt'] or g['receivedAt']:
        fail('Não há compra a caminho.')
    eta = day(x['eta'], 'prevista') if x.get('eta') else g['eta']
    g.update(shippedAt=env['today'], carrier=S(x.get('carrier'), 80), tracking=S(x.get('tracking'), 80), eta=eta)
    log(st, env, 'Equipamentos a caminho', True)
    notify(st, env, 'entrega_a_caminho', {'due': eta})


@action('goods.receive')
def _(st, x, env):
    g = st['goods']
    if not g['orderedAt']:
        fail('Registre a compra antes.')
    if g['receivedAt'] and not g['issue']:
        fail('O material já foi recebido.')
    issue = S(x.get('issue'), 300)
    g['issue'] = issue
    if not g['receivedAt'] or not issue:
        g.update(receivedAt=env['today'], receivedBy=S(x.get('by'), 100) or env.get('by') or '')
    if issue:
        log(st, env, 'Problema na entrega: ' + issue, False)
    else:
        log(st, env, 'Equipamentos recebidos e conferidos', True)
        notify(st, env, 'materiais_entregues', {})


@action('work.schedule')
def _(st, x, env):
    w = st['work']
    if w['finishedAt']:
        fail('A instalação já foi concluída.')
    if not st['project']['approvedAt']:
        fail('Aprove o projeto antes de marcar a instalação.')
    again, d = bool(w['date']), day(x.get('date'), 'da instalação')
    if d < env['today']:
        fail('Escolha uma data a partir de hoje.')
    n = N(x.get('days') or 1, 'dias', 60)
    if not isinstance(n, int) or n < 1:
        fail('Informe quantos dias.')
    w.update(date=d, days=n, team=S(x.get('team'), 100), confirmed=False, ask='', route='', startedAt='')
    st['sent'].pop('instalacao_lembrete', None)
    log(st, env, ('Instalação remarcada para ' if again else 'Instalação marcada para ') + br(d), True)
    notify(st, env, 'instalacao_agendada', {'date': d, 'days': n})


@action('work.route')
def _(st, x, env):
    w = st['work']
    if not w['date'] or w['finishedAt']:
        fail('Marque a instalação antes.')
    if not done(st)['materiais']:
        fail('Confira o recebimento do material antes.')
    if not st['grid']['approvedAt']:
        fail('Aguarde o parecer aprovado da concessionária antes de iniciar a instalação.')
    if w['route'] == env['today']:
        fail('O cliente já foi avisado.')
    w['route'] = env['today']
    log(st, env, 'Equipe a caminho', True)
    notify(st, env, 'a_caminho', {})


@action('work.start')
def _(st, x, env):
    w = st['work']
    if not w['date']:
        fail('Marque a instalação antes.')
    if w['startedAt'] or w['finishedAt']:
        fail('A instalação já começou.')
    if not st['project']['approvedAt']:
        fail('Aprove o projeto antes.')
    if not done(st)['materiais']:
        fail('Confira o recebimento do material antes.')
    if not st['grid']['approvedAt']:
        fail('Aguarde o parecer aprovado da concessionária antes de iniciar a instalação.')
    w['startedAt'] = env['today']
    log(st, env, 'Instalação começou', True)


@action('work.check')
def _(st, x, env):
    w = st['work']
    if w['finishedAt']:
        fail('A instalação já foi concluída.')
    if not w['startedAt']:
        fail('Toque em Começar antes de marcar os itens.')
    if not any(q['id'] == x.get('id') for q in FLOW['installChecks']):
        fail('Item desconhecido.')
    w['checks'] = [q for q in w['checks'] if q != x['id']] if x['id'] in w['checks'] else w['checks'] + [x['id']]


@action('work.save')
def _(st, x, env):
    w = st['work']
    if w['finishedAt']:
        fail('A instalação já foi concluída.')
    if 'serial' in x:
        w['serial'] = S(x['serial'], 300)
    if 'groundOhm' in x:
        w['groundOhm'] = N(x['groundOhm'], 'aterramento')
    if 'testKw' in x:
        w['testKw'] = N(x['testKw'], 'potência no teste')


@action('work.finish')
def _(st, x, env):
    w = st['work']
    if w['finishedAt']:
        fail('A instalação já foi concluída.')
    if not w['startedAt']:
        fail('Comece a instalação antes.')
    miss = work_missing(st, env)
    if miss:
        fail('Falta: ' + ', '.join(miss) + '.')
    sig = x.get('signature') or ''
    if sig and (not isinstance(sig, str) or len(sig) > 120000 or not re.fullmatch(r'data:image/png;base64,[A-Za-z0-9+/=]+', sig)):
        fail('Assinatura inválida.')
    if sig and not S(x.get('signedBy'), 100):
        fail('Informe o nome de quem assinou.')
    w.update(signature=sig, signedBy=S(x.get('signedBy'), 100), finishedAt=env['today'])
    log(st, env, 'Instalação concluída', True)
    notify(st, env, 'instalacao_concluida', {})


@action('work.reopen')
def _(st, x, env):
    if not st['work']['finishedAt']:
        fail('A instalação ainda está aberta.')
    if st['grid']['inspectedAt']:
        fail('A vistoria já foi aprovada.')
    st['work']['finishedAt'] = ''
    st['grid'].update(askedAt='', askDue='')
    st['grid'].pop('inspectionDate', None)
    st['grid'].pop('inspectionProtocol', None)
    log(st, env, 'Instalação reaberta', False)


@action('diary.add')
def _(st, x, env):
    known = {z['id'] for z in env.get('files') or []}
    text = S(x.get('text'), 600)
    files = [q for q in (S(q, 60) for q in (x.get('files') if isinstance(x.get('files'), list) else [])) if q in known][:10]
    if not text and not files:
        fail('Escreva algo ou envie uma foto.')
    if len(st['diary']) >= 200:
        fail('Limite do diário atingido.')
    st['diary'].append({'id': new_id(st), 'day': env['today'], 'by': env.get('by') or '', 'text': text, 'files': files, 'client': bool(x.get('client'))})
    if x.get('client'):
        log(st, env, text or 'Fotos novas da obra', True)
        notify(st, env, 'diario', {'text': text})


@action('diary.remove')
def _(st, x, env):
    remove(st['diary'], x.get('id'), 'Registro não encontrado.')


@action('ask.add')
def _(st, x, env):
    open_ask(st, env, field(S(x.get('text'), 200)), 'arquivo' if x.get('kind') == 'arquivo' else 'ok')


@action('ask.done')
@action('ask.done', CLIENT)
def _(st, x, env):
    a = by_id(st['asks'], x.get('id'), 'Item não encontrado.')
    if a['doneAt']:
        fail('Este item já foi resolvido.')
    a.update(doneAt=env['today'], note=S(x.get('note'), 400))
    settled(st, a['text'])
    fx = next((q for q in st['visit']['fixes'] if q['text'] == a['text'] and q['who'] == 'cliente'), None)
    if fx:
        fx['done'] = True
    log(st, env, ('Cliente resolveu: ' if env.get('who') == 'client' else 'Resolvido: ') + a['text'], True)


@action('ask.remove')
def _(st, x, env):
    a = by_id(st['asks'], x.get('id'), 'Item não encontrado.')
    settled(st, a['text'])
    remove(st['asks'], a['id'], 'Item não encontrado.')


@action('answer')
def _(st, x, env):
    q = by_id(st['questions'], x.get('id'), 'Dúvida não encontrada.')
    q['answer'] = field(S(x.get('text'), 600))
    notify(st, env, 'resposta', {'text': q['answer']})
    st['lastNews'] = env['today']


@action('hold')
def _(st, x, env):
    if st['phase'] == 'ligada':
        fail('A obra já foi concluída.')
    st['hold'] = field(S(x.get('reason'), 200))
    log(st, env, 'Obra parada: ' + st['hold'], False)


@action('resume')
def _(st, x, env):
    if not st['hold']:
        fail('A obra não está parada.')
    st['hold'] = ''
    log(st, env, 'Obra retomada', False)


@action('mute')
def _(st, x, env):
    st['mute'] = not st['mute']


@action('link.send')
def _(st, x, env):
    """Manda o link da obra: na fila do WhatsApp oficial, ou já enviado quando sai pelo WhatsApp de quem clicou."""
    if not env['info'].get('phone'):
        fail('Cadastre o WhatsApp do cliente antes.')
    retire(st, 'O link foi enviado de novo', lambda q: q['key'] == 'inicio')
    mute, st['mute'] = st['mute'], False
    notify(st, {**env, 'settings': {**env['settings'], 'msgs': {'inicio': {**env['settings']['msgs']['inicio'], 'on': True}}}}, 'inicio', {})
    st['mute'] = mute
    if x.get('manual'):
        st['messages'][-1].update(status='enviada', sentAt=env['now'])
    log(st, env, 'Link da obra enviado ao cliente', False)


@action('message.sent')
def _(st, x, env):
    by_id(st['messages'], x.get('id'), 'Mensagem não encontrada.').update(status='enviada', sentAt=env['now'], why='')


@action('message.drop')
def _(st, x, env):
    m = by_id(st['messages'], x.get('id'), 'Mensagem não encontrada.')
    if m['status'] != 'enviada':
        m.update(status='desligada', why='Descartada')


@action('visit.confirm', CLIENT)
def _(st, x, env):
    if done(st)['visita'] or not st['visit']['date']:
        fail('Não há visita marcada.')
    st['visit'].update(confirmed=True, ask='')
    log(st, env, 'Você confirmou a visita técnica', True)


@action('visit.other', CLIENT)
def _(st, x, env):
    if done(st)['visita'] or not st['visit']['date']:
        fail('Não há visita marcada.')
    st['visit'].update(ask=field(S(x.get('text'), 200)), confirmed=False)
    log(st, env, 'Cliente pediu outro horário para a visita: ' + st['visit']['ask'], False)


@action('work.confirm', CLIENT)
def _(st, x, env):
    if st['work']['startedAt'] or not st['work']['date']:
        fail('Não há instalação marcada.')
    st['work'].update(confirmed=True, ask='')
    log(st, env, 'Você confirmou a instalação', True)


@action('work.other', CLIENT)
def _(st, x, env):
    if st['work']['startedAt'] or not st['work']['date']:
        fail('Não há instalação marcada.')
    st['work'].update(ask=field(S(x.get('text'), 200)), confirmed=False)
    log(st, env, 'Cliente pediu outra data para a instalação: ' + st['work']['ask'], False)


@action('question', CLIENT)
def _(st, x, env):
    if sum(not q['answer'] for q in st['questions']) >= 5:
        fail('Já recebemos suas dúvidas e vamos responder em breve.')
    if len(st['questions']) >= 60:
        fail('Fale com a gente pelo WhatsApp.')
    st['questions'].append({'id': new_id(st), 'day': env['today'], 'text': field(S(x.get('text'), 600)), 'answer': ''})
    log(st, env, 'Cliente enviou uma dúvida', False)


@action('rate', CLIENT)
def _(st, x, env):
    if st['phase'] != 'ligada':
        fail('A avaliação abre quando a usina for ligada.')
    n = _int(x.get('stars'))
    if n is None or not 1 <= n <= 5:
        fail('Escolha de 1 a 5 estrelas.')
    st['rating'] = {'stars': n, 'text': S(x.get('text'), 600), 'day': env['today']}
    log(st, env, 'Cliente avaliou a obra: ' + str(n) + ' de 5', False)


FIELD = ('visit.route', 'visit.save', 'visit.fix', 'visit.fixDone', 'visit.fixRemove', 'visit.finish', 'work.route', 'work.start', 'work.check', 'work.save', 'work.finish', 'diary.add', 'goods.receive')


def manual(x):
    """Obra criada na mão, sem venda no comercial: visita antes de fechar, cliente antigo, obra que já estava em andamento."""
    x = _obj(x)
    t = re.sub(r'\D', '', S(x.get('phone'), 30)).lstrip('0')
    if t and not 10 <= len(t) <= 15:
        fail('Confira o WhatsApp: falta o DDD ou algum número.')
    name = S(x.get('name'), 120)
    if not name:
        fail('Informe o nome do cliente.')
    count = x.get('inverterCount')
    if count is not None and (type(count) is not int or not 1 <= count <= 2000):
        fail('Confira a quantidade de inversores.')
    return {**({'inverterCount': count} if count else {}), 'name': name, 'phone': '55' + t if len(t) in (10, 11) else t, 'email': S(x.get('email'), 120), 'address': S(x.get('address'), 200) or S(x.get('city'), 80), 'city': S(x.get('city'), 80), 'kwp': N(x.get('kwp'), 'potência') or 0,
            'panels': N(x.get('panels'), 'módulos') or '', 'module': S(x.get('module'), 120), 'inverter': S(x.get('inverter'), 120), 'phases': '', 'utility': S(x.get('utility'), 80), 'uc': S(x.get('uc'), 40),
            'installation': '', 'holder': '', 'beneficiaries': 0, 'units': [], 'leadId': S(x.get('leadId'), 60)}


def kit(i):
    out = [{'name': 'Módulo ' + (i.get('module') or 'solar'), 'qty': i['panels']}] if i.get('panels') else []
    return out + ([{'name': i['inverter'] if 'inversor' in i['inverter'].lower() else 'Inversor ' + i['inverter'], 'qty': i.get('inverterCount', 1)}] if i.get('inverter') else [])


def begin(env, start):
    if start not in ('visita', 'projeto', 'parecer', 'instalacao'):
        fail('Escolha por onde a obra começa.')
    st, today = create({**env, 'info': {**env['info'], 'materials': kit(env['info'])}}), env['today']
    st['before'] = []
    if start != 'visita':
        st['visit'].update(status='dispensada', doneAt=today, result='Feita antes de entrar aqui')
        st['before'].append('visita')
        start_project(st, env)
    if start in ('parecer', 'instalacao'):
        st['project']['approvedAt'] = today
        st['before'].append('projeto')
    if start == 'instalacao':
        st['grid'].update(sentAt=today, approvedAt=today)
        st['goods'].update(orderedAt=today, receivedAt=today)
        st['before'] += ['parecer', 'materiais']
    return move(st, env)


def act(st, name, data, env):
    table, x = CLIENT if env.get('who') == 'client' else TEAM, _obj(data)
    if name not in table:
        fail('Ação não disponível.')
    if env.get('role') == 'technician' and name not in FIELD:
        fail('Ação exclusiva da gestão.')
    if env.get('role') == 'technician' and name == 'visit.finish' and x.get('force'):
        fail('Só a gestão fecha a visita com itens faltando.')
    if st['hold'] and env.get('who') != 'client' and re.match(r'(visit|project|grid|goods|work)\.', name):
        fail('A obra está parada. Retome a obra para continuar.')
    table[name](st, x, env)
    return move(st, env)


def move(st, env):
    p = phase_of(st)
    if p != st['phase']:
        st.update(phase=p, since=env['today'])
    if p != 'ligada':
        st['doneAt'] = ''
    return st


def tick(st, env):
    """Lembretes e notícia de obra sem mudança. Devolve quantas mensagens criou."""
    n, today, d = 0, env['today'], done(st)
    tomorrow = add_days(today, 1)
    if st['hold']:
        return n
    if not d['visita'] and st['visit']['date'] == tomorrow and not st['sent'].get('visita_lembrete'):
        st['sent']['visita_lembrete'] = today
        notify(st, env, 'visita_lembrete', {'date': tomorrow, 'time': st['visit']['time']})
        n += 1
    if not d['instalacao'] and st['work']['date'] == tomorrow and not st['work']['startedAt'] and not st['sent'].get('instalacao_lembrete'):
        st['sent']['instalacao_lembrete'] = today
        notify(st, env, 'instalacao_lembrete', {'date': tomorrow})
        n += 1
    for a in st['asks']:
        if not a['doneAt'] and a['reminded'] < 3 and diff(a['day'], today) >= (a['reminded'] + 1) * 3:
            a['reminded'] += 1
            notify(st, env, 'pendencia_lembrete', {'text': a['text']})
            n += 1
    q = env['settings']['quietDays']
    if st['phase'] != 'ligada' and q > 0 and diff(st['lastNews'], today) >= q:
        st['lastNews'] = today
        c = client(st, env)
        stage = next(p['client'] for p in FLOW['phases'] if p['id'] == st['phase'])
        notify(st, env, 'sem_novidade', {'stage': stage, 'text': 'Previsão: ' + br(c['when']) + '.' if c['when'] else c['text']})
        n += 1
    return n


def adopt(st, env, old):
    """Obra anterior a esta versão: aproveita o que estava nos cadastros antigos."""
    def rec(k):
        return old.get(k) or {}

    def ok(k, *names):
        return rec(k).get('status') in names
    e, h, i, today = rec('engineering'), rec('homologations'), rec('installations'), env['today']
    p, g, gr, w = st['project'], st['goods'], st['grid'], st['work']
    if e.get('technicalOwner'):
        p['owner'] = S(e['technicalOwner'], 100)
    if is_day(e.get('deadline')):
        p['due'] = e['deadline']
    if e.get('art'):
        p['art']['number'] = S(e['art'], 40)
    for k, n in (('strings', 300), ('protections', 300), ('notes', 1500)):
        if e.get(k):
            p[k] = S(e[k], n)
    if h.get('utility') or e.get('utility'):
        gr['utility'] = S(h.get('utility') or e.get('utility'), 80)
    working, ready = ok('engineering', 'Em elaboração', 'Em análise', 'Aprovado', 'Concluído'), ok('engineering', 'Aprovado', 'Concluído')
    if working:
        st['visit'].update(status='dispensada', doneAt=today, result='Feita antes desta versão')
        p['startedAt'] = today
    if ready:
        p['approvedAt'] = today
    if ready and h.get('protocol') and is_day(h.get('submitted')):
        gr.update(protocol=S(h['protocol'], 60), sentAt=h['submitted'], due=add_days(h['submitted'], env['settings']['days']['parecer']))
        gr['rounds'] = [{'n': 1, 'protocol': gr['protocol'], 'sentAt': h['submitted'], 'reason': '', 'note': '', 'rejectedAt': ''}]
        if is_day(h.get('approved')):
            gr['approvedAt'] = h['approved']
    if ready and old.get('received'):
        g.update(orderedAt=today, receivedAt=today)
    if ready and is_day(i.get('start')) and not ok('installations', 'Cancelada'):
        w.update(date=i['start'], team=S(i.get('owner'), 100))
    if ok('installations', 'Concluída', 'Concluído') and ready:
        g.update(orderedAt=g['orderedAt'] or today, receivedAt=g['receivedAt'] or today)
        w.update(startedAt=i['start'] if is_day(i.get('start')) else today, finishedAt=today)
        if gr['approvedAt'] and is_day(h.get('inspection')):
            gr.update(askedAt=h['inspection'], askDue=h['inspection'], inspectedAt=h['inspection'])
            if is_day(h.get('meterChange')):
                gr['meterAt'] = st['doneAt'] = h['meterChange']
    st.update(phase=phase_of(st), since=today, messages=[] if working else st['messages'][:1])
    return st
