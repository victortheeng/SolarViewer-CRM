"""Prospecting acceptance tests; all provider calls are mocked, no billable traffic."""
import httpx
import pytest
import server
from helpers_v5 import test_account
def account():return test_account(active=True,password='SenhaSegura2026@123')[0]
def test_search_save_enrich_contact_and_convert(monkeypatch):
    import prospecting
    monkeypatch.setenv('TAVILY_API_KEY','fake')
    monkeypatch.setenv('HUNTER_API_KEY','fake')
    monkeypatch.setenv('SV_TAVILY_LIMIT','900')
    monkeypatch.setenv('SV_HUNTER_LIMIT','45')
    async def fake(self,method,url,**kw):
        if 'tavily' in url:
            obj={'results':[{'title':'Academia Exemplo – Paulista – Wellhub','url':'https://example.org/gym','content':'Academia Exemplo em Paulista - PE. CNPJ: 06.990.590/0001-23. Telefone (81) 98551-4873. Endereço: Rua Exemplo, 123, Paulista - PE.'}]}
        elif 'interpreter' in url:obj={'elements':[]}
        elif 'brasilapi' in url:obj={'razao_social':'Academia Exemplo LTDA','nome_fantasia':'Academia Exemplo','municipio':'Paulista','uf':'PE','porte':'MICRO EMPRESA','logradouro':'Rua Exemplo','numero':'123','cnae_fiscal_descricao':'Academias','descricao_situacao_cadastral':'ATIVA'}
        elif 'hunter' in url:obj={'data':{'emails':[{'value':'contato@example.org','type':'generic','confidence':90}]}}
        else:raise AssertionError('Unexpected provider')
        return httpx.Response(200,request=httpx.Request(method,url),json=obj)
    monkeypatch.setattr(prospecting.httpx.AsyncClient,'request',fake)
    c=account();other=account()
    q={'city':'Paulista','uf':'PE','segment':'Academias','web':True,'structured':True}
    r=c.post('/api/prospect/radar',json=q);assert r.status_code==200,r.text
    p=r.json()['companies'][0];assert p['cnpj']=='06990590000123' and 'Rua Exemplo' in p['address']
    assert c.get('/api/prospect').json()==[]
    assert other.post('/api/prospect/save-result',json={'resultId':p['id']}).status_code==404
    r=c.post('/api/prospect/save-result',json={'resultId':p['id']});assert r.status_code==200,r.text
    rid=r.json()['id'];base='/api/prospect/'+rid
    assert c.post('/api/prospect/save-result',json={'resultId':p['id']}).json()['id']==rid
    assert c.post(base+'/enrich',json={}).json()['legalName']=='Academia Exemplo LTDA'
    r=c.patch(base,json={**r.json(),'website':'https://example.org'});assert r.status_code==200,r.text
    r=c.post(base+'/contacts',json={});assert r.status_code==200,r.text
    assert r.json()['commercialEmails'][0]['email']=='contato@example.org'
    r=c.post(base+'/contact-log',json={'channel':'WhatsApp','outcome':'Interessado','note':'Solicitou diagnóstico','nextDate':'2027-01-10'});assert r.status_code==200,r.text
    assert r.json()['contactHistory'][0]['outcome']=='Interessado'
    assert c.post(base+'/cadence',json={'kind':'standard'}).status_code==200
    assert c.post(base+'/cadence/done',json={'index':0}).status_code==200
    lead=c.post(base+'/convert',json={}).json()['leadId']
    assert any(x['id']==lead for x in c.get('/api/v23/pipeline').json()['rows'])
    assert c.get('/api/prospect/lead/'+lead+'/intelligence').json()['prospect']['contactHistory']
    assert other.get('/api/prospect/lead/'+lead+'/intelligence').status_code==404
def test_candidate_filter_and_sources():
    from prospecting import Radar,tavily_companies
    b=Radar(city='Paulista',uf='PE',segment='Academias')
    raw={'results':[{'title':'Academia A – Paulista – Wellhub','url':'https://example.org/a','content':'Paulista - PE. Telefone (81) 98551-4873.'},{'title':'Academia B – São Paulo','url':'https://example.org/b','content':'Avenida Paulista, São Paulo - SP.'},{'title':'Academia A – Paulista','url':'https://example.org/a2','content':'Paulista - PE.'},{'title':'Melhores academias em Paulista','url':'https://example.org/list','content':'Paulista - PE.'}]}
    out=tavily_companies(raw,b);assert len(out)==1 and out[0]['name']=='Academia A'
    assert out[0]['website']=='' and out[0]['source']=='https://example.org/a'
def test_ai_consent_and_no_personal_context(monkeypatch):
    monkeypatch.setenv('AI_PROVIDER','groq');monkeypatch.setenv('GROQ_API_KEY','fake')
    seen=[]
    async def draft(body,ctx):
        seen.append(body.note);return {'draft':'Sugestão: confirmar consumo e marcar visita.'}
    monkeypatch.setattr(server,'ai_draft',draft)
    c=account();p=c.post('/api/prospect',json={'name':'Cliente confidencial','segment':'Academias','phone':'81999999999'}).json()
    url='/api/prospect/'+p['id']+'/analysis'
    assert c.post(url,json={'consent':False}).status_code==422
    assert c.post(url,json={'consent':True,'note':'Interesse no diagnóstico'}).status_code==200
    assert 'Cliente confidencial' not in seen[0] and '81999999999' not in seen[0]


def test_retired_registry_falls_back_without_fabricating_records(monkeypatch):
    import prospecting
    monkeypatch.setenv('SV_REGISTRY_ENABLED','1')
    monkeypatch.setenv('TAVILY_API_KEY','fake')
    calls=[]
    async def fake(self,method,url,**kw):
        calls.append(url)
        if url.endswith('/municipios'):
            payload=[{'municipio':2513,'nome':'Paulista','uf':'PE'}];status=200
        elif url.endswith('/filtro'):
            payload={'error':'Gone'};status=410
        elif 'tavily' in url:
            payload={'results':[{'title':'Academia Teste – Paulista – Wellhub','url':'https://example.org/gym','content':'Paulista - PE. Telefone (81) 98551-4873.'}]};status=200
        elif 'interpreter' in url:payload={'elements':[]};status=200
        else:raise AssertionError(url)
        return httpx.Response(status,request=httpx.Request(method,url),json=payload)
    monkeypatch.setattr(prospecting.httpx.AsyncClient,'request',fake)
    c=account()
    r=c.post('/api/prospect/radar',json={'city':'Paulista','uf':'PE','segment':'Academias','web':True,'structured':True})
    assert r.status_code==200,r.text
    assert any('tavily' in x for x in calls)
    assert [x['name'] for x in r.json()['companies']]==['Academia Teste']
    assert all(x.get('source')=='https://example.org/gym' for x in r.json()['companies'])
