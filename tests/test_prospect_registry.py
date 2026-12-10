import httpx
from prospecting import Radar,score
from prospect_registry import company,municipality_code,codes
from helpers_v5 import test_account as account

def test_registry_filters_and_privacy():
    b=Radar(city='Paulista',uf='PE',segment='Supermercados')
    raw={'cnpj':'06.990.590/0001-23','razao_social':'Mercado Exemplo Ltda','nome_fantasia':'Mercado Exemplo','municipio':'PAULISTA','uf':'PE','descricao_situacao_cadastral':'ATIVA','cnae_fiscal':4711302,'logradouro':'Rua Exemplo','numero':'10','ddd_telefone_1':'8133334444','email':'contato@example.org','qsa':[{'nome_socio':'Não importar'}]}
    p=company(raw,b,score);assert p['cnpj']=='06990590000123' and p['phone']=='8133334444' and p['email']=='contato@example.org'
    assert 'qsa' not in p and p['score']['reasons'] and p['fieldSources']['cnpj'].startswith('https://')
    assert company({**raw,'municipio':'Recife'},b,score) is None
    assert company({**raw,'descricao_situacao_cadastral':'BAIXADA'},b,score) is None
    assert company({**raw,'cnae_fiscal':9313100},b,score) is None
    assert company({**raw,'email':'pessoa@example.org'},b,score)['email']==''
    assert municipality_code({'municipios':[{'nome':'Paulista','codigo':'1234'}]},'Paulista')=='1234'
    assert municipality_code([[1234,'PAULISTA',100]],'Paulista')=='1234'
    assert codes('Academias')==('9313100',)

def test_registry_radar_and_optional_save(monkeypatch):
    import prospecting
    monkeypatch.setenv('SV_REGISTRY_ENABLED','1')
    monkeypatch.setenv('SV_REGISTRY_LIMIT','180')
    calls=[]
    async def fake(self,method,url,**kw):
        calls.append((url,kw.get('params')))
        if url.endswith('/municipios'):obj={'municipios':[{'nome':'Paulista','codigo':'1234'}]}
        elif url.endswith('/filtro'):
            assert kw['params']['municipio']=='1234' and kw['params']['cnae']=='4711302'
            obj={'itens':[{'cnpj':f'{i:014d}','razao_social':f'Mercado {i}','municipio':'Paulista','uf':'PE','situacao':'ATIVA','cnae':4711302,'logradouro':'Rua Teste','numero':str(i)} for i in range(100,110)]}
        else:raise AssertionError(url)
        return httpx.Response(200,request=httpx.Request(method,url),json=obj)
    monkeypatch.setattr(prospecting.httpx.AsyncClient,'request',fake)
    c,_,_=account();r=c.post('/api/prospect/radar',json={'city':'Paulista','uf':'PE','segment':'Supermercados','web':True,'structured':True})
    assert r.status_code==200,r.text
    items=r.json()['companies'];assert len(items)==10 and all(x['sourceName'].startswith('Olho CNPJ') for x in items)
    assert len(calls)==2
    r=c.post('/api/prospect/save-result',json={'resultId':items[0]['id']});assert r.status_code==200,r.text
    assert r.json()['registration']=='ATIVA' and r.json()['cnaeCode']=='4711302'


def test_aneel_aggregate_only_and_cache(monkeypatch):
    import prospecting
    calls=[]
    async def fake(self,method,url,**kw):
        calls.append((url,kw.get('params')))
        if url.endswith('package_show'):obj={'result':{'resources':[{'datastore_active':True,'id':'12345678-1234-1234-1234-123456789abc'}]}}
        elif url.endswith('datastore_search'):obj={'result':{'fields':[{'id':k} for k in ('SigUF','NomMunicipio','MdaPotenciaInstaladaKW','SigTipoGeracao')]}}
        elif url.endswith('datastore_search_sql'):
            sql=kw['params']['sql'];assert 'COUNT(*)' in sql and 'SUM(' in sql and 'PAULISTA' in sql and 'CPF' not in sql and 'Titular' not in sql
            obj={'success':True,'result':{'records':[{'quantidade':12,'potencia_kw':'100.5'}]}}
        else:raise AssertionError(url)
        return httpx.Response(200,request=httpx.Request(method,url),json=obj)
    monkeypatch.setattr(prospecting.httpx.AsyncClient,'request',fake)
    c,_,_=account();url='/api/prospect/market/PE/Paulista'
    r=c.get(url);assert r.status_code==200,r.text
    assert r.json()['count']==12 and r.json()['kw']==100.5
    assert c.get(url).status_code==200 and len(calls)==3


def test_batch_exact_identity_and_business_contact():
    from prospect_registry import enrich_batch
    b=Radar(city='Paulista',uf='PE',segment='Supermercados')
    raw={'cnpj':'06990590000123','razao_social':'Mercado A','municipio':'Paulista','uf':'PE','situacao':'ATIVA','cnae':4711302}
    first=company(raw,b,score)
    full={**raw,'logradouro':'Rua Exemplo','numero':'7','ddd_telefone_1':'8133334444','email':'contato@example.org','qsa':[{'nome':'Não importar'}]}
    wrong={**full,'cnpj':'00000000000191','email':'vendas@wrong.example'}
    result=enrich_batch([first],{'resultados':[{'ok':True,'dados':wrong},{'ok':True,'dados':full}]},b,score)
    assert result[0]['phone']=='8133334444' and result[0]['email']=='contato@example.org'
    assert 'Rua Exemplo' in result[0]['address'] and 'qsa' not in result[0]
    assert result[0]['fieldSources']['phone'].endswith('06990590000123')


def test_contact_fields_from_independent_cadastral_sources():
    from prospect_registry import contact_fields,open_cnpj_record
    raw={'razao_social':'Mercado A','porte':{'descricao':'Demais'},'estabelecimento':{'cnpj':'06990590000123','cidade':{'nome':'Paulista'},'estado':{'sigla':'PE'},'ddd1':'81','telefone1':'33334444','email':'contato@example.org','situacao_cadastral':'Ativa'}}
    x=open_cnpj_record(raw);assert x['municipio']=='Paulista' and x['uf']=='PE'
    assert contact_fields(x)=={'phone':'8133334444','email':'contato@example.org'}
    assert contact_fields({'ddd_telefone_1':'8133334444','email':'pessoa@example.org'})=={'phone':'8133334444','email':''}


def test_current_municipality_provider_shape():
    from prospect_registry import municipality_code
    assert municipality_code([{'municipio':2631,'nome':'Abreu e Lima','uf':'PE'}],'Abreu e Lima')=='2631'
