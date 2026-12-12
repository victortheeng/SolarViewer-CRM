from pathlib import Path
import json
import re
import subprocess
import uuid
from datetime import date, timedelta

import pytest
from bs4 import BeautifulSoup
from fastapi.testclient import TestClient
from helpers_v5 import test_account as account
import server

ROOT = Path(__file__).resolve().parents[1]
APP = (ROOT / 'static/app.js').read_text(encoding='utf-8')
ROLES = [('seller', 'Vendedor'), ('administrative', 'Assistente de documentação'),
         ('manager', 'Supervisor'), ('technician', 'Técnico'),
         ('viewer', 'Somente leitura'), ('admin', 'Gerente')]
PASSWORD = 'Teste-perfil-2026!'

def test_role_labels_keep_existing_permission_keys():
    assert "manager:'Supervisor'" in APP
    assert "seller:'Vendedor'" in APP
    shell = next(line for line in APP.splitlines() if line.startswith('function shell(content)'))
    sidebar=shell.split('<aside class="side"',1)[1].split('</aside>',1)[0]
    assert 'sidebar-user' not in sidebar and 'side-bottom' not in sidebar
    assert 'data-act="logout"' not in sidebar
    assert 'class="logged sv356-user"' in shell and 'id="sv-account-menu"' in shell
    assert 'esc(session.user?.name)' in shell
    assert 'esc(svRoleLabel(session.user?.role))' in shell
    assert shell.count('data-act="logout"') == 1


def test_actual_user_modal_options():
    # Run the actual JavaScript, not merely a search for substrings.
    source = '\n'.join(line for line in APP.splitlines() if line.startswith(
        ('const svRoleLabel=', 'const svCreatableRoles=', 'const svCanManageTeam=', 'function newUser()')))
    js = source + """
let output=null;
const session={user:{role:'owner'}};
const modal=(html)=>{output=html};
let results={};
for(const role of ['owner','admin','manager','seller','technician','viewer','administrative']){
    session.user.role=role;output=null;newUser();results[role]=output;
}
console.log(JSON.stringify(results));
"""
    results = json.loads(subprocess.check_output(['node', '-e', js], text=True))
    for role in ('owner','admin'):
        options = BeautifulSoup(results[role], 'html.parser').select('select[name=role] option')
        assert [(x['value'], x.get_text()) for x in options] == (ROLES if role=='owner' else ROLES[:-1])
    for role in ('manager','seller','technician','viewer','administrative'):
        assert results[role] is None

def test_prospecting_in_intelligence_growth_menu():
    menu = next(line for line in APP.splitlines() if "['COMERCIAL',[" in line)
    ids = re.findall(r"\['([^']+)','[^']+'\]", menu)
    assert ids == ['leads','pipeline','proposals','marketplace']
    growth = next(line for line in APP.splitlines() if "['INTELIGÊNCIA E CRESCIMENTO',[" in line)
    assert re.findall(r"\['([^']+)','[^']+'\]", growth) == ['prospecting','assistant','messages','campaigns']
    assert '<button class="v17-float btn primary"' not in APP
    scripts = BeautifulSoup((ROOT / 'static/index.html').read_text(encoding='utf-8'), 'html.parser').select('script[src^="/static/app.js?v="]')
    assert len(scripts) == 1
    assert re.fullmatch(r'/static/app\.js\?v=\d+(?:-[a-z0-9-]+)?', scripts[0]['src'])
    assert int(scripts[0]['src'].split('v=')[1].split('-')[0]) >= 361

@pytest.mark.parametrize('role,label', ROLES)
def test_create_login_and_permissions(role,label):
    owner,oid,_ = account()
    email = uuid.uuid4().hex+'@example.com'
    payload = {'name':label+' teste','email':email,'password':PASSWORD,'role':role}
    created = owner.post('/api/team',json=payload)
    assert created.status_code==201,created.text
    uid=created.json()['id']
    assert next(u for u in owner.get('/api/team').json() if u['id']==uid)['role']==role
    with TestClient(server.app) as client:
        login=client.post('/api/auth/login',json={'email':email,'password':PASSWORD})
        assert login.status_code==200,login.text
        client.headers['x-csrf-token']=login.json()['csrf']
        me=client.get('/api/auth/me')
        assert me.status_code==200 and me.json()['user']['role']==role and me.json()['accessGranted']
        privileged=role in ('manager','admin')
        assert client.get('/api/r/transactions').status_code==(200 if privileged else 403)
        assert client.get('/api/operations').status_code==(200 if privileged else 403)
        assert client.get('/api/sv26/admin').status_code==(200 if role in ('administrative','manager','admin') else 403)
        assert client.get('/api/advanced/field').status_code==(200 if role in ('technician','manager','admin') else 403)
        assert client.post('/api/r/leads',json={'data':{'name':'Lead teste'}}).status_code==(201 if role in ('manager','seller','admin') else 403)
        assert client.post('/api/team',json={**payload,'email':uuid.uuid4().hex+'@example.com','role':'seller'}).status_code==(201 if role=='admin' else 403)
        assert client.post('/api/auth/logout').status_code==200
        assert client.get('/api/auth/me').status_code==401
