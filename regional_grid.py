"""National municipality lookup and advisory low-voltage reference.
ANEEL INDGER reports distribution agents with active consumer units; it is not a
parcel-level concession map. Never infer the service connection of an individual property.
Only publish voltage recommendations supported by reviewed utility standards.
"""
import json,time,threading
import httpx
from fastapi import Depends,HTTPException
from municipios_v21 import UF,load_rows
from proposal_policy import PHASES,norm
IBGE='https://servicodados.ibge.gov.br/api/v1/localidades/estados/{uf}/municipios'
ANEEL='https://dadosabertos.aneel.gov.br/api/3/action/datastore_search'
RESOURCE='fd10c9d4-cb76-4020-a322-e79afb13eaf7'
ANEEL_SOURCE='https://dadosabertos.aneel.gov.br/dataset/indger-indicadores-gerenciais-da-distribuicao/resource/'+RESOURCE
PE_SOURCE='https://www.neoenergia.com/web/pernambuco/normas-tecnicas'
RN_SOURCE='https://www.neoenergia.com/web/rn/sua-casa/normas-tecnicas'
DF_SOURCE='https://www.neoenergia.com/web/brasilia/normas-tecnicas'
STANDARD=['Monofásico 220 V','Trifásico 220/380 V']
_cache={};_lock=threading.Lock()
def cached(key,load,ttl=86400):
    with _lock:
        hit=_cache.get(key)
        if hit and hit[0]>time.monotonic():return hit[1]
    value=load()
    with _lock:
        if len(_cache)>10000:_cache.clear()
        _cache[key]=(time.monotonic()+ttl,value)
    return value
def municipalities(uf):
    try:
        rows=load_rows()
        if rows:
            result=[{'city':x['city'],'uf':uf,'id':str(x.get('id') or '')} for x in rows if x['uf']==uf]
            if result:return result
    except (OSError,ValueError,KeyError):pass
    def fetch():
        r=httpx.get(IBGE.format(uf=uf),timeout=5);r.raise_for_status()
        rows=r.json()
        if not isinstance(rows,list) or not rows:raise ValueError('IBGE response')
        return [{'city':x['nome'],'uf':uf,'id':str(x['id'])} for x in rows if str(x.get('id','')).isdigit() and isinstance(x.get('nome'),str)]
    return cached(('cities',uf),fetch)
def national_municipalities():
    try:
        rows=load_rows()
        if rows:return [{'city':r['city'],'uf':r['uf'],'id':str(r.get('id') or '')} for r in rows]
    except (OSError,ValueError,KeyError):pass
    def fetch():
        r=httpx.get('https://servicodados.ibge.gov.br/api/v1/localidades/municipios',timeout=8)
        r.raise_for_status()
        data=r.json()
        if not isinstance(data,list):raise ValueError('IBGE response')
        result=[{'city':x['nome'],'uf':UF[str(x['id'])[:2]],'id':str(x['id'])} for x in data if str(x.get('id',''))[:2] in UF and isinstance(x.get('nome'),str)]
        if not 5000<=len(result)<=6000:raise ValueError('IBGE incomplete dataset')
        return result
    return cached(('cities-national',),fetch)


def distributor_candidates(code):
    if not code or not str(code).isdigit():return []
    def fetch():
        r=httpx.get(ANEEL,params={'resource_id':RESOURCE,'filters':json.dumps({'CodMunicipioIBGE':str(code)}),'sort':'DatReferenciaInformada desc','limit':100},timeout=4)
        r.raise_for_status();j=r.json()
        if not j.get('success'):raise ValueError('ANEEL response')
        rows=j['result']['records']
        if not rows:return []
        newest=str(rows[0].get('DatReferenciaInformada') or '')
        out={}
        for row in rows:
            if str(row.get('DatReferenciaInformada') or '')!=newest:continue
            try:active=float(str(row.get('QtdUCAtiva') or '0').replace(',','.'))
            except ValueError:continue
            if active<=0:continue
            name=str(row.get('NomAgente') or row.get('SigAgente') or '').strip()
            if name:out[norm(name)]=name
        return sorted(out.values(),key=norm)
    try:return cached(('agents',str(code)),fetch,86400)
    except (httpx.HTTPError,ValueError,KeyError,TypeError):return []
def grid_reference(city,uf,agents,verified=True):
    agents=list(agents)
    source=ANEEL_SOURCE if agents else ''
    recommended=[];standard_source='';network=''
    if verified and not agents and uf=='PE':
        agents=['Neoenergia Pernambuco'];source='https://www.neoenergia.com/distribuicao'
    if verified and len(agents)==1:
        n=norm(agents[0])
        if uf=='PE' and ('pernambuco' in n or 'celpe' in n):
            recommended=STANDARD;standard_source=PE_SOURCE
        elif uf=='RN' and ('cosern' in n or 'rio grande do norte' in n):
            recommended=STANDARD;standard_source=RN_SOURCE
        elif uf=='DF' and ('brasilia' in n or 'ceb distribuicao' in n):
            recommended=STANDARD;standard_source=DF_SOURCE
        if recommended:network='220/380 V (fase-neutro / fase-fase)'
    return {'city':city,'uf':uf,'verifiedMunicipality':verified,'distributors':agents,'recommended':list(recommended),'options':list(PHASES),'network':network,'distributorSource':source,'standardSource':standard_source,'notice':'Confirme a fase e a tensão no imóvel ou na conta de energia. Referência regional não garante a ligação existente.'}
def _prewarm():
    # Baixa a lista nacional de cidades logo que o servidor liga, para a primeira busca não esperar o IBGE.
    try:national_municipalities()
    except Exception:pass
def install(app,g):
    threading.Thread(target=_prewarm,daemon=True).start()
    def auth(c):g['req_role'](c[1],{'owner','admin','manager','seller'})
    def valid_uf(uf):
        uf=uf.upper()
        if uf not in UF.values():raise HTTPException(422,'Selecione uma UF válida.')
        return uf
    @app.get('/api/proposal-grid/municipalities')
    def search(uf:str,q:str='',c=Depends(g['context'])):
        auth(c);uf=valid_uf(uf)
        try:rows=municipalities(uf)
        except (httpx.HTTPError,ValueError,KeyError,TypeError):return {'cities':[],'available':False}
        q=norm(q[:100]);matches=sorted((x for x in rows if q in norm(x['city'])),key=lambda x:norm(x['city']))
        return {'cities':matches[:100],'total':len(matches),'available':True}
    @app.get('/api/proposal-grid/city-search')
    def national_search(q:str='',c=Depends(g['context'])):
        auth(c);q=norm(q[:140])
        if len(q)<2:return {'cities':[],'matches':[],'available':True}
        try:rows=national_municipalities()
        except (httpx.HTTPError,ValueError,KeyError,TypeError,OSError):return {'cities':[],'matches':[],'available':False}
        hits=[x for x in rows if q in norm(x['city'])]
        exact=[x for x in hits if norm(x['city'])==q]
        names={}
        for x in sorted(hits,key=lambda x:(not norm(x['city']).startswith(q),norm(x['city']),x['uf'])):
            names.setdefault(norm(x['city']),x['city'])
        return {'cities':list(names.values())[:40],'matches':exact,'available':True}

    @app.get('/api/proposal-grid/city-state')
    def city_state(city:str,c=Depends(g['context'])):
        g['req_role'](c[1],{'owner','admin','manager','seller','administrative'});q=norm(city[:140])
        if not q:return {'matches':[]}
        try:rows=load_rows() or []
        except (OSError,ValueError,KeyError):rows=[]
        return {'matches':[{'city':r['city'],'uf':r['uf']} for r in rows if norm(r['city'])==q][:30]}
    @app.get('/api/proposal-grid/reference')
    def reference(uf:str,city:str,c=Depends(g['context'])):
        auth(c);uf=valid_uf(uf);city=city.strip()[:160]
        try:match=[x for x in municipalities(uf) if norm(x['city'])==norm(city)]
        except (httpx.HTTPError,ValueError,KeyError,TypeError):match=[]
        if len(match)!=1:return grid_reference(city,uf,[],False)
        row=match[0]
        return grid_reference(row['city'],uf,distributor_candidates(row['id']))
