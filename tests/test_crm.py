import os,sys,uuid
from pathlib import Path
sys.path.insert(0,str(Path(__file__).parents[1]))
from fastapi.testclient import TestClient
import server
from server import app

from helpers_v5 import test_account as make_account
def setup_client(name):return make_account(name)[0]

def test_multitenant_and_crud():
 a=setup_client('Solar A');b=setup_client('Solar B')
 lead=a.post('/api/r/leads',json={'data':{'name':'Cliente A','phone':'5581999991111','stage':'Novo lead','value':21000,'kwp':6.6}})
 assert lead.status_code==201,lead.text
 rid=lead.json()['id']
 assert len(a.get('/api/r/leads').json())==1
 assert not b.get('/api/r/leads').json()
 assert b.get('/api/r/leads/'+rid).status_code==404
 assert b.patch('/api/r/leads/'+rid,json={'data':{'stage':'Fechado'}}).status_code==404
 assert a.patch('/api/r/leads/'+rid,json={'data':{'stage':'Fechado'}}).status_code==200
 assert a.get('/api/dashboard').json()['revenue']==21000
 assert b.get('/api/dashboard').json()['revenue']==0
 quote=a.post('/api/r/proposals',json={'data':{'leadId':rid,'kwp':6.6,'panels':12,'price':27000,'tariff':0.95}})
 assert quote.status_code==201,quote.text
 assert a.get('/api/proposals/'+quote.json()['id']+'/pdf').content.startswith(b'%PDF')
 assert b.get('/api/proposals/'+quote.json()['id']+'/pdf').status_code==404
 assert a.get('/api/exports/leads.csv').status_code==200
 assert a.get('/api/audit').status_code==200

def test_csrf_and_invalid_link():
 a=setup_client('Solar secure')
 a.headers.pop('x-csrf-token')
 assert a.post('/api/r/leads',json={'data':{'name':'Sem CSRF'}}).status_code==403
 a.headers['x-csrf-token']=a.get('/api/auth/me').json()['csrf']
 assert a.post('/api/r/proposals',json={'data':{'leadId':'wrong','kwp':1,'price':3000}}).status_code==404
 assert a.post('/api/r/leads',json={'data':{'name':'OK','unknown':'not permitted'}}).status_code==422

def test_legacy_automation_inactive_and_roles():
 a=setup_client('Solar automação')
 auto=a.post('/api/r/automations',json={'data':{'name':'Contato inicial','enabled':True,'trigger':'lead_created','action':'create_task','days':1,'taskTitle':'Ligar para novo lead'}})
 assert auto.status_code==201,auto.text
 lead=a.post('/api/r/leads',json={'data':{'name':'Novo prospect','stage':'Novo lead'}})
 assert lead.status_code==201,lead.text
 tasks=a.get('/api/r/tasks').json()
 assert tasks==[], 'Regras antigas não devem criar novas tarefas' 
 new_user=a.post('/api/team',json={'name':'Técnico de campo','email':uuid.uuid4().hex[:8]+'@exemplo.com','password':'S3nhasupersegura2026!','role':'technician'})
 assert new_user.status_code==201,new_user.text

def test_auth_and_logout():
 a=setup_client('Solar sessões')
 assert a.get('/api/auth/me').status_code==200
 assert a.post('/api/auth/logout').status_code==200
 assert a.get('/api/auth/me').status_code==401

def test_team_seats_and_billing_not_activated_without_provider():
 a=setup_client('Solar expansão')
 plans=a.get('/api/billing/plans')
 assert plans.status_code==200
 assert plans.json()['current']=='starter'
 for i in range(2):
  res=a.post('/api/team',json={'name':f'Colaborador {i}', 'email':str(uuid.uuid4())+'@example.com', 'password':'SenhaValida2026!12','role':'seller'})
  assert res.status_code==201,res.text
 res=a.post('/api/team',json={'name':'Quarto usuário','email':str(uuid.uuid4())+'@example.com','password':'SenhaValida2026!12','role':'seller'})
 assert res.status_code==403
 denied=a.post('/api/billing/subscribe',json={'plan':'starter','cpfCnpj':'12345678901','firstDueDate':'2026-12-01'})
 assert denied.status_code in (404,405),denied.text

def test_export_excludes_tokens_and_secrets():
 a=setup_client('Solar backup')
 a.post('/api/r/leads',json={'data':{'name':'Cliente de backup'}})
 res=a.get('/api/export/my-data.json')
 assert res.status_code==200
 body=res.json()
 assert body['records'][0]['name']=='Cliente de backup'
 assert 'password' not in res.text
 assert 'sv_session' not in res.text

def test_password_change():
 a=setup_client('Solar senha')
 invalid=a.post('/api/auth/change-password',json={'old':'errada','new':'SenhaNovaSegura2026!'})
 assert invalid.status_code==401
 ok=a.post('/api/auth/change-password',json={'old':'S3nhasupersegura2026!','new':'SenhaNovaSegura2026!'})
 assert ok.status_code==200

def test_csv_import_global_search_and_org_isolation():
 a=setup_client('Solar Import A');b=setup_client('Solar Import B')
 csv_text='Nome;Email;Telefone;Cidade;Origem;Etapa;Valor;Potencia_kWp\nCliente João;joao@example.com;5581999332211;Recife;Google;Novo lead;12500,50;4,5\nCliente Maria;maria@example.com;5581999332212;Olinda;Indicação;Qualificação;18000;6.0\n'
 res=a.post('/api/import/leads',json={'csvText':csv_text})
 assert res.status_code==200,res.text
 assert res.json()['imported']==2,res.text
 assert len(a.get('/api/r/leads').json())==2
 assert a.post('/api/import/leads',json={'csvText':csv_text}).json()['skipped']==2
 assert len(a.get('/api/search?q=João').json()['results'])==1
 assert b.get('/api/search?q=João').json()['results']==[]
 assert b.get('/api/r/leads').json()==[]
 assert a.get('/api/dashboard').json()['leads']==2


def test_import_rejects_invalid_headings_and_csv_formula_escape():
 a=setup_client('Solar Dados')
 invalid=a.post('/api/import/leads',json={'csvText':'Email;Cidade\nx@example.com;Recife\n'})
 assert invalid.status_code==422,invalid.text
 csv_text='Nome;Email\n=SUM(1+2);formula@example.com\n'
 imported=a.post('/api/import/leads',json={'csvText':csv_text})
 assert imported.status_code==200,imported.text
 exported=a.get('/api/exports/leads.csv')
 assert exported.status_code==200
 assert "'=SUM(1+2)" in exported.text


def test_import_requires_csrf():
 a=setup_client('Solar CSV CSRF')
 a.headers.pop('x-csrf-token')
 res=a.post('/api/import/leads',json={'csvText':'Nome;Email\nCliente;teste@example.com\n'})
 assert res.status_code==403
