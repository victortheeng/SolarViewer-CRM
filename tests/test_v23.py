from helpers_v5 import test_account as account
from test_v17 import record
from datetime import timedelta
import server

def test_finance_and_contact():
    c,_,_=account(); other,_,_=account(); lead=record(c,'leads',{'name':'Cliente'})
    record(c,'transactions',{'name':'Recebido','type':'Entrada','amount':200,'paid':True})
    record(c,'transactions',{'name':'Previsto','type':'Entrada','amount':800,'paid':False})
    record(other,'transactions',{'name':'Externo','type':'Entrada','amount':999,'paid':True})
    r=c.get('/api/v23/finance');assert r.status_code==200,r.text;assert r.json()['received']==200 and r.json()['receivable']==800
    r=c.post('/api/v23/leads/'+lead+'/contact',json={'situation':'Aguardando visita','channel':'WhatsApp'});assert r.status_code==200,r.text
    assert other.post('/api/v23/leads/'+lead+'/contact',json={'situation':'Teste','channel':'Ligação'}).status_code==404
    assert c.get('/api/r/leads/'+lead).json()['situation']=='Aguardando visita'
    assert c.post('/api/v23/leads/'+lead+'/lost',json={'reason':''}).status_code==422
    assert c.post('/api/v23/leads/'+lead+'/lost',json={'reason':'Concorrência'}).status_code==200
    assert c.get('/api/r/leads',params={'leadFilter':'lost'}).json()[0]['lossReason']=='Concorrência'

def test_quote_activity_sale_and_expiration():
    c,_,_=account();other,_,_=account();lead=record(c,'leads',{'name':'Cliente'});eq=record(c,'equipment',{'name':'Módulo','price':500,'stock':20})
    q=c.post('/api/v17/quotes',json={'leadId':lead,'kwp':3,'items':[{'equipmentId':eq,'quantity':4}]}).json();rid=q['id']
    assert other.post('/api/v23/proposals/'+rid+'/renew',json={}).status_code==404
    link=c.post('/api/v17/quotes/'+rid+'/share',json={}).json()['path'];headers={'x-quote-token':link.split('#')[1]}
    assert c.post('/api/v23/public/quote/activity?first=true',headers=headers).status_code==200
    x=c.get('/api/v23/proposal-activity').json()[0];assert x['views']==1 and x['active'] and x['sharedAt'] and not x['deliveredAt']
    assert c.post('/api/v23/proposals/'+rid+'/delivered',json={}).json()['deliveredAt']
    assert other.post('/api/v23/proposals/'+rid+'/delivered',json={}).status_code==404
    assert c.post('/api/v23/proposals/'+rid+'/renew',json={}).status_code==200
    assert c.get('/api/v17/public/quote',headers=headers).status_code==401
    assert c.put('/api/v23/preferences',json={'commissionPct':5}).status_code==200
    r=c.post('/api/v23/proposals/'+rid+'/sold',json={});assert r.status_code==200,r.text
    assert c.post('/api/v23/proposals/'+rid+'/sold',json={}).json()==r.json()
    assert c.get('/api/r/leads/'+lead).json()['stage']=='Fechado'
    assert c.get('/api/v23/finance').json()['receivable']==2000
    assert len(c.get('/api/r/commissions').json())==1 and c.get('/api/r/commissions').json()[0]['amount']==100

def test_agenda_csv_and_transaction_type():
    c,_,_=account();other,_,_=account()
    assert c.post('/api/r/transactions',json={'data':{'name':'Sem tipo','amount':10}}).status_code==422
    r=c.post('/api/v23/appointments/import',json={'csvText':'name,date,time,location\nVisita,2026-12-01,10:00,Recife\n'});assert r.status_code==200,r.text
    assert 'Visita' in c.get('/api/v23/appointments/export').text
    assert 'Visita' not in other.get('/api/v23/appointments/export').text
    assert c.post('/api/v23/appointments/import',json={'csvText':'name,date,time\nVisita,2026-12-01,25:00\n'}).status_code==422
