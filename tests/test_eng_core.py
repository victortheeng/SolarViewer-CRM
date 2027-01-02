"""As regras da engenharia existem em dois lugares (servidor e navegador). O mesmo roteiro precisa dar o mesmo resultado."""
import copy, json, random, shutil, subprocess, sys
from pathlib import Path
import pytest
ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT))
import eng_core as C

INFO = {'name': 'Maria Souza', 'phone': '81999990000', 'city': 'Olinda', 'address': 'Rua A, 10', 'kwp': 6.2, 'panels': 10, 'inverter': 'Inversor 5 kW', 'utility': 'Neoenergia PE', 'beneficiaries': 1, 'company': 'Solar PE',
        'materials': [{'name': 'Módulo 620 W', 'qty': 10}, {'name': 'Inversor 5 kW', 'qty': 1, 'have': True}]}
ENV = {'info': INFO, 'admin': {'roof': True}}
SURVEY = {'roof': 'Cerâmico', 'structure': 'Madeira', 'shadow': 'Nenhuma', 'entry': 'Bifásico', 'breaker': '50', 'cable': 10, 'distRoof': '12,5', 'distPanel': 10}


def files(*cats, client=()):
    return [{'id': 'f' + str(i), 'cat': c, 'name': c + '.jpg', 'mime': 'image/jpeg', 'client': c in client} for i, c in enumerate(cats)]


PHOTOS = [p['id'] for p in C.FLOW['surveyPhotos']]
DOCS = ['doc_' + d['id'] for d in C.FLOW['projectDocs']]
WORK = [p['id'] for p in C.FLOW['installPhotos']]
ALL = files(*PHOTOS, *DOCS, *WORK, client=DOCS[:1])


def s(day, action, data=None, **k):
    return {'today': f'2026-03-{day:02d}', 'action': action, 'data': data or {}, **k}


HAPPY = [
    {'today': '2026-03-02', 'op': 'create'}, s(2, 'visit.schedule', {'date': '2026-03-04', 'time': '09:00', 'tech': 'Beto'}), s(2, 'visit.other', {'text': 'Só à tarde'}, who='client'),
    s(2, 'visit.schedule', {'date': '2026-03-04', 'time': '14:00', 'tech': 'Beto'}), s(2, 'visit.confirm', who='client'), {'today': '2026-03-03', 'op': 'tick'}, {'today': '2026-03-03', 'op': 'tick'},
    s(4, 'visit.route', role='technician'), s(4, 'visit.save', {'fields': SURVEY}, role='technician'), s(4, 'visit.fix', {'text': 'Trocar disjuntor geral', 'who': 'cliente'}), s(4, 'visit.finish'),
    s(4, 'visit.finish', role='technician', files=ALL), s(5, 'project.approve'), s(5, 'project.art', {'status': 'Aguardando pagamento', 'number': 'PE123', 'due': '2026-03-09'}), s(5, 'project.save', {'owner': 'Lia', 'uc': '700'}),
    s(6, 'project.approve', files=ALL), s(6, 'grid.send', {'protocol': 'P-1'}, files=ALL), s(10, 'grid.reject', {'reason': 'Diagrama unifilar', 'note': 'Falta DPS'}, files=ALL), s(11, 'grid.send', {'protocol': 'P-2'}, files=ALL),
    s(12, 'goods.order', {'eta': '2026-03-18', 'supplier': 'Dist', 'amount': '12500,50'}, files=ALL), s(13, 'goods.ship', {'carrier': 'Trans', 'tracking': 'BR1'}, files=ALL), s(18, 'goods.receive', {'issue': 'Um módulo quebrado'}, files=ALL),
    s(19, 'goods.receive', files=ALL), s(19, 'work.schedule', {'date': '2026-03-23', 'days': 2, 'team': 'Equipe 1'}, files=ALL), s(20, 'grid.approve', files=ALL), s(20, 'question', {'text': 'Preciso estar em casa?'}, who='client', files=ALL),
    s(20, 'answer', {'id': 'x', 'text': 'Sim'}, files=ALL), {'today': '2026-03-22', 'op': 'tick'}, s(23, 'work.route', files=ALL), s(23, 'work.start', files=ALL),
    *[s(23, 'work.check', {'id': c['id']}, files=ALL) for c in C.FLOW['installChecks']], s(24, 'work.finish', files=ALL), s(24, 'work.save', {'serial': 'SN1', 'groundOhm': '4,2'}, files=ALL),
    s(24, 'diary.add', {'text': 'Módulos no lugar', 'client': True, 'files': ['f0', 'zz']}, files=ALL), s(24, 'work.finish', {'signedBy': 'Maria', 'signature': 'data:image/png;base64,AAAA'}, files=ALL),
    s(24, 'grid.ask', files=ALL), s(26, 'grid.inspect', {'ok': False, 'reason': 'Placa de advertência faltando'}, files=ALL), s(27, 'grid.ask', files=ALL), s(30, 'grid.inspect', {'ok': True}, files=ALL), s(31, 'grid.meter', files=ALL), s(31, 'rate', {'stars': 5, 'text': 'Ótimo'}, who='client', files=ALL)]


def play(run):
    base = {**run['env'], 'settings': C.settings(run.get('settings'))}
    st, rows = None, []
    for q in run['steps']:
        env = {**base, 'today': q['today'], 'now': q['today'] + 'T12:00:00Z', 'by': q.get('by') or 'Ana', 'who': q.get('who') or 'team', 'role': q.get('role') or 'owner', 'files': q.get('files') or []}
        error = ''
        try:
            if q.get('op') == 'create':
                st = C.create(env)
            elif q.get('op') == 'adopt':
                st = C.adopt(C.create(env), env, q['old'])
            elif q.get('op') == 'begin':
                env['info'] = base['info'] = {**base['info'], **C.manual(q['data'])}
                st = C.begin(env, q['start'])
            elif q.get('op') == 'tick':
                C.tick(st, env)
            else:
                st = C.act(copy.deepcopy(st), q['action'], q['data'], env)
        except C.EngError as e:
            error = str(e)
        rows.append({'error': error, 'state': copy.deepcopy(st), 'view': C.view(st, env), 'client': C.client(st, env)})
    return rows


def both(runs):
    if not shutil.which('node'):
        pytest.skip('node indisponível')
    r = subprocess.run(['node', str(ROOT / 'tests' / 'eng_core_runner.js')], input=json.dumps(runs), capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    js, py = json.loads(r.stdout), json.loads(json.dumps([play(x) for x in runs]))
    for i, (a, b) in enumerate(zip(js, py)):
        for n, (p, q) in enumerate(zip(a, b)):
            assert p == q, (i, n, runs[i]['steps'][n])
    return py


def test_full_journey_matches_in_browser_and_server():
    rows = both([{'env': ENV, 'steps': HAPPY}])[0]
    errors = {HAPPY[i].get('action'): r['error'] for i, r in enumerate(rows) if r['error']}
    # visita sem fotos, projeto sem documentos, dúvida inexistente e instalação sem série são barradas
    assert set(errors) == {'visit.finish', 'project.approve', 'answer', 'work.finish'}
    assert 'Foto: Padrão de entrada' in errors['visit.finish'] and 'Telhado onde' not in errors['visit.finish']
    end = rows[-1]
    assert end['state']['phase'] == 'ligada' and end['view']['percent'] == 100 and end['client']['finished'] and end['client']['rating']['stars'] == 5
    assert end['view']['stats']['firstPass'] is False and end['view']['stats']['rounds'] == 2 and end['view']['stats']['opinion'] == 14
    keys = [m['key'] for m in end['state']['messages']]
    assert keys.count('visita_lembrete') == 1 and keys.count('instalacao_lembrete') == 1 and 'pendencia' in keys and keys[-1] == 'usina_ligada'
    items = {i['name']: i['qty'] for i in end['state']['goods']['items']}
    assert items['Cabo solar CC, vermelho e preto (estimado pela visita)'] == 28 and items['Cabo CA, percurso até o quadro (estimado pela visita)'] == 11



def test_installation_waits_for_grid_approval_in_browser_and_server():
    steps = copy.deepcopy(HAPPY[:next(i for i,q in enumerate(HAPPY) if q.get('action') == 'grid.approve')])
    before = len(steps)
    steps.extend([s(19, 'work.route', files=ALL), s(19, 'work.start', files=ALL),
                  s(19, 'grid.reject', {'reason': 'Diagrama unifilar'}, files=ALL),
                  s(19, 'work.start', files=ALL),
                  s(20, 'grid.send', {'protocol': 'P-3'}, files=ALL),
                  s(20, 'grid.approve', files=ALL), s(23, 'work.route', files=ALL), s(23, 'work.start', files=ALL)])
    rows = both([{'env': ENV, 'steps': steps}])[0]
    for i in (before, before+1, before+3):
        assert 'parecer aprovado' in rows[i]['error']
        assert not rows[i]['state']['work']['startedAt'] and not rows[i]['state']['work']['route']
    assert rows[-1]['state']['work']['startedAt'] == '2026-03-23'
    assert not any(r['error'] for r in rows[before+4:])


def test_client_sees_a_date_for_every_step_and_delays_push_the_rest():
    rows = both([{'env': ENV, 'steps': HAPPY}])[0]
    order = ['visita', 'projeto', 'instalacao', 'vistoria', 'ligada']  # a data marcada da instalação pode vir antes da resposta da concessionária
    for q, r in zip(HAPPY, rows):
        steps = {x['id']: x for x in r['client']['steps']}
        for x in steps.values():
            assert x['date'] if x['state'] == 'feito' else x['plan'] >= q['today'], (q, x)
        left = [steps[k]['plan'] for k in order if steps[k]['state'] != 'feito']
        assert left == sorted(left), (q, left)
    first = {x['id']: x for x in rows[1]['client']['steps']}
    assert first['visita'] | {'about': '', 'parts': []} == {'id': 'visita', 'name': 'Visita técnica', 'about': '', 'state': 'agora', 'date': '', 'plan': '2026-03-04', 'set': True, 'parts': []}
    assert first['projeto']['plan'] == '2026-03-09' and not first['projeto']['set']
    assert [p['done'] for p in first['visita']['parts']] == [True, False]
    late = both([{'env': ENV, 'steps': [{'today': '2026-03-02', 'op': 'create'}, {'today': '2026-03-20', 'op': 'tick'}]}])[0]
    assert late[1]['client']['finish'] > late[0]['client']['finish'] and late[1]['client']['when'] == '2026-03-24'
    held = both([{'env': ENV, 'steps': [{'today': '2026-03-02', 'op': 'create'}, s(3, 'hold', {'reason': 'Falta pagamento'})]}])[0][1]['client']
    assert held['paused'] and held['finish'] == '' and not any(x['plan'] for x in held['steps']) and 'pagamento' not in json.dumps(held)


def test_project_can_start_by_hand_at_any_step():
    data = {'name': 'Rita Alves', 'phone': '(81) 98888-1111', 'city': 'Recife', 'kwp': '5,4', 'panels': 9, 'inverter': '5 kW'}
    rows = both([{'env': ENV, 'steps': [{'today': '2026-03-05', 'op': 'begin', 'start': k, 'data': data}, s(6, 'link.send', {'manual': True})]} for k in ('visita', 'projeto', 'parecer', 'instalacao')])
    assert [r[0]['state']['phase'] for r in rows] == ['visita', 'projeto', 'parecer', 'instalacao']
    assert [i['name'] for i in rows[0][0]['state']['goods']['items']] == ['Módulo solar', 'Inversor 5 kW']
    # etapa feita antes não ganha data inventada, e o link reenviado fica como enviado uma vez só
    old = rows[3][1]['client']['steps']
    assert [x['state'] for x in old[:4]] == ['feito'] * 4 and not any(x['date'] or x['parts'] for x in old[:4])
    assert [m['status'] for m in rows[0][1]['state']['messages']] == ['desligada', 'enviada'] and rows[0][1]['view']['linkAt'] == '2026-03-06'
    for bad in ({'name': 'A', 'phone': '123'}, {'name': ' '}):
        with pytest.raises(C.EngError):
            C.manual(bad)


def test_client_never_receives_internal_data():
    rows = both([{'env': ENV, 'steps': HAPPY}])[0]
    for r in rows:
        text = json.dumps(r['client'], ensure_ascii=False)
        for secret in ('12500', 'Falta DPS', 'Diagrama unifilar', 'Um módulo quebrado', '81999990000', 'Rua A', 'P-1', 'SN1', 'Souza'):
            assert secret not in text


def test_adopting_old_projects():
    olds = [{}, {'engineering': {'status': 'Em elaboração', 'technicalOwner': 'Lia', 'deadline': '2026-03-20'}},
            {'engineering': {'status': 'Aprovado', 'utility': 'Neo'}, 'homologations': {'protocol': 'X', 'submitted': '2026-02-20', 'approved': '2026-03-01', 'inspection': '2026-03-02', 'meterChange': '2026-03-02'}, 'installations': {'status': 'Concluída', 'start': '2026-02-25', 'owner': 'Eq'}, 'received': True}]
    rows = both([{'env': ENV, 'steps': [{'today': '2026-03-05', 'op': 'adopt', 'old': o}, s(6, 'visit.schedule', {'date': '2026-03-09'})]} for o in olds])
    assert [r[0]['state']['phase'] for r in rows] == ['visita', 'projeto', 'ligada']


def test_random_use_never_breaks_and_matches():
    rnd, runs = random.Random(7), []
    names, cnames = list(C.TEAM), list(C.CLIENT)
    pool = {'date': ['2026-03-01', '2026-03-10', '2026-04-20', 'x', None], 'time': ['08:30', '9'], 'tech': ['Beto'], 'text': ['oi', '', 'x' * 700], 'who': ['cliente', 'empresa'], 'status': C.FLOW['artStatus'] + ['?'], 'due': ['2026-03-12', ''],
            'protocol': ['1', ''], 'reason': C.FLOW['rejectReasons'][:2] + C.FLOW['inspectionReasons'][:2] + ['?'], 'ok': [True, False], 'name': ['Cabo'], 'qty': ['2,5', 0, 3, 'a'], 'eta': ['2026-04-30', '2026-02-01'], 'issue': ['', '', 'quebrou'],
            'days': [1, 2, '3', 0, 1.5], 'force': [True, False], 'client': [True, False], 'stars': [5, 0, '4'], 'kind': ['arquivo', 'ok'], 'serial': ['S1'], 'fields': [SURVEY, {'roof': '?'}, {'zz': 1}, {'breaker': -1}], 'signature': ['', 'data:image/png;base64,AA', 'x'], 'signedBy': ['Maria', ''], 'amount': ['', '10'], 'files': [['f1'], 'x']}
    for _ in range(60):
        steps = copy.deepcopy(HAPPY[:rnd.randint(1, len(HAPPY))])
        day = int(steps[-1]['today'][-2:])
        for _ in range(70):
            if rnd.random() < .12:
                day = min(31, day + rnd.randint(1, 4))
            who = 'client' if rnd.random() < .15 else 'team'
            name = rnd.choice(cnames if who == 'client' else names)
            data = {k: rnd.choice(v) for k, v in pool.items() if rnd.random() < .75}
            data['id'] = rnd.choice([rnd.choice(C.FLOW['installChecks'])['id'], rnd.choice(C.FLOW['projectDocs'])['id'], 'n' + str(rnd.randint(1, 60))])
            steps.append({'today': f'2026-03-{day:02d}', 'op': 'tick'} if rnd.random() < .08 else s(day, name, data, who=who, role=rnd.choice(['owner', 'owner', 'technician']), files=ALL if rnd.random() < .8 else []))
        runs.append({'env': ENV if rnd.random() < .8 else {'info': {**INFO, 'phone': '', 'beneficiaries': 0}, 'admin': {}}, 'steps': steps, 'settings': rnd.choice([None, {'days': {'visita': 2, 'parecer': '30', 'projeto': 0}, 'quietDays': 3, 'msgs': {'inicio': {'on': False}}, 'auto': {'startProject': False, 'cables': False}}])})
    rows = both(runs)
    reached = {r['state']['phase'] for run in rows for r in run}
    assert len(reached) == 7, reached
