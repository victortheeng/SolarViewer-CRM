"""Prospecting: tenant-local records, bounded external calls, human review."""
import os,re,json,hashlib,csv,io,unicodedata
from datetime import datetime,timezone,timedelta
from urllib.parse import urlsplit
import httpx
from fastapi import Depends,HTTPException,Request
from pydantic import BaseModel,Field
from sqlalchemy import Table,Column,String,Integer,MetaData,select,update
from sqlalchemy.exc import IntegrityError

CAPS={'tavily':900,'hunter':45,'cnpj':500,'ibge':100,'osm':60,'registry':180,'registry_batch':40,'prospect_ai':90,'aneel':30}
SEGMENTS={'Supermercados':40,'Padarias':36,'Academias':32,'Indústrias':40,'Restaurantes':32,'Farmácias':28,'Hotéis e pousadas':38,'Postos de combustível':30,'Outros':15}
class Radar(BaseModel):
    city:str=Field(min_length=2,max_length=100)
    uf:str=Field(pattern='^[A-Z]{2}$')
    segment:str=Field(min_length=2,max_length=80)
    web:bool=False
    structured:bool=False
class Cadence(BaseModel):
    kind:str=Field(default='standard',pattern='^(standard|short)$')
class ActionDone(BaseModel):
    index:int=Field(ge=0,le=7)
class SocialLink(BaseModel):
    instagram:str=Field(max_length=200)
class Prospect(BaseModel):
    name:str=Field(min_length=2,max_length=180)
    city:str=Field(default='',max_length=100)
    uf:str=Field(default='',max_length=2)
    segment:str=Field(default='Outros',max_length=80)
    cnpj:str=Field(default='',max_length=24)
    phone:str=Field(default='',max_length=40)
    email:str=Field(default='',max_length=150)
    website:str=Field(default='',max_length=500)
    address:str=Field(default='',max_length=250)
    source:str=Field(default='',max_length=500)
    notes:str=Field(default='',max_length=2000)
    status:str=Field(default='Novo',pattern='^(Novo|Abordado|Qualificado|Arquivado)$')
class SavedResult(BaseModel):
    resultId:str=Field(min_length=3,max_length=120)
    registryOnly:bool=False
class ContactLog(BaseModel):
    channel:str=Field(pattern='^(WhatsApp|Telefone|E-mail|Visita|Outro)$')
    outcome:str=Field(pattern='^(Sem resposta|Interessado|Sem interesse|Retorno agendado|Diagnóstico agendado)$')
    note:str=Field(default='',max_length=1000)
    nextDate:str=Field(default='',max_length=10)
class Analysis(BaseModel):
    note:str=Field(default='',max_length=1000)
    consent:bool=False
class ImportRows(BaseModel):
    csvText:str=Field(max_length=300000)
def stamp():return datetime.now(timezone.utc).isoformat()
def cnpj_clean(v):return re.sub(r'[.\-/\s]','',v or '').upper()
def domain(v):
    try:
        u=urlsplit(v if '://' in v else 'https://'+v)
        h=(u.hostname or '').lower().removeprefix('www.')
        return h if re.fullmatch(r'[a-z0-9.-]+\.[a-z]{2,63}',h) and not u.username and not u.password else ''
    except ValueError:return ''
def safe_url(v):
    try:
        u=urlsplit(v)
        return v[:500] if u.scheme in ('http','https') and u.hostname and not u.username and not u.password else ''
    except (TypeError,ValueError):return ''
def text(v,n=180):return str(v or '')[:n]
def score(p):
    energy=next((v for k,v in SEGMENTS.items() if normalized(k)==normalized(p.get('segment'))),15)
    # Missing data gets no points; this is a prioritization heuristic, not consumption or sale probability.
    size={'DEMAIS':20,'EMPRESA DE PEQUENO PORTE':12,'MICRO EMPRESA':6,'MICROEMPRESA':6}.get(str(p.get('porte','')).upper(),0)
    age=0
    try:age=min(15,max(0,datetime.now(timezone.utc).year-int(p.get('start','')[:4])))
    except (ValueError,TypeError):pass
    contact=(8 if p.get('phone') else 0)+(7 if p.get('email') or p.get('website') else 0)
    region=10 if p.get('city') and p.get('uf') else 0
    parts={'Segmento':energy,'Porte informado':size,'Tempo de atividade':age,'Contato disponível':contact,'Localização informada':region}
    segment=normalized(p.get('segment'))
    reasons=[]
    if any(x in segment for x in ('supermerc','atacarej','mercado','padari','farmac','restaur','hotel')):reasons.append('Investigar refrigeração e operação durante o dia.')
    if any(x in segment for x in ('academ','clinic','odont','hotel','industr')):reasons.append('Investigar climatização e equipamentos em funcionamento.')
    if not reasons:reasons.append('Confirmar horários de funcionamento e equipamentos de maior consumo.')
    reasons+=['Solicitar conta de energia e verificar área disponível para instalação.','Não há confirmação de consumo, telhado ou sistema fotovoltaico existente.']
    return {'total':sum(parts.values()),'parts':parts,'estimate':True,'energy':'Potencial do segmento; consumo real não confirmado','reasons':reasons}
def normalized(s):
    return ''.join(c for c in unicodedata.normalize('NFKD',str(s or '').casefold()) if not unicodedata.combining(c)).strip()
def category_filters(segment):
    q=normalized(segment)
    categories=[
        (('supermerc','atacarej','mercado'),[('shop','supermarket|convenience|wholesale')]),
        (('padari','panific'),[('shop','bakery')]),
        (('academ','fitness'),[('leisure','fitness_centre|sports_centre')]),
        (('restaur','lanchon','pizz','aliment'),[('amenity','restaurant|fast_food|cafe')]),
        (('farmac','drogari'),[('amenity','pharmacy')]),
        (('hotel','hoteis','pousada'),[('tourism','hotel|guest_house|hostel|motel')]),
        (('posto','combust'),[('amenity','fuel')]),
        (('clinic','dentist','hospital','odonto'),[('amenity','clinic|dentist|hospital|doctors'),('healthcare','clinic|dentist|hospital|doctor')]),
        (('barbear','cabel','salao'),[('shop','hairdresser|beauty')]),
        (('industr','fabric','fabrica'),[('man_made','works'),('industrial','factory|manufacturing')]),
        (('escola','colegio'),[('amenity','school|college|kindergarten')]),
        (('oficina','autopec'),[('shop','car_repair|car_parts')]),
        (('pet shop','petshop','veterin'),[('shop','pet'),('amenity','veterinary')]),
        (('lavander',),[('shop','laundry')]),
    ]
    return next((v for keys,v in categories if any(k in q for k in keys)),[])
def osm_query(b):
    city=json.dumps('^'+re.escape(b.city.strip())+chr(36),ensure_ascii=False)
    tags=category_filters(b.segment)
    if tags:
        terms=''.join('nwr(area.m)["name"]["'+k+'"'+('="'+x+'"' if x!='.+' else '')+'];' for k,v in tags for x in v.split('|'))
    else:
        pattern=json.dumps(re.escape(b.segment.strip()),ensure_ascii=False)
        terms='nwr(area.m)["name"~'+pattern+',i];'
    return '[out:json][timeout:12][maxsize:33554432];area["ISO3166-2"="BR-'+b.uf+'"]->.s;area(area.s)["boundary"="administrative"]["admin_level"="8"]["name"~'+city+',i]->.m;('+terms+');out tags center 35;'
def osm_companies(raw,b):
    results=[];seen=set()
    for e in raw.get('elements',[])[:35]:
        if not isinstance(e,dict):continue
        t=e.get('tags') or {};name=text(t.get('name'),180).strip()
        if not name or e.get('type') not in ('node','way','relation') or not isinstance(e.get('id'),int):continue
        address=' '.join(str(t.get(k) or '') for k in ('addr:street','addr:housenumber','addr:suburb')).strip()
        dedup=(normalized(name),normalized(address))
        if dedup in seen:continue
        seen.add(dedup)
        url='https://www.openstreetmap.org/'+e['type']+'/'+str(e['id'])
        p={'id':'osm:'+e['type']+':'+str(e['id']),'name':name,'city':b.city,'uf':b.uf,'segment':b.segment,'address':text(address,250),'phone':text(t.get('contact:phone') or t.get('phone'),40),'email':text(t.get('contact:email') or t.get('email'),150),'website':safe_url(t.get('contact:website') or t.get('website') or ''),'source':url,'sourceName':'OpenStreetMap','cnpj':text(t.get('ref:cnpj'),24),'status':'Encontrada','verified':False,'searchOnly':True}
        p['score']=score(p);results.append(p)
    return sorted(results,key=lambda p:(bool(p['phone'])+bool(p['website'])+bool(p['address']),p['name']),reverse=True)[:10]
def tavily_companies(raw,b):
    from prospect_extract import extract
    return extract(raw,b,safe_url,score)
def install(app,g):
    Record=g['Record'];ctx=g['context']
    quota=Table('sv_prospect_quota',MetaData(),Column('key',String(100),primary_key=True),Column('used',Integer,nullable=False))
    quota.create(g['engine'],checkfirst=True)
    def role(c):g['req_role'](c[1],{'owner','admin','manager','seller'})
    def key(provider):return provider+':'+datetime.now(timezone.utc).strftime('%Y-%m')
    def cap(provider):
        try:return max(0,min(CAPS[provider],int(os.getenv('SV_'+provider.upper()+'_LIMIT',str(CAPS[provider])))))
        except ValueError:return 0
    def reserve(d,provider):
        k=key(provider)
        if d.scalar(select(quota.c.used).where(quota.c.key==k)) is None:
            try:
                with d.begin_nested():d.execute(quota.insert().values(key=k,used=0))
            except IntegrityError:pass
        if d.execute(update(quota).where(quota.c.key==k,quota.c.used<cap(provider)).values(used=quota.c.used+1)).rowcount!=1:
            d.rollback();raise HTTPException(429,'Limite preventivo de '+provider+' atingido.')
        d.commit()
    def rows(d,u,kind='prospects'):
        return d.scalars(select(Record).where(Record.org_id==u.org_id,Record.kind==kind).order_by(Record.created.desc()).limit(2000)).all()
    def get(d,u,rid,kind='prospects'):
        r=d.get(Record,rid)
        if not r or r.org_id!=u.org_id or r.kind!=kind:raise HTTPException(404,'Registro não encontrado')
        return r
    def data(r):return {**json.loads(r.body),'id':r.id}
    def store(d,u,kind,p):
        r=Record(org_id=u.org_id,kind=kind,body=json.dumps(p,ensure_ascii=False));d.add(r);d.flush();return r
    def patch(d,r,p):r.body=json.dumps(p,ensure_ascii=False);r.updated=g['utc']();d.commit();return data(r)
    async def call(provider,d,method,url,**kwargs):
        reserve(d,provider)
        try:
            async with httpx.AsyncClient(timeout=15,follow_redirects=False) as client:
                r=await client.request(method,url,**kwargs)
                if r.status_code in (402,429):raise HTTPException(429,'Franquia do fornecedor indisponível; nenhuma alternativa paga será chamada.')
                if provider in ('registry','registry_batch') and r.status_code==410:raise HTTPException(410,'A fonte cadastral encerrou a consulta de empresas.')
                r.raise_for_status();x=r.json()
                if not isinstance(x,(dict,list)):raise ValueError()
                return x
        except (httpx.HTTPError,ValueError):raise HTTPException(502,'Fonte externa indisponível ou credencial inválida.') from None
    def registry_enabled():return os.getenv('SV_REGISTRY_ENABLED','0').strip().lower() in ('1','true','yes')
    async def registry_search(d,u,b):
        from prospect_registry import BASE,codes,items,municipality_code,company,enrich_batch
        if not registry_enabled():return []
        cnaes=codes(b.segment)
        if not cnaes:return []
        code=''
        for row in rows(d,u,'prospect_registry_city'):
            v=data(row)
            if v.get('uf')==b.uf and normalized(v.get('city'))==normalized(b.city):code=v.get('code','');break
        if not code:
            raw=await call('registry',d,'GET',BASE+'/api/v1/municipios',params={'uf':b.uf})
            code=municipality_code(raw,b.city)
            if not code:return []
            store(d,u,'prospect_registry_city',{'uf':b.uf,'city':b.city,'code':code});d.commit()
        found=[]
        for cnae in cnaes[:2]:
            raw=await call('registry',d,'GET',BASE+'/api/v1/filtro',params={'uf':b.uf,'municipio':code,'cnae':cnae,'limite':10})
            for item in items(raw)[:30]:
                p=company(item,b,score,active_filter=True,municipality=code)
                if p and not any(x['cnpj']==p['cnpj'] for x in found):found.append(p)
                if len(found)>=10:break
            if len(found)>=10:break
        if found and os.getenv('SV_REGISTRY_BATCH_ENABLED','0')=='1':
            try:
                raw=await call('registry_batch',d,'POST',BASE+'/api/v1/lote',json={'cnpjs':[p['cnpj'] for p in found]})
                found=enrich_batch(found,raw,b,score)
            except HTTPException:
                pass
        return found
    def merge_companies(registry,web):
        from prospect_registry import norm
        result=list(registry)
        for p in web:
            # Merge only exact CNPJ or exact name + matching phone/address.
            match=next((x for x in result if (x.get('cnpj') and p.get('cnpj') and x['cnpj']==p['cnpj']) or (not (x.get('cnpj') and p.get('cnpj') and x['cnpj']!=p['cnpj']) and norm(x['name'])==norm(p['name']) and ((x.get('phone') and p.get('phone') and re.sub(r'\D','',x['phone'])[-10:]==re.sub(r'\D','',p['phone'])[-10:]) or (x.get('address') and p.get('address') and norm(x['address'])==norm(p['address']))))),None)
            if not match:
                if not any(norm(x['name'])==norm(p['name']) and not (x.get('cnpj') and p.get('cnpj') and x['cnpj']!=p['cnpj']) for x in result):result.append(p)
                continue
            for field in ('cnpj','phone','email','website','address','legalName','tradeName','porte','cnae','start','registration'):
                if p.get(field) and not match.get(field):
                    match[field]=p[field];match.setdefault('fieldSources',{})[field]=p.get('fieldSources',{}).get(field,p.get('source',''))
            match['score']=score(match)
        return result
    def new(d,u,p):
        if p.get('cnpj'):
            p['cnpj']=cnpj_clean(p['cnpj'])
            if not re.fullmatch(r'[A-Z0-9]{12}[0-9]{2}',p['cnpj']):raise HTTPException(422,'CNPJ inválido')
        p['website']=safe_url(p.get('website',''))
        p['source']=safe_url(p.get('source',''))
        for r in rows(d,u):
            x=data(r)
            if (p.get('cnpj') and p['cnpj']==x.get('cnpj')) or (p['name'].casefold()==x.get('name','').casefold() and p.get('city','').casefold()==x.get('city','').casefold() and p.get('uf','')==x.get('uf','')):
                return x
        if len(rows(d,u))>=2000:raise HTTPException(409,'Limite de 2.000 registros de prospecção por empresa')
        p.update(score=score(p),created=stamp(),owner=u.name)
        r=store(d,u,'prospects',p);d.commit();return data(r)
    @app.get('/api/prospect/usage')
    def usage(c=Depends(ctx)):
        role(c);d,u,_=c
        return [{'name':k,'used':d.scalar(select(quota.c.used).where(quota.c.key==key(k))) or 0,'limit':cap(k),'configured':bool(os.getenv(k.upper()+'_API_KEY')) if k in ('tavily','hunter') else registry_enabled() if k=='registry' else registry_enabled() and os.getenv('SV_REGISTRY_BATCH_ENABLED','0')=='1' if k=='registry_batch' else bool(os.getenv('GROQ_API_KEY')) if k=='prospect_ai' else True,'period':'mês UTC','scope':'global da plataforma'} for k in CAPS]+[{'name':'groq','configured':bool(os.getenv('GROQ_API_KEY')),'period':'limites existentes de IA','used':None,'limit':None},{'name':'google','configured':False,'period':'desativado','used':None,'limit':None}]
    @app.get('/api/prospect')
    def listing(c=Depends(ctx)):
        role(c);d,u,_=c;return [data(r) for r in rows(d,u)]
    @app.post('/api/prospect')
    def save(b:Prospect,c=Depends(ctx)):
        role(c);d,u,_=c;return new(d,u,b.model_dump())
    @app.post('/api/prospect/import')
    def bulk(b:ImportRows,c=Depends(ctx)):
        role(c);d,u,_=c
        reader=csv.DictReader(io.StringIO(b.csvText.lstrip('\ufeff')),delimiter=';')
        if not reader.fieldnames or not {'name','city','uf','segment'}.issubset(reader.fieldnames):raise HTTPException(422,'Cabeçalho obrigatório: name;city;uf;segment')
        result=[]
        for i,row in enumerate(reader):
            if i>=100:break
            try:p=Prospect(**{k:v for k,v in row.items() if k in Prospect.model_fields and v is not None})
            except ValueError:raise HTTPException(422,'Linha inválida: '+str(i+2))
            result.append(new(d,u,p.model_dump()))
        return {'processed':len(result),'limitPerImport':100}
    @app.post('/api/prospect/radar')
    async def radar(b:Radar,c=Depends(ctx)):
        role(c);d,u,_=c
        local=[data(r) for r in rows(d,u) if normalized(data(r).get('city'))==normalized(b.city) and data(r).get('uf')==b.uf and normalized(data(r).get('segment'))==normalized(b.segment)]
        if b.structured:
            companies=local[:10]
            if len(companies)>=10 or not b.web:return {'companies':companies,'source':'Base própria','notice':''}
            digest='structured-v321:'+hashlib.sha256((normalized(b.segment)+'|'+normalized(b.city)+'|'+b.uf).encode()).hexdigest()
            cached=None
            for row in rows(d,u,'prospect_cache'):
                x=data(row)
                if x.get('key')==digest and x.get('expires','')>stamp():cached=x['results'];break
            notice=''
            if cached is None:
                cached=[];success=False
                try:
                    cached=await registry_search(d,u,b)
                    success=bool(cached)
                except HTTPException as exc:
                    notice='A fonte cadastral encerrou a consulta de empresas; usando fontes alternativas.' if exc.status_code==410 else 'Base cadastral temporariamente indisponível; usando fontes alternativas.'
                k=os.getenv('TAVILY_API_KEY')
                if k and len(cached)<10:
                    query=f'{b.segment} em {b.city} {b.uf} Brasil nome da empresa CNPJ razão social endereço telefone e-mail site oficial'
                    try:
                        raw=await call('tavily',d,'POST','https://api.tavily.com/search',headers={'Authorization':'Bearer '+k},json={'query':query,'search_depth':'basic','max_results':20,'include_answer':False,'include_raw_content':True,'auto_parameters':False})
                        cached=merge_companies(cached,tavily_companies(raw,b));success=True
                    except HTTPException:notice='Tavily indisponível; consultando fonte pública alternativa.'
                if len(cached)+len(companies)<10:
                    try:
                        raw=await call('osm',d,'POST','https://overpass.private.coffee/api/interpreter',data={'data':osm_query(b)},headers={'User-Agent':'SolarViewer CRM/317 (bounded interactive search)'})
                        cached=merge_companies(cached,osm_companies(raw,b));success=True
                    except HTTPException:
                        if not success:notice='Fontes externas temporariamente indisponíveis ou limite atingido.'
                if success:
                    for row in rows(d,u,'prospect_cache')[99:]:d.delete(row)
                    store(d,u,'prospect_cache',{'key':digest,'expires':(datetime.now(timezone.utc)+timedelta(days=7)).isoformat(),'results':cached});d.commit()
            seen={('cnpj:'+cnpj_clean(x['cnpj'])) if x.get('cnpj') else ('name:'+normalized(x.get('name'))) for x in companies}
            for p in cached:
                k=('cnpj:'+cnpj_clean(p['cnpj'])) if p.get('cnpj') else ('name:'+normalized(p.get('name')))
                if k in seen:continue
                seen.add(k);companies.append(p)
                if len(companies)>=10:break
            if len(companies)<10:notice=notice or 'As fontes retornaram menos de 10 empresas. Nenhum resultado foi inventado.'
            return {'companies':companies,'source':'Base cadastral (quando disponível), Tavily, OpenStreetMap e base própria','notice':notice}
        if not b.web:return {'local':local,'results':[],'source':'Base própria'}
        k=os.getenv('TAVILY_API_KEY')
        if not k:raise HTTPException(503,'Tavily não configurado')
        query=f'{b.segment} em {b.city} {b.uf} Brasil empresas comércio site oficial endereço telefone comercial'
        digest=hashlib.sha256(query.casefold().encode()).hexdigest()
        for row in rows(d,u,'prospect_cache'):
            x=data(row)
            if x.get('key')==digest and x.get('expires','')>stamp():return {'local':local,'results':x['results'],'source':'Tavily (cache)'}
        raw=await call('tavily',d,'POST','https://api.tavily.com/search',headers={'Authorization':'Bearer '+k},json={'query':query,'search_depth':'basic','max_results':8,'include_answer':False,'include_raw_content':False,'auto_parameters':False})
        results=[]
        for x in raw.get('results',[])[:8]:
            url=safe_url(x.get('url',''))
            if url:results.append({'title':text(x.get('title'),180),'url':url,'snippet':text(x.get('content'),700),'sourceName':'Tavily','city':b.city,'uf':b.uf,'segment':b.segment,'verified':False})
        # Keep at most 100 recent search caches per tenant.
        for row in rows(d,u,'prospect_cache')[99:]:d.delete(row)
        store(d,u,'prospect_cache',{'key':digest,'expires':(datetime.now(timezone.utc)+timedelta(days=7)).isoformat(),'results':results});d.commit()
        return {'local':local,'results':results,'source':'Tavily — resultados para conferência'}
    @app.get('/api/prospect/market/{uf}/{city}')
    async def market(uf:str,city:str,c=Depends(ctx)):
        role(c);d,u,_=c
        if not re.fullmatch(r'[A-Z]{2}',uf) or not 2<=len(city)<=100 or not re.fullmatch(r"[\w\s.'\-]+",city):raise HTTPException(422,'Município inválido')
        for row in rows(d,u,'prospect_market'):
            x=data(row)
            if x.get('uf')==uf and normalized(x.get('city'))==normalized(city) and x.get('expires','')>stamp():return x
        base='https://dadosabertos.aneel.gov.br/api/3/action/'
        pkg=await call('aneel',d,'GET',base+'package_show',params={'id':'relacao-de-empreendimentos-de-geracao-distribuida'})
        resources=(pkg.get('result') or {}).get('resources') or []
        # Never download the national dataset nor retrieve individual consumer records.
        resource=next((x for x in resources if x.get('datastore_active') and re.fullmatch(r'[a-f0-9-]{36}',str(x.get('id','')))),None)
        if not resource:raise HTTPException(503,'A ANEEL não disponibilizou tabela consultável neste momento.')
        rid=resource['id']
        meta=await call('aneel',d,'GET',base+'datastore_search',params={'resource_id':rid,'limit':0})
        names={x.get('id') for x in (meta.get('result') or {}).get('fields',[]) if isinstance(x,dict)}
        required={'SigUF','NomMunicipio','MdaPotenciaInstaladaKW','SigTipoGeracao'}
        if not required.issubset(names):raise HTTPException(503,'Estrutura da fonte ANEEL indisponível para agregação segura.')
        escaped=city.upper().replace("'","''")
        sql='SELECT COUNT(*) AS quantidade, SUM(CAST("MdaPotenciaInstaladaKW" AS numeric)) AS potencia_kw FROM "'+rid+'" WHERE UPPER("SigUF") = \''+uf+'\' AND UPPER("NomMunicipio") = \''+escaped+'\' AND "SigTipoGeracao" = \'UFV\''
        raw=await call('aneel',d,'GET',base+'datastore_search_sql',params={'sql':sql})
        rr=(raw.get('result') or {}).get('records') or []
        if not raw.get('success') or len(rr)!=1:raise HTTPException(503,'Indicadores ANEEL não disponíveis')
        try:count=int(rr[0]['quantidade']);kw=float(rr[0]['potencia_kw'] or 0)
        except (KeyError,ValueError,TypeError):raise HTTPException(503,'Indicadores ANEEL inválidos') from None
        import math
        if count<0 or not math.isfinite(kw) or kw<0:raise HTTPException(503,'Indicadores ANEEL inválidos')
        x={'uf':uf,'city':city,'count':count,'kw':kw,'source':'ANEEL · dados abertos MMGD','sourceUrl':'https://dadosabertos.aneel.gov.br/dataset/relacao-de-empreendimentos-de-geracao-distribuida','at':stamp(),'expires':(datetime.now(timezone.utc)+timedelta(days=7)).isoformat(),'notice':'Agregado municipal, não identifica empresas com energia solar nem estima mercado disponível.'}
        for row in rows(d,u,'prospect_market')[49:]:d.delete(row)
        store(d,u,'prospect_market',x);d.commit();return x
    @app.get('/api/prospect/municipalities/{uf}')
    async def cities(uf:str,c=Depends(ctx)):
        role(c);d,u,_=c
        if not re.fullmatch(r'[A-Z]{2}',uf):raise HTTPException(422,'UF inválida')
        for row in rows(d,u,'prospect_cities'):
            x=data(row)
            if x.get('uf')==uf:return x['cities']
        raw=await call('ibge',d,'GET','https://servicodados.ibge.gov.br/api/v1/localidades/estados/'+uf+'/municipios')
        cities=sorted({text(x.get('nome'),100) for x in raw if isinstance(x,dict) and x.get('nome')})
        store(d,u,'prospect_cities',{'uf':uf,'cities':cities});d.commit();return cities
    @app.post('/api/prospect/result-details')
    async def result_details(b:SavedResult,c=Depends(ctx)):
        role(c);d,u,_=c
        row=None;cache=None;match=None
        for candidate in rows(d,u,'prospect_cache'):
            obj=data(candidate)
            if obj.get('expires','')<=stamp():continue
            found=next((p for p in obj.get('results',[]) if p.get('id')==b.resultId and p.get('searchOnly')),None)
            if found:row,cache,match=candidate,obj,found;break
        if not match:raise HTTPException(404,'Resultado expirado. Faça uma nova pesquisa.')
        if match.get('detailsChecked','')>(datetime.now(timezone.utc)-timedelta(days=7)).isoformat():return match
        # A selected company is completed only against its exact CNPJ and locality.
        from prospect_registry import contact_fields,open_cnpj_record
        n=cnpj_clean(match.get('cnpj'))
        if b.registryOnly and match.get('registryLookupAt','')>(datetime.now(timezone.utc)-timedelta(days=7)).isoformat():return match
        if re.fullmatch(r'[A-Z0-9]{12}[0-9]{2}',n) and (not match.get('cnpjChecked') or not match.get('phone') or not match.get('email')):
            sources=[('BrasilAPI','https://brasilapi.com.br/api/cnpj/v1/'+n)] if n.isdigit() else []
            sources.append(('OpenCNPJ','https://api.opencnpj.com.br/cnpj/'+n))
            for source,url in sources:
                try:
                    obj=await call('cnpj',d,'GET',url)
                    if source=='OpenCNPJ':obj=open_cnpj_record(obj)
                    if cnpj_clean(str(obj.get('cnpj') or ''))!=n or normalized(obj.get('municipio'))!=normalized(match['city']) or obj.get('uf')!=match['uf']:continue
                    updates={'legalName':text(obj.get('razao_social')),'tradeName':text(obj.get('nome_fantasia')),'registration':text(obj.get('descricao_situacao_cadastral')),'porte':text(obj.get('porte')),'cnae':text(obj.get('cnae_fiscal_descricao')),'start':text(obj.get('data_inicio_atividade'),20),'address':text(' '.join(str(obj.get(k) or '') for k in ('logradouro','numero','bairro')),250),**contact_fields(obj)}
                    for field,value in updates.items():
                        if value.strip() and (field not in ('phone','email') or not match.get(field)):
                            match[field]=value;match.setdefault('fieldSources',{})[field]=url
                    match['cnpjChecked']=stamp();match['cnpjSource']=source
                    if match.get('phone') and match.get('email'):break
                except HTTPException as exc:
                    if exc.status_code==429:break
            match['registryLookupAt']=stamp()
        # Commit free cadastral results even when the optional web query fails.
        match['score']=score(match);cache.pop('id',None);row.body=json.dumps(cache,ensure_ascii=False);d.commit()
        k=os.getenv('TAVILY_API_KEY')
        if b.registryOnly or not k:return match
        q=Radar(city=match['city'],uf=match['uf'],segment=match['segment'])
        query=f'{match["name"]} {q.city} {q.uf} CNPJ razão social endereço telefone e-mail site oficial'
        raw=await call('tavily',d,'POST','https://api.tavily.com/search',headers={'Authorization':'Bearer '+k},json={'query':query,'search_depth':'basic','max_results':8,'include_answer':False,'include_raw_content':True,'auto_parameters':False})
        def identity(name):
            return re.sub(r'\W+',' ',re.sub(r'\b(?:ltda|s/a|sa|me|epp)\b','',normalized(name))).strip()
        same=[x for x in tavily_companies(raw,q) if identity(x['name'])==identity(match['name']) or (match.get('cnpj') and x.get('cnpj')==match['cnpj'])]
        compatible=[x for x in same if not (x.get('address') and match.get('address') and normalized(x['address'])!=normalized(match['address']) and not (x.get('cnpj') and x['cnpj']==match.get('cnpj')) and not (x.get('phone') and match.get('phone') and re.sub(r'\D','',x['phone'])[-10:]==re.sub(r'\D','',match['phone'])[-10:])) and not (x.get('cnpj') and match.get('cnpj') and x['cnpj']!=match['cnpj']) and not (x.get('phone') and match.get('phone') and re.sub(r'\D','',x['phone'])[-11:]!=re.sub(r'\D','',match['phone'])[-11:])]
        provenance=match.setdefault('fieldSources',{})
        for field in ('cnpj','phone','address','email','website','legalName','tradeName'):
            options={normalized(x[field]):x for x in compatible if x.get(field)}
            if not match.get(field) and len(options)==1:
                chosen=next(iter(options.values()));match[field]=chosen[field];provenance[field]=chosen.get('fieldSources',{}).get(field,chosen['source'])
        match['detailsChecked']=stamp();match['score']=score(match)
        cache.pop('id',None);row.body=json.dumps(cache,ensure_ascii=False);d.commit()
        return match
    @app.post('/api/prospect/save-result')
    def save_result(b:SavedResult,c=Depends(ctx)):
        role(c);d,u,_=c
        for r in rows(d,u):
            x=data(r)
            if x.get('resultId')==b.resultId:return x
        for row in rows(d,u,'prospect_cache'):
            cache=data(row)
            if cache.get('expires','')<=stamp():continue
            match=next((p for p in cache.get('results',[]) if p.get('id')==b.resultId and p.get('searchOnly')),None)
            if match:
                p=Prospect(**{k:v for k,v in match.items() if k in Prospect.model_fields and k!='status'}).model_dump()
                p.update(resultId=b.resultId,**{k:match[k] for k in ('sourceName','snippet','sourceTitle','fieldSources','legalName','tradeName','porte','cnae','cnaeCode','start','registration','sourceDate') if k in match})
                return new(d,u,p)
        raise HTTPException(404,'Resultado não encontrado ou expirado. Repita a pesquisa.')
    @app.post('/api/prospect/{rid}/contact-log')
    def contact_log(rid:str,b:ContactLog,c=Depends(ctx)):
        role(c);d,u,_=c;r=get(d,u,rid);p=data(r)
        if p.get('leadId') or p.get('status')=='Arquivado':raise HTTPException(409,'Oportunidade encerrada')
        if b.nextDate:
            try:datetime.strptime(b.nextDate,'%Y-%m-%d')
            except ValueError:raise HTTPException(422,'Data inválida')
        history=p.setdefault('contactHistory',[])
        history.append({**b.model_dump(),'at':stamp(),'by':u.name});p['contactHistory']=history[-100:]
        p['lastContact']=stamp();p['nextDate']=b.nextDate
        p['status']='Qualificado' if b.outcome in ('Interessado','Diagnóstico agendado') else 'Arquivado' if b.outcome=='Sem interesse' else 'Abordado'
        p.pop('id',None);return patch(d,r,p)
    @app.patch('/api/prospect/{rid}')
    def edit(rid:str,b:Prospect,c=Depends(ctx)):
        role(c);d,u,_=c;r=get(d,u,rid);p=data(r)
        if p.get('leadId'):raise HTTPException(409,'Oportunidade já convertida')
        x=b.model_dump();x['website']=safe_url(x['website']);x['source']=safe_url(x['source']);x['cnpj']=cnpj_clean(x['cnpj'])
        if x['cnpj'] and not re.fullmatch(r'[A-Z0-9]{12}[0-9]{2}',x['cnpj']):raise HTTPException(422,'CNPJ inválido')
        if x.get('cnpj')!=p.get('cnpj'):
            for key in ('cnpjChecked','cnpjSource','legalName','tradeName','porte','start','registration','cnae'):p.pop(key,None)
        if x.get('website')!=p.get('website'):
            for key in ('hunterDomain','hunterChecked','commercialEmails'):p.pop(key,None)
        p.update(x);p.pop('id',None);p['score']=score(p);return patch(d,r,p)
    @app.post('/api/prospect/{rid}/enrich')
    async def enrich(rid:str,c=Depends(ctx)):
        role(c);d,u,_=c;r=get(d,u,rid);p=data(r);n=cnpj_clean(p.get('cnpj'))
        if not re.fullmatch(r'[A-Z0-9]{12}[0-9]{2}',n):raise HTTPException(422,'Cadastre o CNPJ antes de consultar')
        if p.get('cnpjChecked') and p.get('cnpjChecked')>(datetime.now(timezone.utc)-timedelta(days=7)).isoformat():return p
        raw=None;source='BrasilAPI'
        if n.isdigit():
            try:raw=await call('cnpj',d,'GET','https://brasilapi.com.br/api/cnpj/v1/'+n)
            except HTTPException as e:
                if e.status_code==429:raise
        if not isinstance(raw,dict) or not raw.get('razao_social'):
            source='OpenCNPJ';raw=await call('cnpj',d,'GET','https://api.opencnpj.com.br/cnpj/'+n)
            e=raw.get('estabelecimento') or {}
            raw={**e,'razao_social':raw.get('razao_social'),'municipio':(e.get('cidade') or {}).get('nome'),'uf':(e.get('estado') or {}).get('sigla'),'porte':(raw.get('porte') or {}).get('descricao'),'descricao_situacao_cadastral':e.get('situacao_cadastral')}
        if not raw.get('razao_social'):raise HTTPException(502,'Cadastro não confirmado')
        p.update(legalName=text(raw.get('razao_social')),tradeName=text(raw.get('nome_fantasia')),city=text(raw.get('municipio') or p.get('city'),100),uf=text(raw.get('uf') or p.get('uf'),2),address=text(' '.join(str(raw.get(k) or '') for k in ('logradouro','numero','bairro')),250),porte=text(raw.get('porte')),start=text(raw.get('data_inicio_atividade'),20),registration=text(raw.get('descricao_situacao_cadastral')),cnae=text(raw.get('cnae_fiscal_descricao')),cnpjSource=source,cnpjChecked=stamp())
        from prospect_registry import contact_fields
        for field,value in contact_fields(raw).items():
            if value and not p.get(field):
                p[field]=value;p.setdefault('fieldSources',{})[field]=('https://brasilapi.com.br/api/cnpj/v1/' if source=='BrasilAPI' else 'https://api.opencnpj.com.br/cnpj/')+n
        p.pop('id',None);p['score']=score(p);return patch(d,r,p)
    @app.post('/api/prospect/{rid}/contacts')
    async def contacts(rid:str,c=Depends(ctx)):
        role(c);d,u,_=c;r=get(d,u,rid);p=data(r);k=os.getenv('HUNTER_API_KEY');host=domain(p.get('website',''))
        if not k:raise HTTPException(503,'Hunter não configurado')
        if not host:raise HTTPException(422,'Cadastre o site oficial confirmado da empresa')
        if p.get('hunterDomain')==host and p.get('hunterChecked','')>(datetime.now(timezone.utc)-timedelta(days=30)).isoformat():return p
        raw=await call('hunter',d,'GET','https://api.hunter.io/v2/domain-search',params={'domain':host,'api_key':k,'limit':1,'type':'generic'})
        emails=(raw.get('data') or {}).get('emails') or []
        p['commercialEmails']=[{'email':text(e.get('value'),150),'confidence':e.get('confidence')} for e in emails[:1] if e.get('type')=='generic' and e.get('value')]
        p['hunterDomain']=host;p['hunterChecked']=stamp();p.pop('id',None);return patch(d,r,p)
    async def analyze(c,note):
        if not os.getenv('GROQ_API_KEY') or g['ai_provider']()!='groq':raise HTTPException(503,'Groq gratuito não configurado; nenhum provedor pago será usado.')
        reserve(c[0],'prospect_ai')
        b=g['AIDraft'](task='summary',note=note[:1200])
        result=await g['ai_draft'](b,c)
        return {'text':result['draft'],'at':stamp(),'source':'Groq','notice':'Sugestão comercial; revisão humana necessária. Probabilidade não estimada.'}
    @app.post('/api/prospect/{rid}/analysis')
    async def analysis(rid:str,b:Analysis,c=Depends(ctx)):
        role(c);d,u,_=c;r=get(d,u,rid);p=data(r)
        if not b.consent:raise HTTPException(422,'Autorize o envio do contexto comercial sem dados pessoais à IA')
        x=await analyze(c,'Sugira abordagem solar, objeções a confirmar e próxima ação, sem inventar fatos. Segmento: '+p.get('segment','')+'; porte informado: '+p.get('porte','')+'; contexto sem dados pessoais: '+b.note)
        p.setdefault('analyses',[]).append(x);p['analyses']=p['analyses'][-10:];p.pop('id',None);return patch(d,r,p)
    @app.post('/api/prospect/{rid}/cadence')
    def cadence(rid:str,b:Cadence,c=Depends(ctx)):
        role(c);d,u,_=c;r=get(d,u,rid);p=data(r)
        if p.get('leadId') or p.get('status')=='Arquivado':raise HTTPException(409,'Oportunidade encerrada')
        if any(not x.get('done') for x in p.get('cadence',[])):raise HTTPException(409,'Já existe uma cadência em andamento')
        plan=[(0,'Enviar primeira mensagem'),(2,'Realizar primeiro retorno'),(5,'Convidar para diagnóstico'),(9,'Encerrar ou reagendar')]
        if b.kind=='short':plan=[(0,'Enviar primeira mensagem'),(3,'Realizar retorno')]
        now=datetime.now(timezone.utc)
        p['cadence']=[{'label':label,'due':(now+timedelta(days=days)).date().isoformat(),'done':False} for days,label in plan]
        p.pop('id',None);return patch(d,r,p)
    @app.post('/api/prospect/{rid}/cadence/done')
    def cadence_done(rid:str,b:ActionDone,c=Depends(ctx)):
        role(c);d,u,_=c;r=get(d,u,rid);p=data(r);items=p.get('cadence',[])
        if b.index>=len(items):raise HTTPException(404,'Ação não encontrada')
        if not items[b.index].get('done'):
            items[b.index]['done']=True;items[b.index]['doneAt']=stamp()
            if p.get('status')=='Novo':p['status']='Abordado'
            p['lastContact']=stamp()
        p.pop('id',None);return patch(d,r,p)
    @app.post('/api/prospect/{rid}/instagram')
    def instagram(rid:str,b:SocialLink,c=Depends(ctx)):
        role(c);d,u,_=c;r=get(d,u,rid);p=data(r)
        v=b.instagram.strip().rstrip('/')
        if v.startswith('@'):v=v[1:]
        elif 'instagram.com/' in v:
            url=urlsplit(v if '://' in v else 'https://'+v)
            if url.hostname not in ('instagram.com','www.instagram.com'):raise HTTPException(422,'Perfil inválido')
            v=url.path.strip('/')
        if v and not re.fullmatch(r'[A-Za-z0-9._]{1,30}',v):raise HTTPException(422,'Informe um perfil comercial válido')
        p['instagram']=v;p.pop('id',None);return patch(d,r,p)
    @app.post('/api/prospect/{rid}/web')
    async def website_search(rid:str,c=Depends(ctx)):
        role(c);d,u,_=c;r=get(d,u,rid);p=data(r)
        k=os.getenv('TAVILY_API_KEY')
        if not k:raise HTTPException(503,'Tavily não configurado')
        if p.get('webChecked','')>(datetime.now(timezone.utc)-timedelta(days=7)).isoformat():return p
        query=' '.join([p['name'],p.get('city',''),p.get('uf',''),'site oficial Instagram telefone comercial'])
        raw=await call('tavily',d,'POST','https://api.tavily.com/search',headers={'Authorization':'Bearer '+k},json={'query':query,'search_depth':'basic','max_results':5,'include_answer':False,'include_raw_content':False,'auto_parameters':False})
        p['webReferences']=[{'title':text(x.get('title'),180),'url':safe_url(x.get('url','')),'snippet':text(x.get('content'),500)} for x in raw.get('results',[])[:5] if safe_url(x.get('url',''))]
        p['webChecked']=stamp();p.pop('id',None);return patch(d,r,p)
    @app.post('/api/prospect/{rid}/convert')
    def convert(rid:str,c=Depends(ctx)):
        role(c);d,u,_=c
        r=d.scalar(select(Record).where(Record.id==rid,Record.org_id==u.org_id,Record.kind=='prospects').with_for_update())
        if not r:raise HTTPException(404,'Registro não encontrado')
        p=data(r)
        if p.get('leadId'):return {'leadId':p['leadId']}
        if p.get('status')=='Arquivado':raise HTTPException(409,'Reative a oportunidade antes de converter.')
        ld=g['clean']('leads',{'name':p.get('name'),'city':p.get('city',''),'state':p.get('uf',''),'cnpj':p.get('cnpj',''),'phone':p.get('phone',''),'email':p.get('email') or ((p.get('commercialEmails') or [{}])[0].get('email','')),'address':p.get('address',''),'source':'Prospecção','owner':u.name,'stage':'Proposta','leadBoard':'converted','pipelinePhase':'initial','next_contact':p.get('nextDate',''),'notes':p.get('notes','')})
        lead=store(d,u,'leads',ld);p['leadId']=lead.id;p['status']='Convertido';p.pop('id',None);r.body=json.dumps(p,ensure_ascii=False);d.commit();return {'leadId':lead.id}
    @app.get('/api/prospect/lead/{lid}/intelligence')
    def lead_intel(lid:str,c=Depends(ctx)):
        role(c);d,u,_=c;g['get_record'](d,u.org_id,'leads',lid)
        p=next((data(r) for r in rows(d,u) if data(r).get('leadId')==lid),None)
        history=[data(r) for r in rows(d,u,'commercial_analysis') if data(r).get('leadId')==lid][:10]
        return {'prospect':p,'history':history}
    @app.post('/api/prospect/lead/{lid}/intelligence')
    async def lead_analysis(lid:str,b:Analysis,c=Depends(ctx)):
        role(c);d,u,_=c;g['get_record'](d,u.org_id,'leads',lid)
        if not b.consent or not b.note.strip():raise HTTPException(422,'Informe histórico comercial anonimizado e autorize o uso da IA')
        x=await analyze(c,'Com base apenas nas interações comerciais relatadas, indique interesse observado, preferência de comunicação, objeção, próxima ação e mensagem sugerida. Não estime chance de fechamento nem perfil psicológico. Histórico anonimizado: '+b.note)
        x['leadId']=lid;store(d,u,'commercial_analysis',x);d.commit();return x
