"""Prospecting: tenant-local records, bounded external calls, human review."""
import os,re,json,hashlib,csv,io,unicodedata
from datetime import datetime,timezone,timedelta
from urllib.parse import urlsplit
import httpx
from fastapi import Depends,HTTPException,Request
from pydantic import BaseModel,Field
from sqlalchemy import Table,Column,String,Integer,MetaData,select,update
from sqlalchemy.exc import IntegrityError

CAPS={'tavily':900,'hunter':45,'cnpj':500,'ibge':100,'osm':60}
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
    energy=SEGMENTS.get(p.get('segment'),15)
    # Missing data gets no points; this is a prioritization heuristic, not consumption or sale probability.
    size={'DEMAIS':20,'EMPRESA DE PEQUENO PORTE':12,'MICRO EMPRESA':6,'MICROEMPRESA':6}.get(str(p.get('porte','')).upper(),0)
    age=0
    try:age=min(15,max(0,datetime.now(timezone.utc).year-int(p.get('start','')[:4])))
    except (ValueError,TypeError):pass
    contact=(8 if p.get('phone') else 0)+(7 if p.get('email') or p.get('website') else 0)
    region=10 if p.get('city') and p.get('uf') else 0
    parts={'Segmento':energy,'Porte informado':size,'Tempo de atividade':age,'Contato disponível':contact,'Localização informada':region}
    return {'total':sum(parts.values()),'parts':parts,'estimate':True,'energy':'Potencial do segmento; consumo real não confirmado'}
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
    city=json.dumps('^'+re.escape(b.city.strip())+'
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
                r.raise_for_status();x=r.json()
                if not isinstance(x,(dict,list)):raise ValueError()
                return x
        except (httpx.HTTPError,ValueError):raise HTTPException(502,'Fonte externa indisponível ou credencial inválida.') from None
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
        return [{'name':k,'used':d.scalar(select(quota.c.used).where(quota.c.key==key(k))) or 0,'limit':cap(k),'configured':bool(os.getenv(k.upper()+'_API_KEY')) if k in ('tavily','hunter') else True,'period':'mês UTC','scope':'global da plataforma'} for k in CAPS]+[{'name':'groq','configured':bool(os.getenv('GROQ_API_KEY')),'period':'limites existentes de IA','used':None,'limit':None},{'name':'google','configured':False,'period':'desativado','used':None,'limit':None}]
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
            local=local[:10]
            if len(local)>=10 or not b.web:return {'companies':local,'source':'Base própria','notice':''}
            digest='structured:'+hashlib.sha256((normalized(b.segment)+'|'+normalized(b.city)+'|'+b.uf).encode()).hexdigest()
            cached=None
            for row in rows(d,u,'prospect_cache'):
                x=data(row)
                if x.get('key')==digest and x.get('expires','')>stamp():cached=x['results'];break
            notice=''
            if cached is None:
                try:
                    raw=await call('osm',d,'POST','https://overpass-api.de/api/interpreter',data={'data':osm_query(b)},headers={'User-Agent':'SolarViewer CRM/316 (bounded interactive search)'})
                    cached=osm_companies(raw,b)
                    for row in rows(d,u,'prospect_cache')[99:]:d.delete(row)
                    store(d,u,'prospect_cache',{'key':digest,'expires':(datetime.now(timezone.utc)+timedelta(days=7)).isoformat(),'results':cached});d.commit()
                except HTTPException as err:
                    cached=[];notice='Fonte pública temporariamente indisponível ou limite de consultas alcançado.'
            unique={(normalized(x.get('name')),normalized(x.get('address'))) for x in local}
            companies=list(local)
            for p in cached:
                k=(normalized(p.get('name')),normalized(p.get('address')))
                if k in unique:continue
                unique.add(k);companies.append(p)
                if len(companies)>=10:break
            return {'companies':companies,'source':'Base própria e OpenStreetMap','notice':notice or ('A fonte pública retornou menos de 10 empresas. Nenhum resultado foi inventado.' if len(companies)<10 else '')}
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
    @app.patch('/api/prospect/{rid}')
    def edit(rid:str,b:Prospect,c=Depends(ctx)):
        role(c);d,u,_=c;r=get(d,u,rid);p=data(r)
        if p.get('leadId'):raise HTTPException(409,'Oportunidade já convertida')
        x=b.model_dump();x['website']=safe_url(x['website']);x['source']=safe_url(x['source']);x['cnpj']=cnpj_clean(x['cnpj'])
        if x['cnpj'] and not re.fullmatch(r'[A-Z0-9]{12}[0-9]{2}',x['cnpj']):raise HTTPException(422,'CNPJ inválido')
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
        p.update(legalName=text(raw.get('razao_social')),tradeName=text(raw.get('nome_fantasia')),city=text(raw.get('municipio') or p.get('city'),100),uf=text(raw.get('uf') or p.get('uf'),2),address=text(' '.join(str(raw.get(k) or '') for k in ('logradouro','numero','bairro')),250),porte=text(raw.get('porte')),start=text(raw.get('data_inicio_atividade'),20),registration=text(raw.get('descricao_situacao_cadastral')),cnpjSource=source,cnpjChecked=stamp())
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
        ld=g['clean']('leads',{'name':p.get('name'),'city':p.get('city',''),'state':p.get('uf',''),'cnpj':p.get('cnpj',''),'phone':p.get('phone',''),'email':p.get('email',''),'address':p.get('address',''),'source':'Prospecção','owner':u.name,'stage':'Proposta','leadBoard':'converted','pipelinePhase':'initial','notes':p.get('notes','')})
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
,ensure_ascii=False)
    tags=category_filters(b.segment)
    if tags:
        terms=''.join('nwr(area.m)["name"]["'+k+'"~"^('+v+')$"];' for k,v in tags)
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
                r.raise_for_status();x=r.json()
                if not isinstance(x,(dict,list)):raise ValueError()
                return x
        except (httpx.HTTPError,ValueError):raise HTTPException(502,'Fonte externa indisponível ou credencial inválida.') from None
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
        return [{'name':k,'used':d.scalar(select(quota.c.used).where(quota.c.key==key(k))) or 0,'limit':cap(k),'configured':bool(os.getenv(k.upper()+'_API_KEY')) if k in ('tavily','hunter') else True,'period':'mês UTC','scope':'global da plataforma'} for k in CAPS]+[{'name':'groq','configured':bool(os.getenv('GROQ_API_KEY')),'period':'limites existentes de IA','used':None,'limit':None},{'name':'google','configured':False,'period':'desativado','used':None,'limit':None}]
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
        local=[data(r) for r in rows(d,u) if data(r).get('city','').casefold()==b.city.casefold() and data(r).get('uf')==b.uf and data(r).get('segment','').casefold()==b.segment.casefold()]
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
    @app.patch('/api/prospect/{rid}')
    def edit(rid:str,b:Prospect,c=Depends(ctx)):
        role(c);d,u,_=c;r=get(d,u,rid);p=data(r)
        if p.get('leadId'):raise HTTPException(409,'Oportunidade já convertida')
        x=b.model_dump();x['website']=safe_url(x['website']);x['source']=safe_url(x['source']);x['cnpj']=cnpj_clean(x['cnpj'])
        if x['cnpj'] and not re.fullmatch(r'[A-Z0-9]{12}[0-9]{2}',x['cnpj']):raise HTTPException(422,'CNPJ inválido')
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
        p.update(legalName=text(raw.get('razao_social')),tradeName=text(raw.get('nome_fantasia')),city=text(raw.get('municipio') or p.get('city'),100),uf=text(raw.get('uf') or p.get('uf'),2),address=text(' '.join(str(raw.get(k) or '') for k in ('logradouro','numero','bairro')),250),porte=text(raw.get('porte')),start=text(raw.get('data_inicio_atividade'),20),registration=text(raw.get('descricao_situacao_cadastral')),cnpjSource=source,cnpjChecked=stamp())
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
        ld=g['clean']('leads',{'name':p.get('name'),'city':p.get('city',''),'state':p.get('uf',''),'cnpj':p.get('cnpj',''),'phone':p.get('phone',''),'email':p.get('email',''),'address':p.get('address',''),'source':'Prospecção','owner':u.name,'stage':'Proposta','leadBoard':'converted','pipelinePhase':'initial','notes':p.get('notes','')})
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
