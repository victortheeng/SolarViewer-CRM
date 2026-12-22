"""Produtividade e pós-venda V820: tarefas que nascem sozinhas, metas que se calculam, leitura das usinas e chamados.

As telas fazem a conta com static/pos-core.js. Aqui ficam o banco, as permissões, a leitura dos portais e a rotina que roda com o CRM fechado.
Usinas, tarefas, metas e manutenções continuam nos mesmos cadastros de antes (records), então nada do que existia se perde.
"""
import hashlib, json, logging, os, re, secrets, threading, uuid
from datetime import datetime, timedelta
from fastapi import BackgroundTasks, Body, Depends, HTTPException, Request
from fastapi.responses import FileResponse
from sqlalchemy import Column, DateTime, String, Text, select
import municipios_v21
import pos_core as core
import solar_portals as portals
import v21

LOG = logging.getLogger('uvicorn.error')
MANAGERS = {'owner', 'admin', 'manager'}
BOSS = {'owner', 'admin'}
ENDED = ('Concluída', 'Cancelada')
KEY = re.compile(r'^(lead|novo|proposta|agenda|obra|ordem|usina|cuidado|receber|doc|resumo):.{1,300}$', re.S)
DAY = re.compile(r'^\d{4}-\d{2}-\d{2}$')
SYNC_HOURS = 3
HISTORY = 60
LOCAL = timedelta(hours=3)


def install(app, g):
    Base, R, User, Reading = g['Base'], g['Record'], g['User'], g['PlantReading']
    ctx, utc, role, audit, Session, today = g['context'], g['utc'], g['req_role'], g['add_audit'], g['SessionLocal'], g['business_day']

    class Mark(Base):
        """O que a equipe fez com uma tarefa automática: concluiu, adiou ou passou para alguém."""
        __tablename__ = 'sv_pos_marks'
        org_id = Column(String, primary_key=True)
        key = Column(String(320), primary_key=True)
        body = Column(Text, nullable=False)
        updated = Column(DateTime, nullable=False)

    class Setting(Base):
        __tablename__ = 'sv_pos_settings'
        org_id = Column(String, primary_key=True)
        body = Column(Text, nullable=False)

    class Link(Base):
        """Conta do fabricante. A chave fica cifrada e nunca volta para a tela."""
        __tablename__ = 'sv_pos_links'
        org_id = Column(String, primary_key=True)
        portal = Column(String(20), primary_key=True)
        cred = Column(Text, nullable=False, default='')
        stations = Column(Text, nullable=False, default='[]')
        error = Column(String(300), nullable=False, default='')
        synced = Column(DateTime)

    class Sun(Base):
        __tablename__ = 'sv_pos_sun'
        place = Column(String(120), primary_key=True)
        body = Column(Text, nullable=False)

    class Share(Base):
        """Link da usina para o cliente. Só o resumo do código fica no banco; trocar o nonce derruba o link antigo."""
        __tablename__ = 'sv_pos_shares'
        plant_id = Column(String, primary_key=True)
        org_id = Column(String, nullable=False, index=True)
        nonce = Column(String(40), nullable=False)
        digest = Column(String(64), nullable=False, unique=True)
    Base.metadata.create_all(g['engine'])

    # ---------- leitura ----------
    def cfg_of(d, oid):
        row = d.get(Setting, oid)
        return core.settings(json.loads(row.body) if row else None)

    def pack(r):
        # Hora do Brasil: depois das 21h o dia em UTC já é o de amanhã e a conta de dias sairia errada.
        return {'id': r.id, 'created': (r.created - LOCAL).isoformat(), 'updated': (r.updated - LOCAL).isoformat(), **json.loads(r.body)}

    def records(d, oid, kind, limit=2000):
        return [pack(r) for r in d.scalars(select(R).where(R.org_id == oid, R.kind == kind).order_by(R.updated.desc()).limit(limit))]

    def on(d, u, route):
        return g['module_enabled'](d, u.org_id, route)

    def by_id(d, oid, kind, ids):
        out, ids = {}, sorted({x for x in ids if x})
        for i in range(0, len(ids), 400):
            out.update({r.id: pack(r) for r in d.scalars(select(R).where(R.org_id == oid, R.kind == kind, R.id.in_(ids[i:i + 400])))})
        return out

    def place(city, uf=''):
        """'Olinda - PE' ou 'Olinda/PE' também serve."""
        m = re.match(r'^\s*(.+?)\s*[-/,]\s*([A-Za-z]{2})\s*$', str(city or ''))
        return (m.group(1), m.group(2).upper()) if m else (str(city or '').strip(), str(uf or '').strip().upper())

    def works(d, oid):
        """O que a engenharia já sabe da casa: telhado, módulos e as dúvidas que o cliente mandou pelo link."""
        t = Base.metadata.tables.get('sv_eng_obras')
        if t is None:
            return []
        out = []
        for i, raw in d.execute(select(t.c.id, t.c.body).where(t.c.org_id == oid)):
            st = json.loads(raw)
            out.append({'id': i, 'plant': (st.get('records') or {}).get('plants', ''), 'info': (st.get('manual') or {}), 'roof': ((st.get('visit') or {}).get('fields') or {}).get('roof', ''),
                        'done': st.get('doneAt') or '', 'questions': [q for q in st.get('questions') or [] if not q.get('answer')] if st.get('doneAt') else []})
        return out

    def plant_list(d, oid, days=90, obras=None):
        rows = [p for p in records(d, oid, 'plants') if p.get('status') not in ('Cancelada', 'Inativa')]
        leads = by_id(d, oid, 'leads', [p.get('leadId') for p in rows])
        props = by_id(d, oid, 'proposals', [p.get('proposalId') for p in rows])
        obras = works(d, oid) if obras is None else obras
        of = {**{o['id']: o for o in obras}, **{o['plant']: o for o in obras if o['plant']}}
        floor, reads = core.add_days(today(), -days), {}
        if rows:
            for i, day, k, s in d.execute(select(Reading.plant_id, Reading.day, Reading.generated_kwh, Reading.source).where(Reading.org_id == oid, Reading.day >= floor).order_by(Reading.day)):
                reads.setdefault(i, []).append([day, k, s])
        suns = {}
        out = []
        for p in rows:
            lead, prop, o = leads.get(p.get('leadId')) or {}, props.get(p.get('proposalId')) or {}, of.get(p['id']) or of.get(p.get('proposalId')) or of.get(p.get('obraId')) or {}
            info = o.get('info') or {}
            city, uf = place(p.get('city') or lead.get('city') or info.get('city') or p.get('location'), p.get('state') or lead.get('state'))
            key = core.norm(city) + '|' + uf
            if key not in suns:
                s = d.get(Sun, key)
                suns[key] = json.loads(s.body) if s else None
            name = re.sub(r'^Usina\s*[—-]\s*', '', str(p.get('name') or 'Usina'))
            portal = p.get('portal') or ('deye' if p.get('deyeStationId') else '')
            out.append({'id': p['id'], 'name': p.get('name') or 'Usina', 'client': p.get('client') or lead.get('name') or info.get('name') or name, 'leadId': p.get('leadId') or '', 'obra': o.get('id') or '', 'proposalId': p.get('proposalId') or '', 'obraId': p.get('obraId') or '', 'sim': bool(p.get('sim')), 'address': '' if p.get('sim') else lead.get('address') or info.get('address') or p.get('location') or '',
                        'phone': p.get('phone') or lead.get('phone') or info.get('phone') or '', 'city': city, 'uf': uf,
                        'kwp': core.num(p.get('kwp')) or core.num(prop.get('kwp')), 'panels': int(core.num(p.get('panels')) or core.num(prop.get('panels')) or core.num(info.get('panels'))),
                        'roof': p.get('roof') or o.get('roof') or prop.get('roof') or '', 'inverter': p.get('inverter') or prop.get('inverter') or '', 'installedAt': str(p.get('installedAt') or '')[:10], 'targetKwh': core.num(p.get('targetKwh')),
                        'portal': portal, 'stationId': str(p.get('stationId') or p.get('deyeStationId') or ''), 'online': p.get('online'), 'readAt': p.get('readAt') or '', 'sun': suns[key], 'days': reads.get(p['id'], [])})
        return out

    def questions(obras, plants):
        seen = {p['id']: p for p in plants}
        return [{'id': o['id'] + ':' + str(q['id']), 'obra': o['id'], 'qid': q['id'], 'text': q.get('text') or '', 'at': q.get('day') or '', 'plantId': o['plant'] if o['plant'] in seen else next((p['id'] for p in plants if p['obra'] == o['id']), ''),
                 'name': (seen.get(o['plant']) or next((p for p in plants if p['obra'] == o['id']), {})).get('client') or o['info'].get('name') or '', 'phone': o['info'].get('phone') or ''} for o in obras for q in o['questions']]

    def reconcile(d, oid):
        """Ordem de serviço concluída fecha o chamado; ordem cancelada devolve o chamado para a fila."""
        care = [r for r in d.scalars(select(R).where(R.org_id == oid, R.kind == 'maintenance'))]
        want = {r.id: x for r in care if (x := json.loads(r.body)).get('orderId') and x.get('status') not in ENDED}
        orders = by_id(d, oid, 'workorders', [x['orderId'] for x in want.values()])
        n = 0
        for r in care:
            x = want.get(r.id)
            o = orders.get(x['orderId']) if x else None
            if not x or (o and o.get('status') not in ENDED):
                continue
            if o and o['status'] == 'Concluída':
                x.update(status='Concluída', doneAt=o['updated'][:10], result=str(o.get('result') or x.get('result') or '')[:2000])
            else:
                x.update(orderId='', due='', status='Pendente')
            r.body, r.updated, n = json.dumps(x, ensure_ascii=False), utc(), n + 1
        return n

    def care_list(d, oid):
        return [{k: m.get(k, '') for k in ('id', 'created', 'updated', 'name', 'plantId', 'leadId', 'type', 'status', 'due', 'owner', 'price', 'notes', 'origin', 'found', 'orderId', 'doneAt', 'result')} | {'steps': m.get('steps') or []} for m in records(d, oid, 'maintenance')]

    def order_list(d, oid):
        return [{k: o.get(k, '') for k in ('id', 'name', 'type', 'status', 'technician', 'scheduled', 'address', 'leadId', 'proposalId')} for o in records(d, oid, 'workorders', 1000)]

    def team(d, oid):
        return [{'name': x.name, 'role': x.role} for x in d.scalars(select(User).where(User.org_id == oid, User.active == 'true').order_by(User.name)) if x.role != 'viewer']

    def company(d, oid):
        brand = g['v16_brand'](d, oid) or {}
        org = d.get(g['Org'], oid)
        return brand.get('displayName') or brand.get('crmDisplayName') or (org.name if org else '')

    def whatsapp(d, oid):
        return bool(g['read_secret'](d, oid, 'whatsapp_token') and g['read_secret'](d, oid, 'whatsapp_phone_id'))

    def base(d, u):
        return {'today': today(), 'me': {'name': u.name, 'role': u.role}, 'company': company(d, u.org_id), 'settings': cfg_of(d, u.org_id), 'team': team(d, u.org_id), 'whatsapp': whatsapp(d, u.org_id)}

    def marks(d, oid):
        old = utc() - timedelta(days=90)
        out = {}
        for m in d.scalars(select(Mark).where(Mark.org_id == oid)):
            if m.updated < old:
                d.delete(m)
            else:
                out[m.key] = json.loads(m.body)
        return out

    # ---------- tarefas ----------
    @app.get('/api/pos/day')
    def day(c=Depends(ctx)):
        d, u, _ = c
        g['read_kind']('tasks', u)
        oid, t, mine = u.org_id, today(), {u.id, u.name, u.email}
        out = base(d, u) | {'tasks': [{k: x.get(k, '') for k in ('id', 'title', 'description', 'leadId', 'assignedTo', 'due', 'time', 'done', 'doneAt', 'priority', 'status', 'updated')} for x in records(d, oid, 'tasks', 1000)], 'marks': marks(d, oid),
                            'leads': [], 'clients': [], 'quotes': [], 'meets': [], 'orders': [], 'plants': [], 'care': [], 'questions': [], 'owed': [], 'docs': []}
        selling = u.role in MANAGERS | {'seller'}
        if selling and on(d, u, 'leads'):
            leads = records(d, oid, 'leads')
            names = {l['id']: l for l in leads}
            out['clients'] = [{k: l.get(k, '') for k in ('id', 'name', 'phone')} for l in leads]
            out['leads'] = [{k: l.get(k, '') for k in ('id', 'name', 'phone', 'owner', 'stage', 'source', 'next_contact', 'lastContactAt', 'created')} for l in leads if l.get('stage') not in ('Fechado', 'Ganho', 'Venda fechada', 'Perdido') and (l.get('next_contact') or l.get('leadBoard') in (None, '', 'active'))]
            act = Base.metadata.tables['v23_quote_activity']
            sent = {i: (when, views) for i, when, views in d.execute(select(act.c.id, act.c.delivered, act.c.views).where(act.c.org_id == oid, act.c.delivered.is_not(None), act.c.delivered >= utc() - timedelta(days=60)))}
            for p in records(d, oid, 'proposals'):
                l = names.get(p.get('leadId'))
                if p['id'] in sent and l and p.get('status') in ('Enviada', 'Pendente', 'Em negociação', 'Rascunho') and l.get('stage') not in ('Fechado', 'Ganho', 'Venda fechada', 'Perdido'):
                    out['quotes'].append({'id': p['id'], 'name': l['name'], 'phone': l.get('phone') or '', 'leadId': l['id'], 'price': core.num(p.get('price')), 'at': (sent[p['id']][0] - LOCAL).date().isoformat(), 'views': sent[p['id']][1], 'owner': l.get('owner') or ''})
        else:
            names = {}
        horizon = core.add_days(t, 14)
        for a in records(d, oid, 'appointments', 1000):
            if t <= str(a.get('date') or '')[:10] <= horizon and core.norm(a.get('status')) not in ('cancelada', 'cancelado', 'concluida', 'concluido', 'realizada', 'realizado'):
                l = names.get(a.get('leadId')) or {}
                out['meets'].append({'id': a['id'], 'name': a.get('name') or 'Compromisso', 'date': a['date'], 'time': a.get('time') or '', 'location': a.get('location') or '', 'assignedTo': a.get('assignedTo') or '', 'leadId': a.get('leadId') or '', 'client': l.get('name', ''), 'phone': l.get('phone', '')})
        if u.role in MANAGERS | {'technician'} and on(d, u, 'workorders'):
            out['orders'] = [o for o in order_list(d, oid) if u.role != 'technician' or o['technician'] in mine]
        if u.role in MANAGERS and on(d, u, 'maintenance'):
            reconcile(d, oid)
            obras = works(d, oid)
            out['plants'] = [p for p in plant_list(d, oid, 60, obras) if not p['sim']]
            out['care'], out['questions'] = care_list(d, oid), questions(obras, out['plants'])
        if u.role in BOSS and on(d, u, 'transactions'):
            clients = names or by_id(d, oid, 'leads', [])
            for x in records(d, oid, 'transactions'):
                if x.get('type') == 'Entrada' and str(x.get('due') or '')[:10] < t and x.get('due') and g_payment(x) == 'pending':
                    l = clients.get(x.get('leadId')) or {}
                    out['owed'].append({'id': x['id'], 'name': x.get('name') or 'Parcela', 'amount': core.num(x.get('amount')), 'due': str(x['due'])[:10], 'client': l.get('name', ''), 'phone': l.get('phone', '')})
        if u.role in MANAGERS | {'seller', 'administrative'} and on(d, u, 'adminops'):
            out['docs'] = [{k: n[k] for k in ('id', 'route', 'name', 'message')} for n in g['sv354_admin_notices'](c)]
        d.commit()
        return out

    def g_payment(x):
        from stability_v19 import payment_state
        return payment_state(x)

    @app.post('/api/pos/auto')
    def auto(body: dict = Body(...), c=Depends(ctx)):
        """Concluir, adiar, passar para alguém ou desfazer uma tarefa que nasceu sozinha."""
        d, u, _ = c
        g['read_kind']('tasks', u)
        if u.role == 'viewer':
            raise HTTPException(403, 'Somente leitura')
        key, action, t = str(body.get('key') or ''), str(body.get('action') or ''), today()
        if not KEY.match(key) or action not in ('done', 'snooze', 'assign', 'undo'):
            raise HTTPException(422, 'Tarefa desconhecida.')
        nxt, until = str(body.get('next') or ''), str(body.get('until') or '')
        for v in (nxt, until):
            if v and (not DAY.match(v) or not t <= v <= core.add_days(t, 400)):
                raise HTTPException(422, 'Escolha uma data de hoje em diante.')
        kind, ref = key.split(':')[0], key.split(':')[1]
        lead = None
        if kind in ('lead', 'novo') and action in ('done', 'undo'):
            lead = g['get_record'](d, u.org_id, 'leads', ref, for_update=True)
        elif kind == 'proposta' and action == 'done' and nxt:
            p = json.loads(g['get_record'](d, u.org_id, 'proposals', ref).body)
            lead = g['get_record'](d, u.org_id, 'leads', str(p.get('leadId')), for_update=True)
        row = d.get(Mark, (u.org_id, key))
        x = json.loads(row.body) if row else {}
        if action == 'undo':
            if lead and x.get('before') is not None:
                b = json.loads(lead.body)
                b.update(x['before'])
                lead.body, lead.updated = json.dumps(b, ensure_ascii=False), utc()
            if row:
                d.delete(row)
            d.commit()
            return {'ok': True}
        if lead:
            b = json.loads(lead.body)
            x['before'] = {k: b.get(k, '') for k in ('lastContactAt', 'next_contact')}
            b.update(lastContactAt=t, next_contact=nxt)
            lead.body, lead.updated = json.dumps(b, ensure_ascii=False), utc()
        if action == 'done':
            x.update(done=t, by=u.name, title=str(body.get('title') or '')[:200])
            x.pop('until', None)
        elif action == 'snooze':
            if not until or until <= t:
                raise HTTPException(422, 'Escolha um dia depois de hoje.')
            x['until'] = until
        else:
            who = str(body.get('who') or '')[:120]
            if who and who not in {p['name'] for p in team(d, u.org_id)}:
                raise HTTPException(422, 'Escolha alguém da equipe.')
            x['who'] = who
        if row:
            row.body, row.updated = json.dumps(x, ensure_ascii=False), utc()
        else:
            d.add(Mark(org_id=u.org_id, key=key, body=json.dumps(x, ensure_ascii=False), updated=utc()))
        audit(d, u, u.org_id, 'pos.auto', {'action': action, 'kind': kind})
        d.commit()
        return {'ok': True}

    # ---------- metas ----------
    @app.get('/api/pos/goals')
    def goals(c=Depends(ctx)):
        d, u, _ = c
        role(u, MANAGERS | {'seller'})
        if not on(d, u, 'goals'):
            raise HTTPException(403, 'Módulo não habilitado para esta empresa.')
        oid, out = u.org_id, base(d, u)
        if u.role in BOSS:
            d.info.pop('sv351_scope', None)  # a meta da empresa soma todo mundo
        floor = core.add_days(today(), -800)
        rows, names = records(d, oid, 'goals', 300), {x['name'] for x in out['team']}
        if u.role not in BOSS:
            seen = {u.name} | {x.name for x in d.scalars(select(User).where(User.org_id == oid, User.id.in_(g['sv351_members'](d, u))))}
            rows, names = [x for x in rows if x.get('owner') in seen], seen
        props = {p['id']: p for p in records(d, oid, 'proposals', 5000)}
        maps = g['sv_ops_handoffs'](d, oid)
        when = {r.id: (r.created - LOCAL).date().isoformat() for r in d.scalars(select(R).where(R.org_id == oid, R.kind.in_(('contracts', 'installations'))))}
        leads = records(d, oid, 'leads', 5000)
        who = {l['id']: l.get('owner') or '' for l in leads}
        sales = []
        for pid, h in maps.items():
            p, at = props.get(pid), when.get(h.get('contracts')) or when.get(h.get('installations'))
            if p and at and at >= floor and p.get('status') not in ('Cancelada', 'Recusada'):
                sales.append({'d': at, 'v': core.num(p.get('price')), 'k': core.num(p.get('kwp')), 'who': p.get('sellerName') or who.get(p.get('leadId')) or p.get('owner') or ''})
        act = Base.metadata.tables['v23_quote_activity']
        sent = [{'d': (at - LOCAL).date().isoformat(), 'who': props[i].get('sellerName') or who.get(props[i].get('leadId')) or ''} for i, at in d.execute(select(act.c.id, act.c.delivered).where(act.c.org_id == oid, act.c.delivered.is_not(None))) if i in props]
        born = [str(l.get('created_at') or l['created'])[:10] for l in leads]
        out |= {'goals': [{k: x.get(k, '') for k in ('id', 'name', 'metric', 'every', 'owner', 'target', 'achieved', 'unit', 'period', 'status', 'created')} for x in rows], 'people': sorted(names), 'sales': sales, 'sent': [x for x in sent if x['d'] >= floor],
                'leads': [{'d': b, 'who': l.get('owner') or ''} for b, l in zip(born, leads) if b >= floor],
                'plants': [{'d': str(p.get('installedAt'))[:10], 'who': ''} for p in records(d, oid, 'plants', 5000) if not p.get('sim') and p.get('installedAt') and str(p['installedAt'])[:10] >= floor] if u.role in MANAGERS else [],
                'since': min([x['d'] for x in sales] + [x['d'] for x in sent] + born, default='')}
        return out

    # ---------- usinas ----------
    def secret(x=None, raw=''):
        if not g['FERNET']:
            raise HTTPException(503, 'O servidor está sem a chave que protege as senhas. Peça para configurar APP_ENCRYPTION_KEY.')
        try:
            return json.loads(g['FERNET'].decrypt(raw.encode())) if raw else g['FERNET'].encrypt(json.dumps(x).encode()).decode()
        except Exception:
            raise HTTPException(503, 'Não consegui abrir a chave salva. Conecte o portal de novo.') from None

    def portal_list(d, u):
        rows = {x.portal: x for x in d.scalars(select(Link).where(Link.org_id == u.org_id))}
        deye = g['sv354_deye_state'](d, u) if on(d, u, 'deye') else {}
        out = []
        for k, p in portals.PORTALS.items():
            x = rows.get(k)
            if k == 'deye':
                st = [portals.station(s['id'], s.get('name'), s.get('installedCapacity'), str(s.get('connectionStatus') or '').upper() != 'OFFLINE') for s in deye.get('stations') or []]
                out.append({'id': k, 'name': p['name'], 'fields': [], 'connected': bool(deye.get('connected')), 'allowed': bool(deye.get('enabled')), 'shared': bool(deye.get('sharedAllowed')), 'stations': st, 'error': x.error if x else '', 'at': (x.synced.isoformat() + 'Z') if x and x.synced else deye.get('syncedAt') or ''})
            else:
                out.append({'id': k, 'name': p['name'], 'fields': p['fields'], 'connected': bool(x and x.cred), 'allowed': True, 'stations': json.loads(x.stations) if x else [], 'error': x.error if x else '', 'at': x.synced.isoformat() + 'Z' if x and x.synced else ''})
        return out

    def plants_view(d, u):
        obras = works(d, u.org_id)
        rows = plant_list(d, u.org_id, 90, obras)
        links = portal_list(d, u) if u.role in MANAGERS else []
        used = {(p['portal'], p['stationId']) for p in rows if p['portal']}
        loose = [{'portal': l['id'], **s} for l in links for s in l['stations'] if (l['id'], s['id']) not in used]
        return base(d, u) | {'plants': rows, 'coming': coming(d, u.org_id, obras) if u.role in MANAGERS else [], 'care': care_list(d, u.org_id), 'orders': order_list(d, u.org_id), 'questions': questions(obras, rows), 'portals': [{**l, 'stations': len(l['stations'])} for l in links], 'loose': loose,
                             'marks': {k: v for k, v in marks(d, u.org_id).items() if k.startswith('resumo:')}}

    @app.get('/api/pos/plants')
    def plants(c=Depends(ctx)):
        d, u, _ = c
        role(u, MANAGERS | {'technician', 'viewer'})
        g['read_kind']('plants', u)
        reconcile(d, u.org_id)
        out = plants_view(d, u)
        d.commit()
        return out

    def client_systems(d, oid, obras=None):
        """Cada cliente do CRM com a usina montada a partir do cadastro, da proposta e da obra. Nada é gravado aqui."""
        obras = works(d, oid) if obras is None else obras
        allowed = lambda k: g['module_enabled'](d, oid, k)
        by_obra = {o['id']: o for o in obras}
        taken = [p for p in records(d, oid, 'plants', 5000) if not p.get('sim') and p.get('status') not in ('Cancelada', 'Inativa')]
        used = ({p.get('proposalId') for p in taken} | {p.get('obraId') for p in taken}) - {None, ''}
        owners = {p.get('leadId') for p in taken} - {None, ''}
        quotes = {}
        if allowed('proposals'):
            for p in records(d, oid, 'proposals', 5000):
                if p.get('leadId') and not p.get('externalService') and core.num(p.get('kwp')) > 0 and p.get('status') not in ('Perdida', 'Cancelada', 'Recusada', 'Expirada'):
                    quotes.setdefault(p['leadId'], []).append(p)

        def system(q, o, status):
            q, o = q or {}, o or {}
            info = o.get('info') or {}
            return {'proposalId': q.get('id') or '', 'obraId': '' if q.get('id') else o.get('id') or '', 'status': status, 'stage': 'obra' if o else 'proposta' if q.get('id') else '',
                    'has': bool(o.get('plant')) or (q.get('id') or o.get('id')) in used, 'kwp': core.num(q.get('kwp')) or core.num(info.get('kwp')), 'panels': int(core.num(q.get('panels')) or core.num(info.get('panels'))),
                    'inverter': str(q.get('inverter') or info.get('inverter') or '')[:120], 'roof': str(o.get('roof') or q.get('roof') or ''), 'installedAt': str(o.get('done') or '')[:10]}
        out = []
        for l in records(d, oid, 'leads', 5000) if allowed('leads') else []:
            city, uf = place(l.get('city'), l.get('state'))
            mine = sorted(quotes.get(l['id'], []), key=lambda q: 0 if q['id'] in by_obra else {'Vendida': 0, 'Aprovada': 1}.get(q.get('status'), 2))
            ids = {q['id'] for q in mine}
            systems = [system(q, by_obra.get(q['id']), 'Em obra' if q['id'] in by_obra else str(q.get('status') or 'Proposta')) for q in mine]
            systems += [system(None, o, 'Em obra') for o in obras if (o['info'] or {}).get('leadId') == l['id'] and o['id'] not in ids]
            if not systems and core.num(l.get('kwp')):
                systems = [system({'kwp': l.get('kwp')}, None, 'Cadastro')]
            out.append({'leadId': l['id'], 'name': str(l.get('name') or ''), 'phone': str(l.get('phone') or ''), 'city': city, 'uf': uf, 'has': l['id'] in owners or any(x['has'] for x in systems),
                        'lost': l.get('stage') == 'Perdido', 'systems': systems})
        known = {x['leadId'] for x in out}
        for o in obras:
            info = o['info'] or {}
            if info.get('name') and info.get('leadId') not in known:
                city, uf = place(info.get('city'), info.get('state'))
                x = system(None, o, 'Em obra')
                out.append({'leadId': '', 'name': str(info['name']), 'phone': str(info.get('phone') or ''), 'city': city, 'uf': uf, 'has': x['has'], 'lost': False, 'systems': [x]})
        out.sort(key=lambda x: (x['has'], x['lost'], not x['systems']))
        return out

    def coming(d, oid, obras=None):
        """Usinas que ainda não existem mas já estão a caminho. Aparecem sozinhas no monitoramento, da proposta até a obra terminar."""
        out, suns = [], {}
        for c in client_systems(d, oid, obras):
            rows = [x for x in c['systems'] if x['stage'] == 'obra' and not x['has']]
            if not rows and not c['has'] and not c['lost']:
                rows = [x for x in c['systems'] if x['stage'] == 'proposta'][:1]
            for x in rows:
                if x['kwp'] <= 0:
                    continue
                key = core.norm(c['city']) + '|' + c['uf']
                if key not in suns:
                    s = d.get(Sun, key)
                    suns[key] = json.loads(s.body) if s else None
                src = x['proposalId'] or x['obraId']
                out.append({**x, 'id': 'vem-' + src, 'source': src, 'name': 'Usina — ' + c['name'], 'client': c['name'], 'leadId': c['leadId'], 'phone': c['phone'], 'city': c['city'], 'uf': c['uf'], 'obra': src if x['stage'] == 'obra' else '',
                            'sim': False, 'address': '', 'targetKwh': 0, 'portal': '', 'stationId': '', 'online': None, 'readAt': '', 'sun': suns[key], 'days': []})
        return out

    @app.get('/api/pos/plants/clients')
    def plant_clients(c=Depends(ctx)):
        d, u, _ = c
        role(u, MANAGERS)
        return {'clients': client_systems(d, u.org_id)}

    # ---------- link da usina para o cliente ----------
    def share_path(d, row):
        return '/usina#' + g['sv_link_token'](d, 'usina:' + row.plant_id, row.nonce)

    def one_share(d, u, pid):
        role(u, MANAGERS)
        if pid.startswith('vem-'):
            if not any(x['id'] == pid for x in coming(d, u.org_id)):
                raise HTTPException(404, 'Esta usina não está mais nessa etapa. Atualize a página.')
            return d.get(Share, pid), pid
        x = json.loads(g['get_record'](d, u.org_id, 'plants', pid).body)
        # o link mandado na proposta ou na obra é o mesmo que vale depois da usina ligada
        for key in (pid, 'vem-' + str(x.get('proposalId') or x.get('obraId') or '-')):
            row = d.get(Share, key)
            if row and row.org_id == u.org_id:
                return row, pid
        return None, pid

    @app.post('/api/pos/plants/{pid}/share')
    def share(pid: str, c=Depends(ctx)):
        d, u, _ = c
        row, pid = one_share(d, u, pid)
        if not row:
            nonce = secrets.token_hex(12)
            row = Share(plant_id=pid, org_id=u.org_id, nonce=nonce, digest=hashlib.sha256(g['sv_link_token'](d, 'usina:' + pid, nonce).encode()).hexdigest())
            d.add(row)
            audit(d, u, u.org_id, 'pos.share', {'plantId': pid})
        path = share_path(d, row)
        d.commit()
        return {'path': path}

    @app.delete('/api/pos/plants/{pid}/share')
    def unshare(pid: str, c=Depends(ctx)):
        d, u, _ = c
        row, pid = one_share(d, u, pid)
        if row:
            d.delete(row)
            audit(d, u, u.org_id, 'pos.unshare', {'plantId': pid})
            d.commit()
        return {'ok': True}

    @app.get('/usina')
    def share_page():
        return FileResponse(g['ROOT'] / 'static' / 'usina.html', headers={'Cache-Control': 'no-store', 'Referrer-Policy': 'no-referrer'})

    @app.get('/api/usina')
    def share_view(req: Request, d=Depends(g['db'])):
        """O que o cliente vê sem login. Vai só o necessário: sem telefone, endereço, preço ou nome completo."""
        t = req.headers.get('x-usina-token', '')
        row = d.scalar(select(Share).where(Share.digest == hashlib.sha256(t.encode()).hexdigest())) if 30 <= len(t) <= 80 else None
        p = None
        if row and g['paid_access'](d, row.org_id) and g['module_enabled'](d, row.org_id, 'plants'):
            rows, src = plant_list(d, row.org_id, 40), row.plant_id[4:] if row.plant_id.startswith('vem-') else ''
            p = next((x for x in rows if x['id'] == row.plant_id or src and src in (x['proposalId'], x['obraId'], x['obra'])), None) or next((x for x in coming(d, row.org_id) if x['id'] == row.plant_id), None)
        if not p:
            raise HTTPException(401, 'Este link não está mais ativo. Peça um novo para a empresa.')
        brand = g['v16_brand'](d, row.org_id) or {}
        return {'today': today(), 'company': company(d, row.org_id), 'color': brand.get('color') or '', 'logo': brand.get('logo') or '', 'tariff': cfg_of(d, row.org_id)['tariff'],
                'plant': {'client': (str(p['client']).split() or ['Cliente'])[0], **{k: p[k] for k in ('city', 'uf', 'kwp', 'panels', 'roof', 'inverter', 'installedAt', 'targetKwh', 'sun', 'sim')}, 'stage': p.get('stage') or '', 'days': [x[:2] for x in p['days']]}}

    def watch(d, oid):
        """Cria e encerra os avisos do sino a partir da saúde de cada usina."""
        cfg, t, rows = cfg_of(d, oid), today(), [p for p in plant_list(d, oid, 60) if not p['sim']]
        near, open_ = core.neighbors(rows, t), {}
        for r in d.scalars(select(R).where(R.org_id == oid, R.kind == 'alerts')):
            x = json.loads(r.body)
            if x.get('auto') and x.get('status') == 'Aberto':
                open_[x.get('plantId')] = (r, x)
        names = {'stop': ('Usina parada', 'Crítica'), 'low': ('Geração baixa', 'Alta'), 'mute': ('Usina sem sinal', 'Média'), 'dirty': ('Usina perdendo rendimento', 'Média')}
        for p in rows:
            h, had = core.health(p, t, cfg, near(p)), open_.get(p['id'])
            if h['id'] in names:
                title, level = names[h['id']]
                data = {'name': f"{title}: {p['client']}"[:200], 'plantId': p['id'], 'status': 'Aberto', 'severity': level, 'description': f"Desde {h['since'][8:10]}/{h['since'][5:7]}. Abra o monitoramento para ver o que fazer.", 'date': h['since'], 'auto': h['id']}
                if not had:
                    d.add(R(org_id=oid, kind='alerts', body=json.dumps(data, ensure_ascii=False)))
                elif had[1].get('auto') != h['id']:
                    had[0].body, had[0].updated = json.dumps(data, ensure_ascii=False), utc()
            elif had and h['id'] == 'ok':
                had[1]['status'] = 'Resolvido'
                had[0].body, had[0].updated = json.dumps(had[1], ensure_ascii=False), utc()

    def upsert(d, oid, plant, rows, source):
        """Leitura do portal vale mais que número digitado; número digitado não apaga leitura do portal."""
        have = {r.day: r for r in d.scalars(select(Reading).where(Reading.org_id == oid, Reading.plant_id == plant['id'], Reading.day.in_([x[0] for x in rows][:900])))} if rows else {}
        n = 0
        for day_, k in rows:
            r = have.get(day_)
            if k is None:
                if r and r.source == 'manual':
                    d.delete(r)
                    n += 1
                continue
            if r and source == 'manual' and r.source != 'manual':
                continue
            e = round(core.expected(plant, day_), 2) or 1
            if r:
                r.generated_kwh, r.expected_kwh, r.source = k, e, source
            else:
                d.add(Reading(org_id=oid, plant_id=plant['id'], day=day_, generated_kwh=k, expected_kwh=e, source=source))
            n += 1
        return n

    def one_plant(d, u, pid):
        g['get_record'](d, u.org_id, 'plants', pid)
        p = next((x for x in plant_list(d, u.org_id) if x['id'] == pid), None)
        if not p:
            raise HTTPException(404, 'Usina não encontrada.')
        return p

    @app.post('/api/pos/plants/{pid}/readings')
    def readings(pid: str, body: dict = Body(...), c=Depends(ctx)):
        d, u, _ = c
        role(u, MANAGERS | {'technician'})
        p, t, rows = one_plant(d, u, pid), today(), body.get('rows')
        if not isinstance(rows, list) or not 0 < len(rows) <= 800:
            raise HTTPException(422, 'Envie de 1 a 800 dias por vez.')
        top, ok = (p['kwp'] or 0) * 12, {}
        for r in rows:
            if not isinstance(r, list) or len(r) != 2 or not DAY.match(str(r[0])):
                raise HTTPException(422, 'Data inválida nas leituras.')
            try:
                datetime.fromisoformat(r[0])
                k = None if r[1] is None else round(float(r[1]), 2)
            except (TypeError, ValueError):
                raise HTTPException(422, 'Confira a data e o número digitado.') from None
            if r[0] > t:
                raise HTTPException(422, 'Não dá para registrar um dia que ainda não chegou.')
            if k is not None and not 0 <= k <= 1_000_000:
                raise HTTPException(422, 'Geração fora do possível.')
            if k is not None and top and k > top:
                raise HTTPException(422, f"{str(k).replace('.', ',')} kWh em um dia é mais do que esta usina consegue gerar. Digite só o que ela gerou no dia, não o total acumulado.")
            ok[r[0]] = k
        n = upsert(d, u.org_id, p, list(ok.items()), 'manual')
        d.flush()
        watch(d, u.org_id)
        audit(d, u, u.org_id, 'pos.readings', {'plantId': pid, 'days': n})
        d.commit()
        return {'ok': True, 'saved': n}

    # ---------- portais ----------
    def deye_cfg(d, oid):
        return g['sv_deye_cfg'](d, oid) if g.get('sv_deye_cfg') else None

    def sync(oid, force=False):
        """Traz a geração de cada usina ligada a um portal. Uma usina com erro não atrapalha as outras."""
        with Session() as d:
            links = {x.portal: x for x in d.scalars(select(Link).where(Link.org_id == oid))}
            rows = [p for p in plant_list(d, oid, HISTORY) if p['portal'] in portals.DAYS and p['stationId']]
            todo = {}
            for p in rows:
                todo.setdefault(p['portal'], []).append(p)
            limit, jobs = utc() - timedelta(minutes=5 if force else SYNC_HOURS * 60), []
            for k in sorted(set(todo) | {k for k, x in links.items() if x.cred}):
                x = links.get(k)
                if x and x.synced and x.synced > limit:
                    continue
                cfg = deye_cfg(d, oid) if k == 'deye' else secret(raw=x.cred) if x and x.cred else None
                if cfg:
                    jobs.append((k, cfg, todo.get(k, [])))
        t, total = today(), 0
        for k, cfg, rows in jobs:
            error, stations, got = '', None, {}
            try:
                if k in portals.STATIONS:
                    stations = portals.STATIONS[k](cfg)
                for p in rows:
                    last = max((r[0] for r in p['days'] if r[2] != 'manual'), default='')
                    start = max(core.add_days(last, -2) if last else core.add_days(t, -HISTORY), core.add_days(t, -HISTORY))
                    got[p['id']] = portals.DAYS[k](cfg, p['stationId'], start, t)
            except (portals.PortalError, HTTPException) as e:
                error = str(getattr(e, 'detail', '') or e)[:300]
            except Exception:
                LOG.warning('Pós-venda: resposta inesperada de um portal de inversor.')
                error = 'O portal respondeu de um jeito inesperado. Vou tentar de novo mais tarde.'
            with Session() as d:
                x = d.get(Link, (oid, k))
                if not x:
                    x = Link(org_id=oid, portal=k, cred='', stations='[]')
                    d.add(x)
                x.synced, x.error = utc(), error
                state = {}
                if stations is not None:
                    x.stations = json.dumps(stations, ensure_ascii=False)
                    state = {s['id']: s.get('online') for s in stations}
                for p in rows:
                    if p['id'] in got:
                        total += upsert(d, oid, p, got[p['id']], k)
                    r = d.scalar(select(R).where(R.org_id == oid, R.kind == 'plants', R.id == p['id']))
                    if r and p['id'] in got:
                        b = json.loads(r.body)
                        b.update(readAt=utc().replace(microsecond=0).isoformat() + 'Z', online=state.get(p['stationId']))
                        r.body = json.dumps(b, ensure_ascii=False)
                d.commit()
        return total

    @app.post('/api/pos/links/sync')
    def sync_now(c=Depends(ctx)):
        d, u, _ = c
        role(u, MANAGERS)
        oid = u.org_id
        d.commit()
        n = sync(oid, True)
        watch(d, oid)
        d.commit()
        return {'saved': n, **plants_view(d, u)}

    @app.post('/api/pos/links/{portal}')
    def connect(portal: str, body: dict = Body(...), c=Depends(ctx)):
        d, u, _ = c
        role(u, BOSS)
        fields = (portals.PORTALS.get(portal) or {}).get('fields')
        if not fields:
            raise HTTPException(404, 'Portal desconhecido.')
        cfg = {k: str(body.get(k) or '').strip()[:400] for k in fields}
        if not all(cfg.values()):
            raise HTTPException(422, 'Preencha todos os campos.')
        raw = secret(cfg)
        d.commit()
        try:
            stations = portals.STATIONS[portal](cfg)
        except portals.PortalError as e:
            raise HTTPException(502, str(e)) from None
        row = d.get(Link, (u.org_id, portal))
        if not row:
            row = Link(org_id=u.org_id, portal=portal)
            d.add(row)
        row.cred, row.stations, row.error, row.synced = raw, json.dumps(stations, ensure_ascii=False), '', None
        audit(d, u, u.org_id, 'pos.portal', {'portal': portal, 'stations': len(stations)})
        d.commit()
        return plants_view(d, u)

    @app.delete('/api/pos/links/{portal}')
    def disconnect(portal: str, c=Depends(ctx)):
        d, u, _ = c
        role(u, BOSS)
        row = d.get(Link, (u.org_id, portal))
        if row:
            d.delete(row)
        audit(d, u, u.org_id, 'pos.portal.off', {'portal': portal[:20]})
        d.commit()
        return plants_view(d, u)

    @app.post('/api/pos/links/{portal}/station')
    def link_station(portal: str, later: BackgroundTasks, body: dict = Body(...), c=Depends(ctx)):
        """Liga a usina do portal a uma usina do CRM ou cria uma nova com o nome que está no portal."""
        d, u, _ = c
        role(u, MANAGERS)
        sid = str(body.get('stationId') or '')
        s = next((s for l in portal_list(d, u) if l['id'] == portal for s in l['stations'] if s['id'] == sid), None)
        if not s:
            raise HTTPException(404, 'Usina não encontrada na conta do portal.')
        if any(p['portal'] == portal and p['stationId'] == sid for p in plant_list(d, u.org_id, 1)):
            raise HTTPException(409, 'Esta usina do portal já está ligada a um cliente.')
        if body.get('plantId'):
            r = g['get_record'](d, u.org_id, 'plants', str(body['plantId']), for_update=True)
            b = json.loads(r.body)
        else:
            b = {'name': s['name'], 'status': 'Ativa', 'kwp': s['kwp'], 'city': s['city']}
            r = R(id=str(uuid.uuid4()), org_id=u.org_id, kind='plants', body='{}')
            d.add(r)
        b.update(portal=portal, stationId=sid, online=s.get('online'))
        if not b.get('kwp') and s['kwp']:
            b['kwp'] = s['kwp']
        b.pop('deyeStationId', None)
        r.body, r.updated = json.dumps(b, ensure_ascii=False), utc()
        x = d.get(Link, (u.org_id, portal))
        if x:
            x.synced = None
        d.flush()
        pid, oid = r.id, u.org_id
        d.commit()
        later.add_task(run_tick, oid)
        return {'id': pid}

    # ---------- chamados ----------
    @app.post('/api/pos/care', status_code=201)
    def new_care(body: dict = Body(...), c=Depends(ctx)):
        d, u, _ = c
        role(u, MANAGERS)
        g['write_kind']('maintenance', u)
        kind, origin = str(body.get('type') or 'Corretiva'), str(body.get('origin') or 'cliente')
        if kind not in ('Corretiva', 'Limpeza', 'Revisão') or origin not in ('monitor', 'plano', 'cliente'):
            raise HTTPException(422, 'Tipo de atendimento desconhecido.')
        p = one_plant(d, u, str(body['plantId'])) if body.get('plantId') else None
        name = str(body.get('name') or '').strip()[:300]
        if not name:
            raise HTTPException(422, 'Escreva o que o cliente precisa.')
        if p and origin != 'cliente' and any(m['plantId'] == p['id'] and m['status'] not in ENDED and m['origin'] == origin and m['type'] == kind for m in care_list(d, u.org_id)):
            raise HTTPException(409, 'Este atendimento já está aberto.')
        data = {'name': name, 'type': kind, 'origin': origin, 'found': str(body.get('found') or '')[:20], 'status': 'Pendente', 'plantId': p['id'] if p else '', 'leadId': p['leadId'] if p else '', 'notes': str(body.get('notes') or '').strip()[:2000], 'steps': []}
        g['sv351_stamp'](d, u, 'maintenance', data)
        r = R(id=str(uuid.uuid4()), org_id=u.org_id, kind='maintenance', body=json.dumps(data, ensure_ascii=False))
        d.add(r)
        audit(d, u, u.org_id, 'maintenance.create', {'id': r.id})
        d.commit()
        return pack(r)

    @app.post('/api/pos/care/{rid}')
    def act_care(rid: str, body: dict = Body(...), c=Depends(ctx)):
        d, u, _ = c
        role(u, MANAGERS)
        r = g['get_record'](d, u.org_id, 'maintenance', rid, for_update=True)
        x, action = json.loads(r.body), str(body.get('action') or '')
        if x.get('status') in ENDED and action != 'reopen':
            raise HTTPException(409, 'Este atendimento já foi encerrado.')
        order = d.scalar(select(R).where(R.org_id == u.org_id, R.kind == 'workorders', R.id == x['orderId'])) if x.get('orderId') else None
        if action == 'steps':
            s = body.get('steps')
            if not isinstance(s, list) or len(s) > 12 or any(type(i) is not int or not 0 <= i < 12 for i in s):
                raise HTTPException(422, 'Passo desconhecido.')
            x['steps'] = sorted(set(s))
            if x.get('status') == 'Pendente' and s:
                x['status'] = 'Em andamento'
        elif action == 'order':
            when, who = str(body.get('scheduled') or ''), str(body.get('who') or '').strip()[:120]
            if not re.match(r'^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$', when) or when[:10] < today():
                raise HTTPException(422, 'Escolha o dia e a hora da visita.')
            p = next((p for p in plant_list(d, u.org_id, 1) if p['id'] == x.get('plantId')), {})
            if order and json.loads(order.body).get('status') not in ENDED:
                o = json.loads(order.body)
                o.update(scheduled=when, technician=who, status='Agendada')
                order.body, order.updated = json.dumps(o, ensure_ascii=False), utc()
            else:
                g['write_kind']('workorders', u)
                o = {'name': p.get('client') or x['name'], 'type': 'Manutenção', 'status': 'Agendada', 'technician': who, 'scheduled': when, 'address': p.get('address') or '', 'notes': (x['name'] + ('. ' + x['notes'] if x.get('notes') else ''))[:2000], 'leadId': p.get('leadId') or ''}
                g['sv351_stamp'](d, u, 'workorders', o)
                order = R(id=str(uuid.uuid4()), org_id=u.org_id, kind='workorders', body=json.dumps(o, ensure_ascii=False))
                d.add(order)
            x.update(orderId=order.id, due=when[:10], owner=who, status='Agendada')
        elif action == 'done':
            x.update(status='Concluída', doneAt=today(), result=str(body.get('result') or '').strip()[:2000])
            if order and json.loads(order.body).get('status') not in ENDED:
                o = json.loads(order.body)
                o.update(status='Concluída', result=x['result'] or o.get('result') or 'Encerrada pela Manutenção')
                order.body, order.updated = json.dumps(o, ensure_ascii=False), utc()
        elif action == 'cancel':
            x['status'] = 'Cancelada'
            if order and json.loads(order.body).get('status') not in ENDED:
                o = json.loads(order.body)
                o['status'] = 'Cancelada'
                order.body, order.updated = json.dumps(o, ensure_ascii=False), utc()
        elif action == 'reopen':
            x.update(status='Pendente', doneAt='', orderId='', due='')
        else:
            raise HTTPException(422, 'Ação desconhecida.')
        r.body, r.updated = json.dumps(x, ensure_ascii=False), utc()
        audit(d, u, u.org_id, 'maintenance.' + action, {'id': rid})
        d.commit()
        return pack(r)

    # ---------- regras ----------
    @app.get('/api/pos-settings')
    def get_settings(c=Depends(ctx)):
        d, u, _ = c
        role(u, MANAGERS)
        return base(d, u)

    @app.put('/api/pos-settings')
    def put_settings(body: dict = Body(...), c=Depends(ctx)):
        d, u, _ = c
        role(u, MANAGERS)
        out = core.settings(body)
        row = d.get(Setting, u.org_id)
        if row:
            row.body = json.dumps(out, ensure_ascii=False)
        else:
            d.add(Setting(org_id=u.org_id, body=json.dumps(out, ensure_ascii=False)))
        audit(d, u, u.org_id, 'pos.settings', {})
        d.commit()
        return out

    # ---------- rotina com o CRM fechado ----------
    def learn_sun(d, oid):
        """Sol médio da cidade, da NASA. Uma consulta por cidade, uma vez só; sem resposta, fica a média da região."""
        done = 0
        for p in plant_list(d, oid, 1):
            key = core.norm(p['city']) + '|' + p['uf']
            if not p['city'] or not p['uf'] or p['sun'] or d.get(Sun, key) or done >= 5:
                continue
            hit = (municipios_v21.find_city(p['city'], p['uf']) or [None])[0]
            if not hit:
                continue
            done += 1
            try:
                x = v21.power_result(float(hit['latitude']), float(hit['longitude']))
            except (HTTPException, KeyError, TypeError, ValueError):
                return
            d.add(Sun(place=key, body=json.dumps([round(m['hsp'], 2) for m in x['monthly']])))
            d.commit()

    def run_tick(oid):
        with Session() as d:
            if not g['paid_access'](d, oid) or not g['module_enabled'](d, oid, 'plants'):
                return
            if not d.scalar(select(R.id).where(R.org_id == oid, R.kind == 'plants').limit(1)) and not d.scalar(select(Link.portal).where(Link.org_id == oid).limit(1)):
                return
            learn_sun(d, oid)
        sync(oid)
        with Session() as d:
            reconcile(d, oid)
            watch(d, oid)
            d.commit()
    g['sv_pos_tick'] = run_tick
    stop = threading.Event()

    @app.on_event('startup')
    def start_tick():
        if os.getenv('SV_POS_TICK_ENABLED', '1') != '1':
            return
        stop.clear()

        def loop():
            while not stop.wait(900):
                if not 5 <= (utc() - timedelta(hours=3)).hour < 23:
                    continue
                try:
                    with Session() as d:
                        orgs = list(d.scalars(select(g['Org'].id)))
                except Exception:
                    LOG.warning('Pós-venda: rotina automática indisponível agora.')
                    continue
                for oid in orgs:
                    if stop.is_set():
                        break
                    try:
                        run_tick(oid)
                    except Exception:
                        LOG.warning('Pós-venda: rotina automática adiada para uma empresa.')
        threading.Thread(target=loop, daemon=True, name='sv-pos-tick').start()

    @app.on_event('shutdown')
    def stop_tick():
        stop.set()
