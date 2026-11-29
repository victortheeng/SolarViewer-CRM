from helpers_v5 import test_account as account
from test_v19_stability import create

def test_notes_author_from_authenticated_user():
    c,_,_=account()
    name=c.get('/api/auth/me').json()['user']['name']
    r=c.post('/api/r/notes',json={'data':{'content':'Nota','author':'Outro usuário'}})
    assert r.status_code==201
    assert r.json()['author']==name and r.json()['date']

def test_linked_records_cannot_mix_clients():
    c,_,_=account();a=create(c,'leads',{'name':'A'});b=create(c,'leads',{'name':'B'})
    project=create(c,'installations',{'name':'Projeto A','leadId':a})
    r=c.post('/api/r/workorders',json={'data':{'name':'OS','leadId':b,'installationId':project}})
    assert r.status_code==422
    assert c.post('/api/r/workorders',json={'data':{'name':'OS','leadId':a,'installationId':project}}).status_code==201

def test_financial_report_only_paid():
    c,_,_=account()
    create(c,'transactions',{'name':'Real','type':'Entrada','amount':100,'paid':True,'due':'2026-11-27'})
    create(c,'transactions',{'name':'Previsto','type':'Entrada','amount':500,'paid':False,'due':'2026-11-27'})
    report=c.get('/api/advanced/overview').json()['finance']
    assert report[-1]['income']==100
