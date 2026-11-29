from helpers_v5 import test_account as account
from datetime import date,timedelta
import server

def test_lead_address_and_schedule_board():
    c,_,_=account(); other,_,_=account(); past=(date.fromisoformat(server.business_day())-timedelta(days=4)).isoformat()
    r=c.post('/api/r/leads',json={'data':{'name':'Lead V231','firstMeeting':past,'cep':'53400-000','street':'Rua A','addressNumber':'15','district':'Centro','city':'Paulista','state':'PE','source':'Internet'}});assert r.status_code==201,r.text
    x=r.json();rid=x['id'];assert x['address']=='Rua A, 15, Centro' and x['firstMeeting']==past
    assert c.patch('/api/r/leads/'+rid,json={'data':{'firstMeeting':'2099-01-01'}}).status_code==422
    assert other.post('/api/r/appointments',json={'data':{'name':'Visita','leadId':rid,'date':past}}).status_code==404
    assert c.post('/api/r/appointments',json={'data':{'name':'Visita','leadId':rid,'date':past,'status':'Agendada'}}).status_code==201
    assert c.get('/api/r/leads',params={'leadFilter':'scheduled'}).json()[0]['id']==rid
    assert c.patch('/api/r/leads/'+rid,json={'data':{'leadBoard':'active','name':'Lead editado'}}).status_code==200
    assert c.get('/api/r/leads/'+rid).json()['address']=='Rua A, 15, Centro'
    assert c.post('/api/v23/leads/'+rid+'/lost',json={'reason':'Preço'}).status_code==200
    assert c.get('/api/r/leads',params={'leadFilter':'lost'}).json()[0]['lossReason']=='Preço'
    assert c.post('/api/v23/leads/'+rid+'/reactivate',json={}).json()['leadBoard']=='active'
    assert c.get('/api/r/leads/'+rid).json()['firstMeeting']==past
