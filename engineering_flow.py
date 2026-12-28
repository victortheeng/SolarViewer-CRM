"""Engenharia V800: esteira da obra, arquivos, mensagens automáticas e link de acompanhamento do cliente.

As regras ficam em eng_core.py. Aqui ficam o banco, as permissões, os envios e o link público.
Os cadastros antigos (engineering, homologations, purchases, deliveries, installations, plants) continuam existindo:
cada ação da esteira atualiza o cadastro correspondente, então painéis, avisos e financeiro seguem funcionando.
"""
import base64, hashlib, hmac, io, json, logging, os, re, secrets, smtplib, ssl, threading, time, uuid, warnings
from datetime import datetime, timedelta
from email.message import EmailMessage
from urllib.parse import quote
import httpx
from fastapi import BackgroundTasks, Body, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, Response
from PIL import Image, ImageOps
from sqlalchemy import Column, DateTime, Integer, LargeBinary, String, Text, func, select
from sqlalchemy.exc import IntegrityError
import eng_core as core

LOG = logging.getLogger('uvicorn.error')
MANAGERS = {'owner', 'admin', 'manager'}
CATS = ({p['id'] for p in core.FLOW['surveyPhotos'] + core.FLOW['installPhotos']} | {'doc_' + x['id'] for x in core.FLOW['projectDocs']} | set(core.FLOW['fileCats']))
# Entram no link do cliente sozinhos: o que é dele por direito. O resto só quando a equipe marcar.
CLIENT_CATS = {'doc_art', 'parecer'}
MAX_FILES = 150
PUBLIC_HITS = {}


def photo(raw):
    """Confere que é uma imagem de verdade, corrige a rotação, tira os metadados (GPS incluso) e reduz."""
    try:
        with warnings.catch_warnings():
            warnings.simplefilter('error', Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(raw)) as im:
                if im.format not in ('JPEG', 'PNG', 'WEBP') or im.width * im.height > 60_000_000:
                    raise ValueError()
                im = ImageOps.exif_transpose(im)
                im.thumbnail((1600, 1600))
                out = io.BytesIO()
                im.convert('RGB').save(out, 'JPEG', quality=78, optimize=True)
                return out.getvalue()
    except (ValueError, OSError, Image.DecompressionBombError, Image.DecompressionBombWarning):
        raise HTTPException(422, 'Envie uma foto JPEG ou PNG, ou um PDF.') from None


def wa_phone(value):
    n = re.sub(r'\D', '', str(value or ''))
    n = n.lstrip('0')
    return '55' + n if len(n) in (10, 11) else n if 12 <= len(n) <= 15 else ''


def public_limit(req, key, top=40):
    now = time.time()
    k = (req.client.host if req.client else '', key)
    hits = [t for t in PUBLIC_HITS.get(k, []) if now - t < 900]
    if len(hits) >= top:
        raise HTTPException(429, 'Muitas tentativas. Espere alguns minutos.')
    PUBLIC_HITS[k] = hits + [now]
    if len(PUBLIC_HITS) > 10000:
        PUBLIC_HITS.clear()


def autosend():
    """Mensagem automática para o cliente só sai com SV_ENG_AUTOSEND=1. Sem isso, fica pronta para enviar com um toque."""
    return os.getenv('SV_ENG_AUTOSEND', '0') == '1'


def install(app, g):
    Base, R, User = g['Base'], g['Record'], g['User']
    ctx, db, utc, role, audit = g['context'], g['db'], g['utc'], g['req_role'], g['add_audit']
    Session = g['SessionLocal']

    class Obra(Base):
        __tablename__ = 'sv_eng_obras'
        id = Column(String, primary_key=True)
        org_id = Column(String, index=True, nullable=False)
        body = Column(Text, nullable=False)
        nonce = Column(String, nullable=False)
        digest = Column(String(64), unique=True, nullable=False)
        updated = Column(DateTime, nullable=False)

    class Setting(Base):
        __tablename__ = 'sv_eng_settings'
        org_id = Column(String, primary_key=True)
        body = Column(Text, nullable=False)

    class EngFile(Base):
        __tablename__ = 'sv_eng_files'
        id = Column(String, primary_key=True)
        org_id = Column(String, index=True, nullable=False)
        obra_id = Column(String, index=True, nullable=False)
        cat = Column(String, nullable=False)
        name = Column(String, nullable=False)
        mime = Column(String, nullable=False)
        client = Column(Integer, nullable=False, default=0)
        by = Column(String, nullable=False, default='')
        content = Column(LargeBinary, nullable=False)
        created = Column(DateTime, nullable=False)
    Base.metadata.create_all(g['engine'])
    META = (EngFile.id, EngFile.obra_id, EngFile.cat, EngFile.name, EngFile.mime, EngFile.client, EngFile.by, EngFile.created)

    # ---------- link do cliente ----------
    def link_secret(d):
        Config = g['PlatformConfig']
        row = d.get(Config, 'eng-link-secret')
        if row:
            return row.value.encode()
        try:
            with d.begin_nested():
                d.add(Config(id='eng-link-secret', value=secrets.token_hex(32)))
        except IntegrityError:
            pass
        return d.get(Config, 'eng-link-secret', populate_existing=True).value.encode()

    def token(d, pid, nonce):
        # obra que começou sem venda e depois ganhou uma leva o nonce completo (id antigo:nonce) para o link do cliente continuar valendo
        seed = nonce if ':' in nonce else pid + ':' + nonce
        return base64.urlsafe_b64encode(hmac.new(link_secret(d), seed.encode(), hashlib.sha256).digest()).decode().rstrip('=')

    g['sv_link_token'] = token

    def digest(t):
        return hashlib.sha256(t.encode()).hexdigest()

    def link_path(d, row):
        return '/acompanhar#' + token(d, row.id, row.nonce)

    # ---------- dados da obra ----------
    def settings(d, oid):
        row = d.get(Setting, oid)
        return core.settings(json.loads(row.body) if row else None)

    def rows_by_id(d, oid, kind, ids):
        out, ids = {}, [x for x in ids if x]
        for i in range(0, len(ids), 400):
            for r in d.scalars(select(R).where(R.org_id == oid, R.kind == kind, R.id.in_(ids[i:i + 400]))):
                out[r.id] = json.loads(r.body)
        return out

    def admin_table(name):
        return Base.metadata.tables[name]

    def admin_docs(d, oid, contracts):
        """O que o administrativo já recebeu do cliente: não pedimos de novo. Só leitura."""
        t, out = admin_table('sv26_admin_docs'), {}
        for case, kind, status in d.execute(select(t.c.case_id, t.c.kind, t.c.status).where(t.c.org_id == oid)):
            if status != 'rejected' and case in contracts:
                out.setdefault(case, {})[kind] = True
        return out

    def admin_units(d, contract):
        t = admin_table('sv26_admin_cases')
        raw = d.execute(select(t.c.units).where(t.c.id == contract)).scalar()
        key = g.get('FERNET')
        if not raw or not key:
            return {}
        try:
            return json.loads(key.decrypt(raw))
        except Exception:
            return {}

    def admin_profile(d, contract):
        t = admin_table('sv272_admin_workflow')
        raw = d.execute(select(t.c.profile).where(t.c.id == contract)).scalar()
        key = g.get('FERNET')
        if not raw or not key:
            return {}
        try:
            return json.loads(key.decrypt(raw))
        except Exception:
            return {}

    def company_name(d, oid):
        return (g['v16_brand'](d, oid) or {}).get('displayName') or d.get(g['Org'], oid).name

    def info_of(d, oid, pid, h, proposal, lead):
        from proposal_policy import short_equipment
        snap = g['v17_snapshot'](d, oid, pid) or {}
        units = admin_units(d, h.get('contracts')) if h.get('contracts') else {}
        gen = units.get('generator') or {}
        people = [b for b in units.get('beneficiaries') or [] if b.get('customer_code') or b.get('number') or b.get('holder')]
        items, module = [], ''
        for x in snap.get('items', []):
            for item in (x.get('kitComponents') or [x]):
                qty = item.get('quantity', 0) * (x.get('quantity', 1) if x.get('kitComponents') else 1)
                name = item.get('shortName') or short_equipment(item)
                items.append({'name': name, 'qty': int(qty) if qty == int(qty) else qty, 'have': False})
                if not module and ('módulo' in str(item.get('kind', '')).casefold() or 'painel' in str(item.get('kind', '')).casefold()):
                    module = name
        city = snap.get('deliveryCity') or ' - '.join(x for x in (lead.get('city'), lead.get('state')) if x)
        return {'name': lead.get('name') or 'Cliente', 'phone': wa_phone(lead.get('phone')), 'email': lead.get('email') or '', 'address': lead.get('address') or city or '', 'city': city or '', 'kwp': proposal.get('kwp') or 0,
                'panels': snap.get('panels', proposal.get('panels')) or '', 'module': module or proposal.get('moduleModel') or '', 'inverter': snap.get('inverter', proposal.get('inverter')) or '', 'phases': snap.get('phases') or '',
                'utility': gen.get('utility') or proposal.get('utility') or '', 'uc': gen.get('customer_code') or '', 'installation': gen.get('number') or '', 'holder': gen.get('holder') or '', 'beneficiaries': len(people),
                'units': [{'code': b.get('customer_code', ''), 'holder': b.get('holder', ''), 'share': b.get('share', 0)} for b in people], 'company': company_name(d, oid), 'materials': items}

    def handoffs(d, oid):
        return {pid: h for pid, h in g['sv_ops_handoffs'](d, oid).items() if h.get('contracts') and h.get('engineering')}

    def released(d, oid, h):
        return bool(h and g['sv_ops_admin_released'](d, oid, h['contracts']))

    def files_of(d, oid, pid=None):
        q = select(*META).where(EngFile.org_id == oid)
        if pid:
            q = q.where(EngFile.obra_id == pid)
        out = {}
        for x in d.execute(q.order_by(EngFile.created, EngFile.id)):
            out.setdefault(x.obra_id, []).append({'id': x.id, 'cat': x.cat, 'name': x.name, 'mime': x.mime, 'client': bool(x.client), 'by': x.by, 'created': x.created.isoformat() + 'Z'})
        return out.get(pid, []) if pid else out

    def env_for(d, oid, row, u=None, who='team', cache=None):
        state = json.loads(row.body)
        c = cache or {}
        if state.get('manual'):
            now, m = utc(), state['manual']
            company = c.get('company') or company_name(d, oid)
            return state, {'today': g['business_day'](), 'now': now.replace(microsecond=0).isoformat() + 'Z', 'by': u.name if u else '', 'role': u.role if u else '', 'who': who, 'settings': c.get('settings') or settings(d, oid),
                           'files': c['files'].get(row.id, []) if cache else files_of(d, oid, row.id), 'admin': {}, 'info': {**m, 'company': company, 'materials': []}, 'handoff': {}, 'proposal': {'leadId': m.get('leadId') or None}, 'released': True}
        h = c.get('handoffs', {}).get(row.id) if cache else handoffs(d, oid).get(row.id)
        h = h or {}
        p = c['proposals'].get(row.id) if cache else rows_by_id(d, oid, 'proposals', [row.id]).get(row.id)
        p = p or {}
        lead = (c['leads'].get(p.get('leadId')) if cache else rows_by_id(d, oid, 'leads', [p.get('leadId')]).get(p.get('leadId'))) or {}
        docs = (c['docs'] if cache else admin_docs(d, oid, {h.get('contracts')})).get(h.get('contracts'), {})
        files = c['files'].get(row.id, []) if cache else files_of(d, oid, row.id)
        now = utc()
        return state, {'today': g['business_day'](), 'now': now.replace(microsecond=0).isoformat() + 'Z', 'by': u.name if u else '', 'role': u.role if u else '', 'who': who, 'settings': c.get('settings') or settings(d, oid),
                       'files': files, 'admin': docs, 'info': info_of(d, oid, row.id, h, p, lead), 'handoff': h, 'proposal': p, 'released': released(d, oid, h)}

    # ---------- entrada automática na engenharia ----------
    def claim(d, oid, pid, lead_id, env):
        """A visita foi feita antes da venda: quando a venda do mesmo cliente é liberada, a obra continua de onde estava, com o mesmo link."""
        if not lead_id:
            return None
        for r in d.scalars(select(Obra).where(Obra.org_id == oid).order_by(Obra.updated.desc())):
            st = json.loads(r.body)
            if (st.get('manual') or {}).get('leadId') != lead_id or st['doneAt']:
                continue
            m = st.pop('manual')
            for k in ('utility', 'uc'):
                st['grid'][k] = st['grid'][k] or m.get(k) or ''
            if not st['goods']['orderedAt']:
                extra = [i for i in st['goods']['items'] if i['unit'] == 'm']
                st['goods']['items'] = [{'id': core.new_id(st), 'name': core.S(x['name'], 160), 'qty': x['qty'], 'unit': 'un', 'have': False} for x in env['info']['materials'][:60]] + extra
            core.log(st, env, 'Venda liberada pelo administrativo. A obra continua de onde estava.', False)
            nonce, old_id, end = r.nonce if ':' in r.nonce else r.id + ':' + r.nonce, r.id, r.digest
            for f in d.scalars(select(EngFile).where(EngFile.org_id == oid, EngFile.obra_id == old_id)):
                f.obra_id = pid
            d.delete(r)
            d.flush()
            row = Obra(id=pid, org_id=oid, body=json.dumps(st, ensure_ascii=False), nonce=nonce, digest=end, updated=utc())
            d.add(row)
            d.flush()
            return row
        return None

    def ensure(d, oid):
        """Toda venda liberada pelo administrativo vira obra na engenharia, com link do cliente pronto."""
        have = set(d.scalars(select(Obra.id).where(Obra.org_id == oid)))
        new = [(pid, h) for pid, h in handoffs(d, oid).items() if pid not in have and released(d, oid, h)]
        made = []
        cases = admin_table('sv26_admin_cases')
        for pid, h in new:
            p = rows_by_id(d, oid, 'proposals', [pid]).get(pid)
            if not p or p.get('commercialHidden') == 'yes':
                continue
            lead = rows_by_id(d, oid, 'leads', [p.get('leadId')]).get(p.get('leadId')) or {}
            env = {'today': g['business_day'](), 'now': utc().replace(microsecond=0).isoformat() + 'Z', 'by': '', 'settings': settings(d, oid), 'files': [], 'admin': {}, 'info': info_of(d, oid, pid, h, p, lead)}
            if claim(d, oid, pid, p.get('leadId'), env):
                made.append(pid)
                continue
            old, bought, delivered = {}, [], []
            for r in d.scalars(select(R).where(R.org_id == oid, R.kind.in_(('engineering', 'homologations', 'installations', 'purchases', 'deliveries')))):
                x = json.loads(r.body)
                if r.id != h.get(r.kind) and x.get('proposalId') != pid:
                    continue
                if r.kind == 'purchases':
                    bought.append(x.get('status'))
                elif r.kind == 'deliveries':
                    delivered.append(x.get('status'))
                elif str(x.get('status') or '') not in ('Cancelado', 'Cancelada'):
                    old[r.kind] = x
            bought = [s for s in bought if s != 'Cancelado']
            old['received'] = bool(bought) and all(s == 'Recebido' for s in bought) and all(s in ('Entregue', 'Cancelada') for s in delivered)
            state = core.adopt(core.create(env), env, old)
            when = d.execute(select(cases.c.released).where(cases.c.id == h['contracts'])).scalar()
            if when and when < utc() - timedelta(days=2):
                state['messages'] = []  # obra antiga: ninguém recebe aviso atrasado
            nonce = secrets.token_hex(8)
            try:
                with d.begin_nested():
                    d.add(Obra(id=pid, org_id=oid, body=json.dumps(state, ensure_ascii=False), nonce=nonce, digest=digest(token(d, pid, nonce)), updated=utc()))
                made.append(pid)
            except IntegrityError:
                continue
        if made:
            d.commit()
        return made

    # ---------- cadastros antigos acompanham a esteira ----------
    def put_record(d, oid, kind, data, rid=None):
        r = d.scalar(select(R).where(R.org_id == oid, R.kind == kind, R.id == rid)) if rid else None
        if r:
            body = json.loads(r.body)
            changed = {k: v for k, v in data.items() if body.get(k, '') != v}
            if changed:
                body.update(changed)
                r.body = json.dumps(body, ensure_ascii=False)
                r.updated = utc()
            return r.id
        r = R(id=str(uuid.uuid4()), org_id=oid, kind=kind, body=json.dumps(data, ensure_ascii=False))
        d.add(r)
        d.flush()
        return r.id

    def linked(d, oid, pid, kind, hid=None):
        for r in d.scalars(select(R).where(R.org_id == oid, R.kind == kind).order_by(R.created)):
            x = json.loads(r.body)
            if (r.id == hid or x.get('proposalId') == pid) and str(x.get('status') or '') not in ('Cancelado', 'Cancelada'):
                return r.id
        return None

    def linked_plant(d, oid, pid):
        for r in d.scalars(select(R).where(R.org_id == oid, R.kind == 'plants').order_by(R.created)):
            x = json.loads(r.body)
            if x.get('obraId') == pid and not x.get('sim') and str(x.get('status') or '') not in ('Cancelada', 'Inativa'):
                return r.id
        return None

    def sync(d, oid, pid, st, env):
        h, p, info = env['handoff'], env['proposal'], env['info']
        ref = {'proposalId': pid, 'leadId': p.get('leadId')}
        ids = st.setdefault('records', {})
        v, pr, gr, go, w, done = st['visit'], st['project'], st['grid'], st['goods'], st['work'], core.done(st)
        utility = gr['utility'] or info['utility']
        if st.get('manual'):
            # sem venda não existe cadastro antigo para acompanhar; só a usina pronta segue para o pós-venda
            if st['doneAt'] and env['settings']['auto']['plant'] and not ids.get('plants'):
                # a equipe pode ter criado a usina antes, escolhendo este cliente no monitoramento
                ids['plants'] = linked_plant(d, oid, pid) or put_record(d, oid, 'plants', {'leadId': p.get('leadId') or '', 'name': 'Usina — ' + info['name'], 'status': 'Ativa', 'kwp': info['kwp'], 'inverter': info['inverter'], 'installedAt': w['finishedAt']})
            return
        status = 'Aprovado' if done['projeto'] else 'Em elaboração' if done['visita'] or v['status'] == 'campo' else 'Pendente'
        put_record(d, oid, 'engineering', {**ref, 'name': 'Projeto — ' + info['name'], 'status': status, 'technicalOwner': pr['owner'], 'deadline': pr['due'], 'art': pr['art']['number'], 'utility': utility, 'protocol': gr['protocol'], 'strings': pr['strings'], 'protections': pr['protections']}, h.get('engineering'))
        if done['projeto'] or ids.get('homologations'):
            status = 'Concluído' if gr['meterAt'] else 'Vistoria' if gr['askedAt'] or gr['inspectedAt'] else 'Aprovado' if gr['approvedAt'] else 'Recusado' if gr['rejected'] else 'Em análise' if gr['sentAt'] else 'Pendente'
            ids['homologations'] = put_record(d, oid, 'homologations', {**ref, 'name': 'Homologação — ' + info['name'], 'status': status, 'utility': utility, 'protocol': gr['protocol'], 'submitted': gr['sentAt'], 'approved': gr['approvedAt'], 'inspection': gr['inspectedAt'], 'meterChange': gr['meterAt']}, ids.get('homologations') or linked(d, oid, pid, 'homologations'))
        missing = [i for i in go['items'] if not i['have']]
        if go['orderedAt'] and (missing and go['eta'] or ids.get('purchases')):
            got = bool(go['receivedAt']) and not go['issue']
            supplier = next((r.id for r in d.scalars(select(R).where(R.org_id == oid, R.kind == 'suppliers')) if go['supplier'] and json.loads(r.body).get('name', '').strip().casefold() == go['supplier'].casefold()), None)
            data = {**ref, 'name': 'Material — ' + info['name'], 'status': 'Recebido' if got else 'Comprado', 'due': go['eta'], 'items': '; '.join(f"{i['qty']} {i['unit']} {i['name']}" for i in missing)[:3900], 'description': 'Fornecedor: ' + go['supplier'] if go['supplier'] and not supplier else ''}
            current = d.scalar(select(R).where(R.org_id == oid, R.kind == 'purchases', R.id == ids['purchases'])) if ids.get('purchases') else None
            if not (current and json.loads(current.body).get('transactionId')):
                if go['amount'] != '':
                    data['amount'] = go['amount']
                if supplier:
                    data['supplierId'] = supplier
            ids['purchases'] = put_record(d, oid, 'purchases', data, ids.get('purchases'))
            ids['deliveries'] = put_record(d, oid, 'deliveries', {**ref, 'name': 'Entrega — ' + info['name'], 'purchaseId': ids['purchases'], 'status': 'Entregue' if got else 'Em trânsito' if go['shippedAt'] else 'Pendente', 'due': go['eta'], 'address': info['address'], 'carrier': go['carrier'], 'tracking': go['tracking'], 'receivedBy': go['receivedBy'], 'receivedOn': go['receivedAt'] if got else '', 'deliveryIssues': go['issue']}, ids.get('deliveries'))
        if h.get('installations'):
            status = 'Concluída' if w['finishedAt'] else 'Em execução' if w['startedAt'] else 'Agendada' if w['date'] else 'Pendente'
            total = len(core.FLOW['installChecks'])
            put_record(d, oid, 'installations', {**ref, 'name': 'Instalação — ' + info['name'], 'status': status, 'start': w['date'], 'due': core.add_days(w['date'], w['days'] - 1) if w['date'] else '', 'owner': w['team'], 'progress': 100 if w['finishedAt'] else round(len(w['checks']) / total * 90)}, h['installations'])
        if st['doneAt'] and env['settings']['auto']['plant'] and not ids.get('plants') and not linked(d, oid, pid, 'plants'):
            ids['plants'] = put_record(d, oid, 'plants', {**ref, 'name': 'Usina — ' + info['name'], 'status': 'Ativa', 'kwp': info['kwp'], 'inverter': info['inverter'], 'installedAt': w['finishedAt']})

    # ---------- agenda da equipe ----------
    def norm(x):
        return ' '.join(str(x or '').lower().split())

    def ics_text(x):
        return str(x or '').replace('\\', '\\\\').replace('\n', '\\n').replace(',', '\\,').replace(';', '\\;')

    def ics_event(pid, kind, st, info, base='', guest='', sender=''):
        """Visita com hora marcada ou instalação de dia inteiro. O mesmo UID faz a data nova substituir a antiga na agenda."""
        v, w = st['visit'], st['work']
        if kind == 'visita':
            a = datetime.fromisoformat(v['date'] + 'T' + (v['time'] or '08:00'))
            when = ['DTSTART:' + (a + timedelta(hours=3)).strftime('%Y%m%dT%H%M00Z'), 'DTEND:' + (a + timedelta(hours=4, minutes=30)).strftime('%Y%m%dT%H%M00Z')]
        else:
            when = ['DTSTART;VALUE=DATE:' + w['date'].replace('-', ''), 'DTEND;VALUE=DATE:' + core.add_days(w['date'], w['days']).replace('-', '')]
        notes = '\n'.join(x for x in ('Cliente: +' + info['phone'] if info['phone'] else '', f"{info['kwp']} kWp".replace('.', ',') if info['kwp'] else '', base + '/#/field' if base else '') if x)
        out = ['BEGIN:VEVENT', f'UID:{pid}-{kind}@solarviewer', 'DTSTAMP:' + utc().strftime('%Y%m%dT%H%M%SZ'), 'SEQUENCE:' + str(int(time.time()) % 2000000000), *when,
               'SUMMARY:' + ics_text(('Visita técnica: ' if kind == 'visita' else 'Instalação: ') + info['name']), 'LOCATION:' + ics_text(info['address'] or info['city']), 'DESCRIPTION:' + ics_text(notes)]
        if guest:
            out += ['ORGANIZER:mailto:' + sender, f'ATTENDEE;ROLE=REQ-PARTICIPANT;PARTSTAT=NEEDS-ACTION;RSVP=TRUE:mailto:{guest}']
        return out + ['END:VEVENT']

    def ics_file(events, method=''):
        lines = ['BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:-//SolarViewer CRM//Engenharia//PT', *(['METHOD:' + method] if method else ['X-WR-CALNAME:SolarViewer', 'REFRESH-INTERVAL;VALUE=DURATION:PT1H']), *[x for e in events for x in e], 'END:VCALENDAR', '']
        out = []
        for x in lines:  # a norma pede linhas de até 75 bytes
            raw = x.encode()
            while len(raw) > 74:
                cut = 74
                while raw[cut] & 0xC0 == 0x80:
                    cut -= 1
                out.append(raw[:cut].decode())
                raw = b' ' + raw[cut:]
            out.append(raw.decode())
        return '\r\n'.join(out).encode()

    def agenda_sign(d, oid, name):
        return base64.urlsafe_b64encode(hmac.new(link_secret(d), f'agenda:{oid}:{norm(name)}'.encode(), hashlib.sha256).digest()).decode().rstrip('=')

    def agendas(d, oid):
        code = lambda n: base64.urlsafe_b64encode(norm(n).encode()).decode().rstrip('=')
        return {c['name']: f"/api/agenda/{quote(oid, safe='')}/{code(c['name'])}/{agenda_sign(d, oid, c['name'])}.ics" for c in settings(d, oid)['contacts'] if c['kind'] == 'equipe'}

    def invite(pid, kind):
        """Convite de agenda por e-mail para o técnico ou a equipe. Só sai com o e-mail da empresa conectado e o contato com e-mail."""
        sender = os.getenv('SMTP_FROM')
        if not os.getenv('SMTP_HOST') or not sender:
            return False
        with Session() as d:
            row = d.get(Obra, pid)
            if not row or not g['paid_access'](d, row.org_id):
                return False
            st, env = env_for(d, row.org_id, row)
            who, day = (st['visit']['tech'], st['visit']['date']) if kind == 'visita' else (st['work']['team'], st['work']['date'])
            if not env['settings']['auto']['invite'] or not who or not day:
                return False
            to = next((c['email'] for c in env['settings']['contacts'] if norm(c['name']) == norm(who) and c['email']), '')
            to = to or next((u.email for u in d.scalars(select(User).where(User.org_id == row.org_id, User.active == 'true')) if norm(u.name) == norm(who)), '')
            if not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+', to or ''):
                return False
            info = env['info']
            plain = re.sub(r'.*<([^>]+)>.*', r'\1', sender)
            body = ics_file([ics_event(pid, kind, st, info, os.getenv('PUBLIC_BASE_URL', '').rstrip('/'), to, plain)], 'REQUEST')
        e = EmailMessage()
        title = ('Visita técnica: ' if kind == 'visita' else 'Instalação: ') + info['name'].replace('\n', ' ')
        e['From'], e['To'], e['Subject'] = sender, to, title
        e.set_content('\n'.join(x for x in (title, 'Dia ' + core.br(day) + (' às ' + st['visit']['time'] if kind == 'visita' and st['visit']['time'] else ''), info['address'] or info['city'], '', 'O convite em anexo entra na sua agenda.') if x is not None))
        e.add_attachment(body, maintype='text', subtype='calendar', filename='convite.ics', params={'method': 'REQUEST'})
        try:
            with smtplib.SMTP(os.getenv('SMTP_HOST'), int(os.getenv('SMTP_PORT', '587')), timeout=16) as s:
                s.starttls(context=ssl.create_default_context())
                if os.getenv('SMTP_USER'):
                    s.login(os.getenv('SMTP_USER'), os.getenv('SMTP_PASSWORD', ''))
                s.send_message(e)
            return True
        except Exception:
            LOG.warning('Engenharia: convite de agenda não enviado')
            return False
    g['sv_eng_invite'] = invite

    @app.get('/api/agenda/{oid}/{who}/{sign}.ics')
    def agenda_feed(oid: str, who: str, sign: str, req: Request, d=Depends(db)):
        """Agenda da pessoa para assinar no Google Agenda ou no iPhone. O endereço é secreto e só mostra o que está no nome dela."""
        public_limit(req, 'agenda', 200)
        try:
            name = base64.urlsafe_b64decode(who + '=' * (-len(who) % 4)).decode()
        except (ValueError, UnicodeDecodeError):
            raise HTTPException(404, 'Agenda não encontrada.')
        if not hmac.compare_digest(sign, agenda_sign(d, oid, name)) or not g['paid_access'](d, oid) or name not in {norm(c['name']) for c in settings(d, oid)['contacts']}:
            raise HTTPException(404, 'Agenda não encontrada.')
        base, out, floor = os.getenv('PUBLIC_BASE_URL', '').rstrip('/'), [], (utc() - timedelta(days=30)).date().isoformat()
        for row in d.scalars(select(Obra).where(Obra.org_id == oid)):
            st = json.loads(row.body)
            v, w = st['visit'], st['work']
            see = v['date'] >= floor and norm(v['tech']) == name, w['date'] >= floor and norm(w['team']) == name
            if any(see):
                st, env = env_for(d, oid, row)
                out += [ics_event(row.id, k, st, env['info'], base) for k, ok in zip(('visita', 'instalacao'), see) if ok]
        return Response(ics_file(out), media_type='text/calendar; charset=utf-8', headers={'Cache-Control': 'private, max-age=600', 'X-Robots-Tag': 'noindex'})

    # ---------- mensagens ----------
    def deliver(pid):
        """Manda o que está na fila: WhatsApp oficial da empresa, senão e-mail. Sem nenhum dos dois, fica pronta para um toque."""
        base = os.getenv('PUBLIC_BASE_URL', '').rstrip('/')
        with Session() as d:
            row = d.scalar(select(Obra).where(Obra.id == pid).with_for_update())
            if not row or not base or not autosend():
                return 0
            oid = row.org_id
            wa, phone_id = g['read_secret'](d, oid, 'whatsapp_token'), g['read_secret'](d, oid, 'whatsapp_phone_id')
            smtp = os.getenv('SMTP_HOST') and os.getenv('SMTP_FROM')
            if not g['paid_access'](d, oid):
                return 0
            st, env = env_for(d, oid, row)
            info, cfg = env['info'], env['settings']
            channel = 'whatsapp' if wa and phone_id and info['phone'] else 'email' if smtp and re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+', info['email']) else ''
            todo = [m for m in st['messages'] if m['status'] == 'fila']
            if not channel or not todo:
                return 0
            for m in todo:
                m['status'] = 'enviando'
            row.body = json.dumps(st, ensure_ascii=False)
            url, lead_id, company = base + link_path(d, row), env['proposal'].get('leadId'), info['company']
            d.commit()
        result = {}
        for m in todo:
            text = m['text'].replace('{link}', url)
            try:
                if channel == 'whatsapp':
                    # A Meta só aceita texto livre até 24 h depois da última mensagem do cliente. Com modelo aprovado, vai a qualquer hora.
                    body = {'type': 'text', 'text': {'body': text}}
                    if cfg['template']:
                        plain = re.sub(r'\s+', ' ', m['text'].replace('{link}', '')).strip()
                        body = {'type': 'template', 'template': {'name': cfg['template'], 'language': {'code': 'pt_BR'}, 'components': [{'type': 'body', 'parameters': [{'type': 'text', 'text': plain}, {'type': 'text', 'text': url}]}]}}
                    r = httpx.post(f'https://graph.facebook.com/v23.0/{quote(phone_id, safe="")}/messages', headers={'Authorization': 'Bearer ' + wa}, json={'messaging_product': 'whatsapp', 'to': info['phone'], **body}, timeout=20)
                    r.raise_for_status()
                    result[m['id']] = ('enviada', '', (r.json().get('messages') or [{}])[0].get('id', ''), text)
                else:
                    e = EmailMessage()
                    e['From'], e['To'], e['Subject'] = os.getenv('SMTP_FROM'), info['email'], company.replace('\n', ' ') + ': novidade da sua obra solar'
                    e.set_content(text)
                    with smtplib.SMTP(os.getenv('SMTP_HOST'), int(os.getenv('SMTP_PORT', '587')), timeout=16) as s:
                        s.starttls(context=ssl.create_default_context())
                        if os.getenv('SMTP_USER'):
                            s.login(os.getenv('SMTP_USER'), os.getenv('SMTP_PASSWORD', ''))
                        s.send_message(e)
                    result[m['id']] = ('enviada', '', '', text)
            except Exception:
                LOG.warning('Engenharia: mensagem não enviada, canal=%s', channel)
                result[m['id']] = ('falhou', 'O WhatsApp recusou o envio' if channel == 'whatsapp' else 'O e-mail não saiu', '', text)
        with Session() as d:
            row = d.scalar(select(Obra).where(Obra.id == pid).with_for_update())
            if not row:
                return 0
            st = json.loads(row.body)
            for m in st['messages']:
                if m['id'] in result:
                    m['status'], m['why'], ext, text = result[m['id']]
                    if m['status'] == 'enviada':
                        m.update(sentAt=utc().replace(microsecond=0).isoformat() + 'Z', channel=channel)
                        d.add(R(org_id=row.org_id, kind='messages', body=json.dumps({'content': text, 'leadId': lead_id, 'channel': 'WhatsApp' if channel == 'whatsapp' else 'E-mail', 'phone': info['phone'], 'direction': 'Enviada', 'status': 'Enviada', 'externalId': ext}, ensure_ascii=False)))
            row.body = json.dumps(st, ensure_ascii=False)
            d.commit()
        return sum(x[0] == 'enviada' for x in result.values())

    def run_tick(oid, force=False):
        """Lembretes, notícia de obra parada e obra nova. Só fala com cliente entre 8h e 20h."""
        hour = (utc() - timedelta(hours=3)).hour
        with Session() as d:
            if not g['paid_access'](d, oid) or not g['module_enabled'](d, oid, 'operations'):
                return 0
            made, touched = ensure(d, oid), []
            if not force and not 8 <= hour < 20:
                return len(made)
            for pid in list(d.scalars(select(Obra.id).where(Obra.org_id == oid))):
                row = d.scalar(select(Obra).where(Obra.id == pid).with_for_update())
                st, env = env_for(d, oid, row)
                if env['released'] and core.tick(st, env):
                    row.body = json.dumps(st, ensure_ascii=False)
                if any(m['status'] == 'fila' for m in st['messages']):
                    touched.append(pid)
                d.commit()
        for pid in touched:
            deliver(pid)
        return len(made)
    g['sv_eng_tick'] = run_tick
    g['sv_eng_deliver'] = deliver

    stop = threading.Event()

    @app.on_event('startup')
    def start_tick():
        if os.getenv('SV_ENG_TICK_ENABLED', '1') != '1':
            return
        stop.clear()

        def loop():
            while not stop.wait(600):
                try:
                    with Session() as d:
                        orgs = list(d.scalars(select(g['Org'].id)))
                except Exception:
                    LOG.warning('Engenharia: rotina automática indisponível agora.')
                    continue
                for oid in orgs:
                    if stop.is_set():
                        break
                    try:
                        run_tick(oid)
                    except Exception:
                        LOG.warning('Engenharia: rotina automática adiada para uma empresa.')
        threading.Thread(target=loop, daemon=True, name='sv-eng-tick').start()

    @app.on_event('shutdown')
    def stop_tick():
        stop.set()

    @app.middleware('http')
    async def on_admin_release(request: Request, call_next):
        """Assim que o administrativo libera, a obra nasce na engenharia e o cliente recebe o link."""
        response = await call_next(request)
        m = re.fullmatch(r'/api/sv26/admin/([^/]+)/release', request.url.path)
        if m and request.method == 'POST' and response.status_code == 200:
            def work():
                try:
                    t = admin_table('sv26_admin_cases')
                    with Session() as d:
                        oid = d.execute(select(t.c.org_id).where(t.c.id == m.group(1))).scalar()
                        made = ensure(d, oid) if oid and g['module_enabled'](d, oid, 'operations') else []
                    for pid in made:
                        deliver(pid)
                except Exception:
                    LOG.warning('Engenharia: a obra liberada entra na próxima verificação automática.')
            threading.Thread(target=work, daemon=True).start()
        return response

    # ---------- respostas ----------
    def mine(st, u):
        return bool({st['visit']['tech'], st['work']['team']} & {u.id, u.name, u.email} - {''})

    def summary(d, row, st, env, u):
        i, v = env['info'], core.view(st, env)
        out = {'id': row.id, 'name': i['name'], 'city': i['city'], 'address': i['address'], 'phone': i['phone'], 'kwp': i['kwp'], 'panels': i['panels'], 'inverter': i['inverter'], 'utility': st['grid']['utility'] or i['utility'], 'released': env['released'], 'manual': bool(st.get('manual')), 'leadId': env['proposal'].get('leadId') or '', 'created': st['created'],
               'view': {k: v[k] for k in ('phase', 'since', 'stuck', 'done', 'percent', 'next', 'todos', 'late', 'lateDays', 'hold', 'stats', 'forecast', 'linkAt')},
               'visit': {k: st['visit'][k] for k in ('status', 'date', 'time', 'tech', 'confirmed', 'ask', 'result', 'doneAt')}, 'project': {'owner': st['project']['owner'], 'due': st['project']['due'], 'art': st['project']['art'], 'approvedAt': st['project']['approvedAt'], 'docs': [sum(x['ok'] for x in v['docs']), len(v['docs'])]},
               'grid': {k: st['grid'][k] for k in ('protocol', 'sentAt', 'due', 'approvedAt', 'rejected', 'askedAt', 'askDue', 'inspectedAt', 'meterAt')} | {'owner': st['grid'].get('owner', ''), 'inspectionProtocol': st['grid'].get('inspectionProtocol', ''), 'inspectionDate': st['grid'].get('inspectionDate', ''), 'inspectionPending': bool(st['grid']['inspectionFails'] and not st['grid']['askedAt']), 'rounds': [{k: r[k] for k in ('sentAt', 'rejectedAt', 'reason')} for r in st['grid']['rounds']]},
               'goods': {k: st['goods'][k] for k in ('orderedAt', 'eta', 'shippedAt', 'carrier', 'tracking', 'receivedAt', 'issue')} | {'missing': sum(not x['have'] for x in st['goods']['items']), 'total': len(st['goods']['items']), 'supplier': st['goods']['supplier'] if u.role in MANAGERS else '', 'list': [{k: x[k] for k in ('id', 'name', 'qty', 'unit', 'have')} for x in st['goods']['items']] if not v['done']['materiais'] else []},
               'work': {k: st['work'][k] for k in ('date', 'days', 'team', 'confirmed', 'ask', 'startedAt', 'finishedAt')} | {'checks': len(st['work']['checks'])},
               'asks': sum(not a['doneAt'] for a in st['asks']), 'questions': sum(not q['answer'] for q in st['questions']),
               'ready': [], 'link': ''}
        if u.role in MANAGERS:
            out['ready'] = [{k: m[k] for k in ('id', 'text', 'at')} for m in st['messages'] if m['status'] in ('fila', 'falhou')]
            out['link'] = link_path(d, row)
        return out

    def full(d, u, row, st=None, env=None):
        if st is None:
            st, env = env_for(d, u.org_id, row, u)
        view, out = core.view(st, env), json.loads(json.dumps(st))
        info = {k: v for k, v in env['info'].items() if k != 'materials'}
        out.pop('manual', None)
        manager = u.role in MANAGERS
        if not manager or not g['sv351_can_cost'](u):
            out['goods']['amount'] = ''
        h = env['handoff']
        for m in out['messages']:
            if m['status'] == 'enviando':
                m['status'] = 'fila'
        base = {'id': row.id, 'manual': bool(st.get('manual')), 'released': env['released'], 'info': info, 'state': out, 'view': view, 'files': env['files'], 'link': link_path(d, row)}
        lead_id = env['proposal'].get('leadId') or (st.get('manual') or {}).get('leadId')
        study = d.get(g['PlatformConfig'], f'solar-study:{u.org_id}:{lead_id}') if lead_id else None
        if study:
            saved = json.loads(study.value)
            layout = saved.get('layout') or {}
            if layout.get('shapes'):
                base['surveyStudy'] = {'revision': saved['revision'], 'faces': [
                    {k: face.get(k, 0) for k in ('points', 'tilt', 'azimuth')}
                    for face in layout['shapes'] if face['kind'] == 'roof']}
                if manager:
                    base['study'] = {k: val for k, val in layout.items() if k != 'photo'}
        if manager:
            base['utilityRules'] = core.utility_rules(st, env)
        if not manager:
            info.pop('email', None)
            info.pop('units', None)
            out['messages'] = []
            base['files'] = [f for f in base['files'] if not f['cat'].startswith('grid_')]
            return base
        profile = admin_profile(d, h.get('contracts')) if h.get('contracts') else {}
        purchase = d.scalar(select(R).where(R.org_id == u.org_id, R.kind == 'purchases', R.id == (st.get('records') or {}).get('purchases', '')))
        px = json.loads(purchase.body) if purchase else {}
        old = Base.metadata.tables['sv_operations_files']
        return base | {'client': core.client(st, env), 'contractId': h.get('contracts'), 'leadId': lead_id, 'cpf': profile.get('cpf', ''), 'adminDocs': [k for k in env['admin']],
                       'purchase': {'id': purchase.id, 'transactionId': px.get('transactionId', ''), 'amount': px.get('amount', '')} if purchase and g['sv351_can_cost'](u) else None,
                       'oldFiles': [{'id': x.id, 'name': x.name, 'cat': x.category} for x in d.execute(select(old.c.id, old.c.name, old.c.category).where(old.c.org_id == u.org_id, old.c.proposal_id == row.id))]}

    def channels(d, oid):
        return {'whatsapp': bool(autosend() and g['read_secret'](d, oid, 'whatsapp_token') and g['read_secret'](d, oid, 'whatsapp_phone_id')), 'email': bool(autosend() and os.getenv('SMTP_HOST') and os.getenv('SMTP_FROM')), 'address': bool(os.getenv('PUBLIC_BASE_URL'))}

    def load(d, u, pid, lock=False):
        role(u, MANAGERS | {'technician'})
        q = select(Obra).where(Obra.id == pid, Obra.org_id == u.org_id)
        row = d.scalar(q.with_for_update().execution_options(populate_existing=True) if lock else q)
        if not row or (u.role == 'technician' and not mine(json.loads(row.body), u)):
            raise HTTPException(404, 'Obra não encontrada.')
        return row

    @app.get('/api/eng')
    def board(c=Depends(ctx)):
        d, u, _ = c
        role(u, MANAGERS | {'technician'})
        oid = u.org_id
        ensure(d, oid)
        rows = list(d.scalars(select(Obra).where(Obra.org_id == oid)))
        if u.role == 'technician':
            rows = [r for r in rows if mine(json.loads(r.body), u)]
        maps = handoffs(d, oid)
        proposals = rows_by_id(d, oid, 'proposals', [r.id for r in rows])
        cache = {'handoffs': maps, 'proposals': proposals, 'leads': rows_by_id(d, oid, 'leads', list({p.get('leadId') for p in proposals.values()})), 'docs': admin_docs(d, oid, {h['contracts'] for h in maps.values()}), 'files': files_of(d, oid), 'settings': settings(d, oid), 'company': company_name(d, oid)}
        out = [summary(d, r, *env_for(d, oid, r, u, cache=cache), u) for r in rows if r.id in proposals or json.loads(r.body).get('manual')]
        have = {r.id for r in rows}
        waiting = sum(pid not in have for pid in maps) if u.role in MANAGERS else 0
        team = [{'name': x.name, 'role': x.role} for x in d.scalars(select(User).where(User.org_id == oid, User.active == 'true').order_by(User.name)) if x.role in MANAGERS | {'technician'}]
        suppliers = [{k: str(x.get(k) or '')[:120] for k in ('name', 'phone', 'email')} for x in (json.loads(b) for b in d.scalars(select(R.body).where(R.org_id == oid, R.kind == 'suppliers').limit(300))) if x.get('name')] if u.role in MANAGERS else []
        if u.role == 'technician':
            cache['settings'] = {**cache['settings'], 'contacts': [], 'utilities': []}
        d.commit()
        return {'obras': out, 'waiting': waiting, 'suppliers': suppliers, 'settings': cache['settings'], 'team': team, 'channels': channels(d, oid)}

    @app.get('/api/eng-settings')
    def get_settings(c=Depends(ctx)):
        d, u, _ = c
        role(u, MANAGERS)
        out = {'settings': settings(d, u.org_id), 'channels': channels(d, u.org_id), 'agendas': agendas(d, u.org_id)}
        d.commit()
        return out

    @app.put('/api/eng-settings')
    def put_settings(body: dict = Body(...), c=Depends(ctx)):
        d, u, _ = c
        role(u, MANAGERS)
        if len(json.dumps(body)) > 60000:
            raise HTTPException(422, 'Configuração muito longa.')
        value = core.settings(body)
        d.merge(Setting(org_id=u.org_id, body=json.dumps(value, ensure_ascii=False)))
        audit(d, u, u.org_id, 'engineering.settings', {})
        d.commit()
        out = {'settings': value, 'channels': channels(d, u.org_id), 'agendas': agendas(d, u.org_id)}
        d.commit()
        return out

    @app.post('/api/eng', status_code=201)
    def new_obra(later: BackgroundTasks, body: dict = Body(...), c=Depends(ctx)):
        """Obra criada na mão: visita antes de vender, cliente antigo ou obra que já estava em andamento."""
        d, u, _ = c
        role(u, MANAGERS)
        if len(json.dumps(body)) > 8000:
            raise HTTPException(422, 'Dados inválidos.')
        try:
            info = core.manual(body)
            lead = rows_by_id(d, u.org_id, 'leads', [info['leadId']]).get(info['leadId'])
            info['leadId'] = info['leadId'] if lead else ''
            env = {'today': g['business_day'](), 'now': utc().replace(microsecond=0).isoformat() + 'Z', 'by': u.name, 'role': u.role, 'who': 'team', 'settings': settings(d, u.org_id), 'files': [], 'admin': {}, 'info': {**info, 'company': company_name(d, u.org_id)}}
            st = core.begin(env, core.S(body.get('start'), 20) or 'visita')
            if st['phase'] == 'visita' and body.get('date'):
                core.act(st, 'visit.schedule', body, env)
            if st['phase'] == 'instalacao' and body.get('date'):
                core.act(st, 'work.schedule', {'date': body.get('date'), 'days': body.get('days') or 1, 'team': body.get('team')}, env)
        except core.EngError as e:
            raise HTTPException(409, str(e)) from None
        st['manual'] = info
        pid, nonce = str(uuid.uuid4()), secrets.token_hex(8)
        row = Obra(id=pid, org_id=u.org_id, body=json.dumps(st, ensure_ascii=False), nonce=nonce, digest=digest(token(d, pid, nonce)), updated=utc())
        d.add(row)
        audit(d, u, u.org_id, 'engineering.create', {'id': pid})
        d.flush()
        out = full(d, u, row)
        d.commit()
        if queued(st):
            later.add_task(deliver, pid)
        for kind, day in (('visita', st['visit']['date']), ('instalacao', st['work']['date'])):
            if day:
                later.add_task(invite, pid, kind)
        return out

    @app.patch('/api/eng/{pid}')
    def edit_obra(pid: str, body: dict = Body(...), c=Depends(ctx)):
        d, u, _ = c
        role(u, MANAGERS)
        row = load(d, u, pid, True)
        st = json.loads(row.body)
        if not st.get('manual'):
            raise HTTPException(409, 'Os dados desta obra vêm da venda. Altere no cadastro do cliente.')
        if len(json.dumps(body)) > 8000:
            raise HTTPException(422, 'Dados inválidos.')
        try:
            st['manual'] = core.manual({**st['manual'], **body, 'leadId': st['manual'].get('leadId')})
        except core.EngError as e:
            raise HTTPException(409, str(e)) from None
        row.body = json.dumps(st, ensure_ascii=False)
        audit(d, u, u.org_id, 'engineering.edit', {'id': pid})
        d.flush()
        out = full(d, u, row)
        d.commit()
        return out

    @app.delete('/api/eng/{pid}')
    def drop_obra(pid: str, c=Depends(ctx)):
        d, u, _ = c
        role(u, MANAGERS)
        row = load(d, u, pid, True)
        if not json.loads(row.body).get('manual'):
            raise HTTPException(409, 'Esta obra veio de uma venda. Para parar, use Parar a obra.')
        for f in d.scalars(select(EngFile).where(EngFile.org_id == u.org_id, EngFile.obra_id == pid)):
            d.delete(f)
        d.delete(row)
        audit(d, u, u.org_id, 'engineering.delete', {'id': pid})
        d.commit()
        return {'ok': True}

    @app.get('/api/eng/{pid}')
    def detail(pid: str, c=Depends(ctx)):
        d, u, _ = c
        out = full(d, u, load(d, u, pid))
        d.commit()
        return out

    def apply(d, oid, row, u, name, data, who='team'):
        st, env = env_for(d, oid, row, u, who)
        if not env['released'] and who == 'team' and name not in ('answer', 'message.sent', 'message.drop', 'mute'):
            raise HTTPException(409, 'Aguarde a liberação administrativa da obra.')
        try:
            core.act(st, name, data, env)
            if name == 'visit.save' and isinstance(data.get('fields'), dict) and 'match' in data['fields']:
                lead = env['proposal'].get('leadId') or (st.get('manual') or {}).get('leadId')
                saved = d.get(g['PlatformConfig'], f'solar-study:{oid}:{lead}') if lead else None
                revision = json.loads(saved.value)['revision'] if saved else 0
                if st['visit']['fields']['match'] == 'Confere' and (not revision or data.get('revision') != revision):
                    raise HTTPException(409, 'Abra novamente a visita para conferir a versão atual do estudo.')
                st['visit']['fields']['checkedRevision'] = revision
        except core.EngError as e:
            raise HTTPException(409, str(e)) from None
        sync(d, oid, row.id, st, env)
        row.body = json.dumps(st, ensure_ascii=False)
        row.updated = utc()
        return st, env

    def queued(st):
        return any(m['status'] == 'fila' for m in st['messages'])

    @app.post('/api/eng/{pid}/act')
    def act(pid: str, later: BackgroundTasks, body: dict = Body(...), c=Depends(ctx)):
        d, u, _ = c
        row, name = load(d, u, pid, True), str(body.get('action') or '')
        data = body.get('data') or {}
        if not isinstance(data, dict) or len(json.dumps(data)) > 140000:
            raise HTTPException(422, 'Dados inválidos.')
        st, env = apply(d, u.org_id, row, u, name, data)
        audit(d, u, u.org_id, 'engineering.' + name[:30], {'id': pid})
        out = full(d, u, row, st, env)
        d.commit()
        if queued(st):
            later.add_task(deliver, pid)
        if name in ('visit.schedule', 'work.schedule'):
            later.add_task(invite, pid, 'visita' if name == 'visit.schedule' else 'instalacao')
        return out

    async def store(d, oid, pid, file, cat, client, by, limit=MAX_FILES):
        if cat not in CATS:
            raise HTTPException(422, 'Tipo de arquivo desconhecido.')
        if (d.scalar(select(func.count()).select_from(EngFile).where(EngFile.obra_id == pid)) or 0) >= limit:
            raise HTTPException(409, 'Limite de arquivos desta obra atingido.')
        raw = await file.read(15 * 1024 * 1024 + 1)
        if len(raw) > 15 * 1024 * 1024:
            raise HTTPException(413, 'O arquivo passa de 15 MB.')
        if raw.startswith(b'%PDF-'):
            mime = 'application/pdf'
        else:
            raw, mime = photo(raw), 'image/jpeg'
        name = (file.filename or 'arquivo').replace(chr(92), '/').split('/')[-1][:150]
        x = EngFile(id=str(uuid.uuid4()), org_id=oid, obra_id=pid, cat=cat, name=name, mime=mime, client=int(client or cat in CLIENT_CATS), by=by, content=raw, created=utc())
        d.add(x)
        d.flush()
        return x

    @app.post('/api/eng/{pid}/files', status_code=201)
    async def upload(pid: str, cat: str = Form(...), client: str = Form(default=''), file: UploadFile = File(...), c=Depends(ctx)):
        d, u, _ = c
        row = load(d, u, pid)
        if cat.startswith('grid_'):
            role(u, MANAGERS)
        x = await store(d, u.org_id, pid, file, cat, client == '1' and cat != 'grid_identity', u.name)
        audit(d, u, u.org_id, 'engineering.file', {'id': pid, 'cat': cat})
        out = full(d, u, row)
        d.commit()
        return out | {'fileId': x.id}

    def serve(x):
        return Response(x.content, media_type=x.mime, headers={'Content-Disposition': "inline; filename*=UTF-8''" + quote(x.name), 'X-Content-Type-Options': 'nosniff', 'Content-Security-Policy': "default-src 'none'; sandbox"})

    def one_file(d, oid, pid, fid):
        x = d.get(EngFile, fid)
        if not x or x.org_id != oid or x.obra_id != pid:
            raise HTTPException(404, 'Arquivo não encontrado.')
        return x

    @app.get('/api/eng/{pid}/files/{fid}')
    def download(pid: str, fid: str, c=Depends(ctx)):
        d, u, _ = c
        load(d, u, pid)
        x = one_file(d, u.org_id, pid, fid)
        if x.cat.startswith('grid_'):
            role(u, MANAGERS)
        return serve(x)

    @app.patch('/api/eng/{pid}/files/{fid}')
    def share_file(pid: str, fid: str, body: dict = Body(...), c=Depends(ctx)):
        d, u, _ = c
        role(u, MANAGERS)
        row = load(d, u, pid)
        x = one_file(d, u.org_id, pid, fid)
        x.client = int(bool(body.get('client')) and x.cat != 'grid_identity')
        d.flush()
        out = full(d, u, row)
        d.commit()
        return out

    @app.delete('/api/eng/{pid}/files/{fid}')
    def drop_file(pid: str, fid: str, c=Depends(ctx)):
        d, u, _ = c
        row = load(d, u, pid, True)
        x, st = one_file(d, u.org_id, pid, fid), json.loads(row.body)
        if u.role == 'technician' and x.by != u.name:
            raise HTTPException(403, 'Só a gestão apaga arquivos de outra pessoa.')
        done, cat = core.done(st), x.cat
        if done['visita'] and cat in {p['id'] for p in core.FLOW['surveyPhotos']} or done['projeto'] and cat.startswith('doc_') or done['instalacao'] and cat in {p['id'] for p in core.FLOW['installPhotos']}:
            raise HTTPException(409, 'Esta etapa já foi concluída. Reabra a etapa para trocar o arquivo.')
        for q in st['diary']:
            q['files'] = [f for f in q['files'] if f != fid]
        row.body = json.dumps(st, ensure_ascii=False)
        d.delete(x)
        audit(d, u, u.org_id, 'engineering.file_delete', {'id': pid, 'cat': cat})
        d.flush()
        out = full(d, u, row)
        d.commit()
        return out

    @app.post('/api/eng/{pid}/link')
    def new_link(pid: str, c=Depends(ctx)):
        d, u, _ = c
        role(u, MANAGERS)
        row = load(d, u, pid, True)
        row.nonce = secrets.token_hex(8)
        row.digest = digest(token(d, pid, row.nonce))
        audit(d, u, u.org_id, 'engineering.link', {'id': pid})
        out = full(d, u, row)
        d.commit()
        return out

    # ---------- acompanhamento do cliente (link público, sem login) ----------
    def visitor(d, req, lock=False):
        t = req.headers.get('x-obra-token', '')
        q = select(Obra).where(Obra.digest == digest(t))
        row = d.scalar(q.with_for_update().execution_options(populate_existing=True) if lock else q) if 30 <= len(t) <= 80 else None
        if not row or not g['paid_access'](d, row.org_id) or not g['module_enabled'](d, row.org_id, 'operations'):
            raise HTTPException(401, 'Este link não está mais ativo. Peça um novo para a empresa.')
        end = json.loads(row.body).get('doneAt')
        if end and core.diff(end, g['business_day']()) > 180:
            raise HTTPException(401, 'O acompanhamento desta obra foi encerrado.')
        return row

    def public_view(d, row, st=None, env=None):
        if st is None:
            st, env = env_for(d, row.org_id, row, who='client')
        brand = g['v16_brand'](d, row.org_id) or {}
        return core.client(st, env) | {'color': brand.get('color') or '', 'logo': brand.get('logo') or '', **after_sale(d, row, st, env)}

    def after_sale(d, row, st, env):
        """O que só o portal antigo mostrava: contrato assinado e geração da usina. O mesmo link serve depois da obra pronta."""
        lead, out = env['proposal'].get('leadId') or (st.get('manual') or {}).get('leadId'), {}
        cid = env['handoff'].get('contracts')
        for r in d.scalars(select(R).where(R.org_id == row.org_id, R.kind == 'contracts').order_by(R.created)):
            x = json.loads(r.body)
            if (r.id == cid or x.get('proposalId') == row.id) and x.get('status') not in ('Rascunho', 'Cancelado'):
                out['contract'] = {'number': str(x.get('number') or ''), 'status': str(x.get('status') or ''), 'signedAt': str(x.get('signedAt') or '')[:10]}
        pid = linked(d, row.org_id, row.id, 'plants', (st.get('records') or {}).get('plants'))
        if pid and st['doneAt']:
            Reading, floor = g['PlantReading'], (utc() - timedelta(days=30)).date().isoformat()
            days = list(d.scalars(select(Reading).where(Reading.org_id == row.org_id, Reading.plant_id == pid, Reading.day >= floor).order_by(Reading.day)))
            body = json.loads(d.get(R, pid).body)
            if days:
                out['energy'] = {'days': len(days), 'total': round(sum(x.generated_kwh for x in days), 1), 'last': days[-1].generated_kwh, 'lastDay': days[-1].day}
            elif body.get('lastGenerationKwh') not in (None, ''):
                out['energy'] = {'days': 1, 'total': 0, 'last': float(body['lastGenerationKwh']), 'lastDay': ''}
            if env['proposal'].get('leadId') or lead:
                out['plant'] = True
        return out

    def lead_links(d, oid, lid):
        """Links das obras de um cliente. O portal antigo usa isto para levar quem já tem um link enviado até a página única."""
        out = []
        for row in d.scalars(select(Obra).where(Obra.org_id == oid).order_by(Obra.updated.desc())):
            st = json.loads(row.body)
            if (st.get('manual') or {}).get('leadId') == lid or rows_by_id(d, oid, 'proposals', [row.id]).get(row.id, {}).get('leadId') == lid:
                st, env = env_for(d, oid, row, who='client')
                out.append({'name': env['info']['name'], 'city': env['info']['city'], 'path': link_path(d, row)})
        return out
    g['sv_eng_lead_links'] = lead_links

    @app.get('/acompanhar')
    def track_page():
        return FileResponse(g['ROOT'] / 'static' / 'acompanhar.html', headers={'Cache-Control': 'no-store', 'Referrer-Policy': 'no-referrer'})

    @app.get('/api/acompanhar')
    def track(req: Request, d=Depends(db)):
        return public_view(d, visitor(d, req))

    @app.post('/api/acompanhar/act')
    def track_act(req: Request, body: dict = Body(...), d=Depends(db)):
        row = visitor(d, req, True)
        public_limit(req, row.id)
        name, data = str(body.get('action') or ''), body.get('data') or {}
        if not isinstance(data, dict) or len(json.dumps(data)) > 6000:
            raise HTTPException(422, 'Dados inválidos.')
        st = json.loads(row.body)
        if name == 'ask.done' and any(a['id'] == data.get('id') and a['kind'] == 'arquivo' for a in st['asks']):
            raise HTTPException(422, 'Envie o arquivo pedido.')
        st, env = apply(d, row.org_id, row, None, name, data, 'client')
        out = public_view(d, row, st, env)
        d.commit()
        return out

    @app.post('/api/acompanhar/files', status_code=201)
    async def track_file(req: Request, ask: str = Form(...), file: UploadFile = File(...), d=Depends(db)):
        row = visitor(d, req, True)
        public_limit(req, row.id)
        a = next((x for x in json.loads(row.body)['asks'] if x['id'] == ask and x['kind'] == 'arquivo' and not x['doneAt']), None)
        if not a:
            raise HTTPException(409, 'Este item já foi resolvido.')
        await store(d, row.org_id, row.id, file, 'cliente', True, 'Cliente')
        st, env = apply(d, row.org_id, row, None, 'ask.done', {'id': ask}, 'client')
        out = public_view(d, row, st, env)
        d.commit()
        return out

    @app.get('/api/acompanhar/files/{fid}')
    def track_download(fid: str, req: Request, d=Depends(db)):
        row = visitor(d, req)
        x = one_file(d, row.org_id, row.id, fid)
        shown = {f for q in json.loads(row.body)['diary'] if q['client'] for f in q['files']}
        if x.cat == 'grid_identity' or (not x.client and fid not in shown):
            raise HTTPException(404, 'Arquivo não encontrado.')
        return serve(x)
