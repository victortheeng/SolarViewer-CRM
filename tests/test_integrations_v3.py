"""Tests V3 - none of these call live external providers or charge real money."""
import uuid
import pytest
from fastapi.testclient import TestClient
import server


from helpers_v5 import test_account as make_account
def account(active=True):return make_account(active=active,password='SenhaSegura2026@123')[0]

def test_ai_needs_server_credentials(monkeypatch):
    monkeypatch.setenv('AI_PROVIDER','openai')
    monkeypatch.delenv('OPENAI_API_KEY',raising=False)
    c=account()
    response=c.post('/api/ai/draft',json={'task':'followup','note':'Olá'})
    assert response.status_code==503


def test_ai_draft_explicit_optin_and_quota(monkeypatch):
    monkeypatch.setenv('AI_PROVIDER','openai')
    monkeypatch.setenv('OPENAI_API_KEY','unit-test-not-a-real-token')
    monkeypatch.setenv('AI_REQUEST_LIMIT_PER_COMPANY','1')
    prompts=[]
    async def fake_ai(prompt):
        prompts.append(prompt)
        return 'Rascunho de teste, revisar antes de enviar.'
    monkeypatch.setattr(server,'openai_response',fake_ai)
    c=account()
    lead=c.post('/api/r/leads',json={'data':{'name':'Pessoa Privada','notes':'Notas pessoais'}}).json()['id']
    result=c.post('/api/ai/draft',json={'task':'followup','leadId':lead,'note':'texto curto'})
    assert result.status_code==200,result.text
    assert 'Pessoa Privada' not in prompts[0]
    assert result.json()['sent'] is False
    assert result.json()['requestsRemaining']==0
    assert c.post('/api/ai/draft',json={'task':'summary','includeLeadData':True,'leadId':lead}).status_code==429
    monkeypatch.setenv('AI_REQUEST_LIMIT_PER_COMPANY','2')
    other=account()
    other_lead=other.post('/api/r/leads',json={'data':{'name':'Outra Empresa'}}).json()['id']
    assert c.post('/api/ai/draft',json={'task':'summary','leadId':other_lead}).status_code==404


def test_monitoring_isolation_and_low_generation_alert():
    c=account();another=account()
    plant=c.post('/api/r/plants',json={'data':{'name':'Telhado Central','kwp':6.5}}).json()['id']
    reading={'plantId':plant,'day':'2026-11-20','generatedKwh':15,'expectedKwh':100}
    response=c.post('/api/monitoring/readings',json=reading)
    assert response.status_code==201,response.text
    assert response.json()['alertCreated']
    assert c.post('/api/monitoring/readings',json=reading).status_code==409
    assert len(c.get('/api/r/alerts').json())==1
    assert len(c.get('/api/monitoring/readings?plantId='+plant).json())==1
    assert another.get('/api/monitoring/readings?plantId='+plant).status_code==404
    assert another.post('/api/monitoring/readings',json=reading).status_code==404


def test_catalog_import_updates_without_duplication():
    c=account();b=account()
    supplier=c.post('/api/r/suppliers',json={'data':{'name':'Distribuidora de teste'}}).json()['id']
    rows='SKU;Nome;Preço;Custo;Estoque;Marca\nABC01;Módulo PV 550;799,99;630,00;22;Demo\nABC02;Inversor 5kW;4190;3500;4;Demo\n'
    result=c.post('/api/import/supplier-catalog',json={'supplierId':supplier,'csvText':rows})
    assert result.status_code==200,result.text
    assert result.json()['added']==2
    again=c.post('/api/import/supplier-catalog',json={'supplierId':supplier,'csvText':rows})
    assert again.status_code==200 and again.json()['updated']==2
    eq=c.get('/api/r/equipment').json()
    assert len(eq)==2
    assert any(item['price']==799.99 for item in eq)
    assert b.get('/api/r/equipment').json()==[]
    assert b.post('/api/import/supplier-catalog',json={'supplierId':supplier,'csvText':rows}).status_code==404


