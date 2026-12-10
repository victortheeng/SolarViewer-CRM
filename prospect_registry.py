"""Read-only adapter for a public mirror of the Receita Federal CNPJ dataset.
No paid endpoint, no personal/socio fields, no bulk scraping. Source is credited.
"""
import re,unicodedata
from urllib.parse import quote
BASE='https://olhocnpj.com.br'
def norm(x):
    return ' '.join(''.join(c for c in unicodedata.normalize('NFKD',str(x or '').casefold()) if not unicodedata.combining(c)).split())
def cnpj(x):return re.sub(r'[^A-Z0-9]','',str(x or '').upper())
CNAE=[
    (('supermerc','atacarej','mercado'),('4711302','4711301','4712100')),
    (('padari','panific'),('4721102','1091102')),
    (('academ','fitness'),('9313100',)),
    (('farmac','drogari'),('4771701',)),
    (('restaur','lanchon','pizz'),('5611201','5611203')),
    (('hotel','hoteis','pousada'),('5510801',)),
    (('posto','combust'),('4731800',)),
    (('barbear','cabel','salao'),('9602501',)),
    (('lavander',),('9601701',)),
    (('odont','dentist'),('8630504',)),
    (('clinic','medic'),('8630503','8630502')),
    (('oficina','autopec'),('4520001','4530703')),
    (('petshop','pet shop'),('4789004',)),
    (('escola','colegio'),('8513900','8520100')),
]
def codes(segment):
    n=norm(segment)
    return next((v for keys,v in CNAE if any(k in n for k in keys)),())
def items(obj):
    if isinstance(obj,list):return obj
    if not isinstance(obj,dict):return []
    for k in ('empresas','estabelecimentos','encontrados','resultados','results','items','itens','dados','data','municipios','registros'):
        if isinstance(obj.get(k),list):return obj[k]
        if isinstance(obj.get(k),dict):
            result=items(obj[k])
            if result:return result
    return []
def pick(x,*keys):
    for k in keys:
        v=x.get(k)
        if v not in (None,''):return v
    return ''
def municipality_code(raw,city):
    for x in items(raw):
        if isinstance(x,(list,tuple)) and len(x)>=2:
            if norm(x[1])==norm(city) and str(x[0]).isdigit() and len(str(x[0]))<=7:return str(x[0])
            continue
        if not isinstance(x,dict):continue
        if norm(pick(x,'nome','municipio','descricao','name'))==norm(city):
            code=str(pick(x,'codigo','codigo_municipio','codigo_receita','id','cod_municipio','municipio'))
            if code.isdigit() and len(code)<=7:return code
    return ''
def company(raw,b,score,active_filter=False,municipality=None):
    if not isinstance(raw,dict):return None
    x=raw
    num=cnpj(pick(x,'cnpj','cnpj_completo'))
    if not re.fullmatch(r'[A-Z0-9]{12}[0-9]{2}',num):return None
    city=pick(x,'municipio','cidade','nome_municipio')
    if isinstance(city,dict):city=pick(city,'nome','descricao')
    state=pick(x,'uf','estado')
    if isinstance(state,dict):state=pick(state,'sigla','uf')
    if (norm(city)!=norm(b.city) and not (municipality and str(city)==str(municipality))) or str(state).upper()!=b.uf:return None
    status=str(pick(x,'descricao_situacao_cadastral','situacao_cadastral','situacao','status'))
    if norm(status) not in ('ativa','ativo','02','2') and not (active_filter and not status):return None
    code=str(pick(x,'cnae_fiscal','cnae_principal','cnae')).replace('-','').replace('/','').replace('.','')
    if codes(b.segment) and code not in codes(b.segment):return None
    legal=str(pick(x,'razao_social','razaoSocial','nome_empresarial'))[:180]
    trade=str(pick(x,'nome_fantasia','nomeFantasia'))[:180]
    name=trade or legal
    if not name:return None
    # Only generic business inboxes; do not collect names of individuals or QSA.
    email=str(pick(x,'email','correio_eletronico')).strip().lower()
    if not re.fullmatch(r'(?:contato|comercial|vendas|atendimento|financeiro|administrativo|recepcao|sac|info|loja|compras)(?:[._-][a-z0-9]+)?@[a-z0-9.-]+\.[a-z]{2,}',email):email=''
    phone=re.sub(r'\D','',str(pick(x,'ddd_telefone_1','telefone_comercial','telefone1','telefone')))
    if len(phone) not in (10,11,12,13):
        phone=re.sub(r'\D','',str(pick(x,'ddd1','ddd_1'))+str(pick(x,'telefone_1','telefone1')))
    if len(phone) not in (10,11,12,13):phone=''
    address=', '.join(str(v) for v in (' '.join(str(pick(x,k)) for k in ('descricao_tipo_de_logradouro','logradouro')).strip(),pick(x,'numero'),pick(x,'bairro'),pick(x,'cep')) if v)
    source=BASE+'/api/v1/cnpj/'+quote(num,safe='')
    p={'id':'rfb:'+num,'name':name,'legalName':legal,'tradeName':trade,'cnpj':num,'city':b.city,'uf':b.uf,'segment':b.segment,'address':address[:250],'phone':phone,'email':email,'website':'','source':source,'sourceName':'Olho CNPJ · dados da Receita Federal','registration':'ATIVA','cnae':str(pick(x,'cnae_fiscal_descricao','cnae_descricao','cnae_desc'))[:200],'cnaeCode':code,'porte':str(pick(x,'descricao_porte','porte'))[:80],'start':str(pick(x,'data_inicio_atividade','data_abertura','data_inicio'))[:20],'sourceDate':str(pick(x,'_atualizado_em','atualizado_em'))[:30],'status':'Encontrada','verified':False,'searchOnly':True}
    p['fieldSources']={k:source for k in ('cnpj','legalName','tradeName','address','phone','email','cnae','porte','start','registration') if p.get(k)}
    p['score']=score(p)
    return p

def enrich_batch(found,raw,b,score):
    """Merge by exact CNPJ, municipality and UF; never by response position."""
    indexed={p['cnpj']:p for p in found}
    records=items(raw)
    if not records and isinstance(raw,dict):
        for key in ('resultados','dados','data','empresas','encontrados'):
            if isinstance(raw.get(key),dict):
                records=list(raw[key].values());break
    for record in records[:30]:
        if not isinstance(record,dict):continue
        if record.get('ok') is False:continue
        if isinstance(record.get('dados'),dict):record=record['dados']
        elif isinstance(record.get('data'),dict):record=record['data']
        elif isinstance(record.get('empresa'),dict):record=record['empresa']
        p=company(record,b,score)
        if not p or p['cnpj'] not in indexed:continue
        target=indexed[p['cnpj']]
        for field in ('legalName','tradeName','phone','email','address','porte','cnae','start','registration','sourceDate'):
            if p.get(field):
                target[field]=p[field]
                target.setdefault('fieldSources',{})[field]=p['source']
        target['registryBatchChecked']=True
        target['cnpjSource']='Olho CNPJ'
        target['score']=score(target)
    return found

def contact_fields(raw):
    """Return a listed establishment phone and generic business mailbox only."""
    phone=re.sub(r'\D','',str(pick(raw,'ddd_telefone_1','telefone_comercial','telefone')))
    if len(phone) not in (10,11,12,13):
        phone=re.sub(r'\D','',str(pick(raw,'ddd1','ddd_1'))+str(pick(raw,'telefone1','telefone_1')))
    if len(phone) not in (10,11,12,13):phone=''
    email=str(pick(raw,'email','correio_eletronico')).strip().lower()
    if not re.fullmatch(r'(?:contato|comercial|vendas|atendimento|financeiro|administrativo|recepcao|sac|info|loja|compras)(?:[._-][a-z0-9]+)?@[a-z0-9.-]+\.[a-z]{2,}',email):email=''
    return {'phone':phone,'email':email}
def open_cnpj_record(raw):
    if not isinstance(raw,dict):return {}
    e=raw.get('estabelecimento') or {}
    return {**e,'razao_social':raw.get('razao_social'),'municipio':(e.get('cidade') or {}).get('nome'),'uf':(e.get('estado') or {}).get('sigla'),'porte':(raw.get('porte') or {}).get('descricao'),'descricao_situacao_cadastral':e.get('situacao_cadastral'),'cnae_fiscal_descricao':(e.get('atividade_principal') or {}).get('descricao')}
