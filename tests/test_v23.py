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
    link=c.post('/api/v17/quotes/'+rid+'/share',json={}).json()['path'];headers={'x-quote-token':link.rsplit('/',1)[1].removesuffix('.pdf')}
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


def test_finance_workspace_period_alerts_and_isolation():
    from datetime import date,timedelta
    import server
    c,_,_=account();other,_,_=account()
    today=date.fromisoformat(server.business_day())
    yesterday=str(today-timedelta(days=1));now=str(today);soon=str(today+timedelta(days=3));later=str(today+timedelta(days=20))
    ids={}
    for name,kind,amount,due,paid,status in [('overdue','Entrada',100,yesterday,False,'Previsto'),('today','Saída',50,now,False,'Pendente'),('soon','Saída',20,soon,False,'Pendente'),('later','Entrada',200,later,False,'Previsto'),('settled','Entrada',300,now,True,'Pago'),('paid','Saída',30,now,True,'Pago'),('cancelled','Saída',999,now,False,'Cancelado')]:
        ids[name]=record(c,'transactions',{'name':name,'type':kind,'amount':amount,'due':due,'paid':paid,'status':status,'category':'Equipamentos'})
    record(c,'transactions',{'name':'undated','type':'Entrada','amount':10,'paid':False})
    record(other,'transactions',{'name':'external','type':'Entrada','amount':888,'due':now,'paid':False})
    x=c.get('/api/v23/finance').json()
    assert x['received']==300 and x['paid']==30 and x['receivable']==310 and x['payable']==70
    assert x['balance']==270 and x['projectedBalance']==510
    assert x['alerts']['overdue']['receivable']==100 and x['alerts']['today']['payable']==50 and x['alerts']['upcoming']['payable']==20
    assert x['counts']['cancelled']==1 and x['counts']['undated']==1
    assert x['expenseCategories'][0]['paid']==30 and x['expenseCategories'][0]['payable']==70
    for key,names in [('overdue',{'overdue'}),('today',{'today'}),('upcoming',{'soon'}),('undated',{'undated'}),('paid',{'settled','paid'}),('cancelled',{'cancelled'})]:
        assert {z['name'] for z in c.get('/api/r/transactions',params={'financeFilter':key}).json()}==names
    period={'start':now,'end':now}
    f=c.get('/api/v23/finance',params=period).json()
    rows=c.get('/api/r/transactions',params={'financeStart':now,'financeEnd':now}).json()
    assert len(rows)==f['total']==4 and f['receivable']==0 and f['payable']==50 and f['undated']==1
    assert c.get('/api/r/transactions',params={'financeStart':soon,'financeEnd':now}).status_code==422
    assert c.get('/api/v23/finance',params={'start':soon,'end':now}).status_code==422


def test_finance_installments_settlement_and_isolation():
    from datetime import date,timedelta
    import server
    c,_,_=account();other,_,_=account()
    rid=record(c,'transactions',{'name':'Venda solar','type':'Entrada','amount':14400,'paid':False,'status':'Previsto'})
    now=server.business_day()
    data={'count':1,'entry':5000,'entryDue':now,'entryMethod':'Dinheiro','firstDue':'2027-01-31','method':'Financiamento'}
    assert other.post('/api/v23/finance/'+rid+'/split',json=data).status_code==404
    res=c.post('/api/v23/finance/'+rid+'/split',json=data)
    assert res.status_code==200,res.text
    rows=res.json();assert len(rows)==2 and sum(x['amount'] for x in rows)==14400
    assert rows[0]['amount']==5000 and rows[1]['amount']==9400
    assert c.post('/api/v23/finance/'+rid+'/split',json=data).status_code==409
    assert c.get('/api/v23/finance').json()['receivable']==14400
    assert other.post('/api/v23/finance/'+rid+'/settle',json={'settledOn':now}).status_code==404
    assert c.post('/api/v23/finance/'+rid+'/settle',json={'settledOn':str(date.fromisoformat(now)+timedelta(days=1))}).status_code==422
    res=c.post('/api/v23/finance/'+rid+'/settle',json={'settledOn':now,'method':'Dinheiro','bankAccount':'Caixa'})
    assert res.status_code==200,res.text
    assert res.json()['settledOn']==now
    assert c.post('/api/v23/finance/'+rid+'/settle',json={'settledOn':now}).status_code==409
    x=c.get('/api/v23/finance').json()
    assert x['received']==5000 and x['receivable']==9400 and x['settlement']['received']==5000
    assert c.get('/api/v23/finance/operations').status_code==200
    rid2=record(c,'transactions',{'name':'Outra conta','type':'Saída','amount':100,'paid':False})
    res=c.post('/api/v23/finance/'+rid2+'/split',json={'count':3,'firstDue':'2027-01-31'})
    assert res.status_code==200,res.text
    assert [x['due'] for x in res.json()]==['2027-01-31','2027-02-28','2027-03-31']
    assert [x['amount'] for x in res.json()]==[33.33,33.33,33.34]
