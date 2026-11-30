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




def test_cnpj_public_fallback(monkeypatch):
    import v16, httpx
    c=account();calls=[]
    async def fake_get(self,url,**kwargs):
        calls.append(url)
        req=httpx.Request('GET',url)
        if 'brasilapi' in url:return httpx.Response(503,request=req)
        return httpx.Response(200,request=req,json={'razao_social':'Empresa Exemplo','estabelecimento':{'nome_fantasia':'Loja Exemplo','cidade':{'nome':'Recife'},'estado':{'sigla':'PE'},'logradouro':'Rua Exemplo','numero':'10','bairro':'Centro','cep':'50000000','situacao_cadastral':'Ativa'},'socios':[{'nome':'Não retornar'}]})
    monkeypatch.setattr(v16.httpx.AsyncClient,'get',fake_get)
    r=c.get('/api/v16/lookup/cnpj/06990590000123')
    assert r.status_code==200,r.text
    x=r.json();assert x['source']=='OpenCNPJ' and x['municipio']=='Recife' and x['uf']=='PE' and x['nome_fantasia']=='Loja Exemplo'
    assert 'socios' not in x and len(calls)==2
    assert c.get('/api/v16/lookup/cnpj/123').status_code==422


def test_prospect_queue_score_conversion_isolation():
    c=account();other=account()
    p=c.post('/api/prospect',json={'name':'Empresa solar teste','city':'Recife','uf':'PE','segment':'Supermercados'});assert p.status_code==200,p.text
    x=p.json();rid=x['id'];assert x['score']['total']==50
    assert other.get('/api/prospect').json()==[]
    assert other.post('/api/prospect/'+rid+'/convert',json={}).status_code==404
    assert len(c.post('/api/prospect/radar',json={'city':'Recife','uf':'PE','segment':'Supermercados'}).json()['local'])==1
    lead=c.post('/api/prospect/'+rid+'/convert',json={}).json()['leadId']
    assert c.post('/api/prospect/'+rid+'/convert',json={}).json()['leadId']==lead
    assert c.get('/api/r/leads/'+lead).json()['leadBoard']=='converted'
    assert c.get('/api/prospect/lead/'+lead+'/intelligence').json()['prospect']['id']==rid
    assert other.get('/api/prospect/lead/'+lead+'/intelligence').status_code==404

def test_prospect_tavily_cache_and_quota(monkeypatch):
    import prospecting,httpx
    # The monthly quota is global; isolate it from earlier test cases.
    from sqlalchemy import text
    with server.SessionLocal() as d:
        d.execute(text("DELETE FROM sv_prospect_quota WHERE key LIKE 'tavily:%'"));d.commit()
    monkeypatch.setenv('TAVILY_API_KEY','test');monkeypatch.setenv('SV_TAVILY_LIMIT','1')
    calls=[]
    async def fake(self,method,url,**kw):
        calls.append(kw);return httpx.Response(200,request=httpx.Request(method,url),json={'results':[{'title':'Empresa','url':'https://example.com','content':'Texto'}]})
    monkeypatch.setattr(prospecting.httpx.AsyncClient,'request',fake)
    c=account();b={'city':'Recife','uf':'PE','segment':'Padarias','web':True}
    a=c.post('/api/prospect/radar',json=b);assert a.status_code==200,a.text
    assert a.json()['results'][0]['verified'] is False
    assert c.post('/api/prospect/radar',json=b).status_code==200
    assert c.post('/api/prospect/radar',json={**b,'city':'Olinda'}).status_code==429
    assert len(calls)==1 and calls[0]['json']['search_depth']=='basic'


def test_prospect_cadence_social_and_open_segment():
    c=account();other=account();p=c.post('/api/prospect',json={'name':'Clínica exemplo','city':'Recife','uf':'PE','segment':'Clínicas odontológicas'}).json();rid=p['id'];base='/api/prospect/'+rid
    assert len(c.post('/api/prospect/radar',json={'city':'Recife','uf':'PE','segment':'Clínicas odontológicas'}).json()['local'])==1
    assert other.post(base+'/cadence',json={'kind':'standard'}).status_code==404
    r=c.post(base+'/cadence',json={'kind':'standard'});assert r.status_code==200,r.text
    assert len(r.json()['cadence'])==4
    assert c.post(base+'/cadence',json={'kind':'short'}).status_code==409
    r=c.post(base+'/cadence/done',json={'index':0});assert r.json()['status']=='Abordado' and r.json()['cadence'][0]['done']
    assert c.post(base+'/instagram',json={'instagram':'https://instagram.com/clinica.exemplo'}).json()['instagram']=='clinica.exemplo'
    assert c.post(base+'/instagram',json={'instagram':'javascript:alert(1)'}).status_code==422


def test_prospect_structured_search_ten_and_details(monkeypatch):
    import prospecting,httpx
    monkeypatch.delenv('TAVILY_API_KEY',raising=False)
    c=account();calls=[]
    async def fake(self,method,url,**kw):
        calls.append(kw)
        return httpx.Response(200,request=httpx.Request(method,url),json={'elements':[{'id':i,'type':'node','tags':{'name':'Mercado '+str(i),'shop':'supermarket','contact:phone':'8133334444','addr:street':'Rua teste','addr:housenumber':str(i)}} for i in range(1,16)]})
    monkeypatch.setattr(prospecting.httpx.AsyncClient,'request',fake)
    body={'city':'Paulista','uf':'PE','segment':'Supermercados','structured':True,'web':True}
    r=c.post('/api/prospect/radar',json=body);assert r.status_code==200,r.text
    rows=r.json()['companies'];assert len(rows)==10 and all(x['phone']=='8133334444' for x in rows)
    assert all(x['sourceName']=='OpenStreetMap' and x['searchOnly'] and not x['verified'] for x in rows)
    assert c.get('/api/prospect').json()==[]
    assert 'BR-PE' in calls[0]['data']['data'] and 'supermarket' in calls[0]['data']['data']
    assert c.post('/api/prospect/radar',json=body).json()['companies']==rows and len(calls)==1


def test_tavily_search_results_become_company_rows(monkeypatch):
    import prospecting,httpx
    monkeypatch.setenv('TAVILY_API_KEY','unit-test-key');monkeypatch.setenv('SV_TAVILY_LIMIT','900')
    async def fake(self,method,url,**kw):
        assert 'tavily' in url
        return httpx.Response(200,request=httpx.Request(method,url),json={'results':[{'title':f'Academia {i} – Paulista – Wellhub','url':f'https://example.org/academia-{i}','content':'Paulista PE. Telefone (81) 98551-4873'} for i in range(1,13)]})
    monkeypatch.setattr(prospecting.httpx.AsyncClient,'request',fake)
    c=account();r=c.post('/api/prospect/radar',json={'city':'Paulista','uf':'PE','segment':'Academias','web':True,'structured':True});assert r.status_code==200,r.text
    x=r.json()['companies'];assert len(x)==10 and x[0]['name']=='Academia 1' and x[0]['phone']=='(81) 98551-4873'
    assert all(y['sourceName']=='Tavily' and y['source'].startswith('https://') and y['searchOnly'] for y in x)
    assert c.get('/api/prospect').json()==[]
