"""Per-company sales proposal preferences and commercial estimates."""
import json,re,unicodedata,math
from fastapi import Depends,HTTPException
from pydantic import BaseModel,Field
from sqlalchemy import Column,String,Text,select
PHASES=['Monofásico 127 V','Monofásico 220 V','Bifásico 127/220 V','Bifásico 220/380 V','Trifásico 127/220 V','Trifásico 220/380 V']
def norm(s):
    return ' '.join(re.sub(r'[^a-z0-9]+',' ',''.join(c for c in unicodedata.normalize('NFKD',str(s or '').lower()) if not unicodedata.combining(c))).split())
def unique_brands(values):
    result={}
    for v in values:
        if not isinstance(v,str):continue
        v=' '.join(v.split())
        key=norm(v)
        if key and len(v)<=100:result.setdefault(key,v)
    return sorted(result.values(),key=norm)

def estimate_generation(kwp):
    return round(float(kwp or 0)*80/.62,2)
def estimate_area(panels):
    return round(int(panels or 0)*2.8,2)
def panels_fit(width,length):
    return math.floor(float(width)*float(length)/2.8) if width>0 and length>0 else 0

def region_phases(city,rules):
    k=norm(city)
    keys={norm(a):v for a,v in rules.items()}
    if k in keys:return keys[k]
    m=re.search(r'(?:[-/,]|\s)\s*([A-Za-z]{2})\s*$',str(city or ''))
    return keys.get(norm(m.group(1)),PHASES) if m else keys.get(k,PHASES)
def validate_phase(city,phase,rules):
    allowed=region_phases(city,rules)
    if allowed!=PHASES and phase not in allowed:raise HTTPException(422,'Fase e tensão não habilitadas para a região configurada pela empresa.')
BRAND_CATEGORIES={'module':'Módulos fotovoltaicos','inverter':'Inversores','micro':'Microinversores','protection':'Proteção elétrica','structure':'Estruturas','battery':'Baterias','other':'Outros componentes','all':'Todas as categorias (bloqueios anteriores)'}
def brand_category(item):
    k=norm(item.get('kind')); n=norm(item.get('name'))
    if 'microinversor' in n or 'microinversor' in k or 'micro inverter' in n:return 'micro'
    if 'inversor' in k or 'inverter' in k:return 'inverter'
    if any(x in k for x in ('modulo','painel','module')):return 'module'
    if any(x in k+' '+n for x in ('disjuntor','dps','fusivel','string box','protecao','breaker')):return 'protection'
    if 'estrutura' in k or 'structure' in k:return 'structure'
    if 'bateria' in k or 'battery' in k:return 'battery'
    return 'other'
def brand_groups(items,excluded=()):
    groups={k:[] for k in BRAND_CATEGORIES}
    for item in items:
        if item.get('brand'):groups[brand_category(item)].append(item['brand'])
    for entry in excluded:
        category,sep,brand=entry.partition('::')
        groups[category if sep and category in groups else 'all'].append(brand if sep and category in groups else entry)
    return {k:unique_brands(v) for k,v in groups.items() if v}
def allowed_brand(item,excluded):
    for x in [item,*(item.get('components') or []),*(item.get('kitComponents') or [])]:
        name=' '+norm(' '.join(str(x.get(k) or '') for k in ('name','model','manufacturer','inverter','module')))+' '
        brand=norm(x.get('brand'))
        for b in excluded:
            category,sep,value=b.partition('::')
            if sep and category in BRAND_CATEGORIES:
                if category!='all' and brand_category(x)!=category:continue
                k=norm(value)
            else:k=norm(b)
            if k and (k==brand or ' '+k+' ' in name):return False
    return True
def short_equipment(item):
    name=str(item.get('name') or '').strip()
    kind=norm(item.get('kind'))
    if not name:return str(item.get('kind') or 'Equipamento')
    module=kind in ('modulo','painel','modulo fotovoltaico') or bool(re.match(r'(?i)^(m[oó]dulo|painel)\b',name))
    inv=kind=='inversor' or bool(re.match(r'(?i)^inversor\b',name))
    if not (module or inv):return name
    brand=str(item.get('brand') or '').strip()
    if not brand:
        rest=re.sub(r'(?i)^(?:m[oó]dulo|painel|inversor)\s+(?:solar\s+|fotovoltaico\s+)?','',name)
        m=re.match(r'[A-Za-z][A-Za-z0-9-]*',rest)
        brand=m.group() if m else ''
    brand=brand.title() if brand.isupper() else brand
    m=re.search(r'(?i)(\d+(?:[.,]\d+)?)\s*(kW|Wp|W)\b',name)
    power=m.group(1)+('kW' if m.group(2).lower()=='kw' else 'W') if m else ''
    if not power and item.get('power'):
        try:
            w=float(item['power'])
            power=f'{w/1000:g}kW' if inv else f'{w:g}W'
        except (TypeError,ValueError):pass
    if not brand or not power:return name[:150]
    suffix=' bifacial' if module and 'bifacial' in norm(name) else ''
    if inv and 'hibrido' in norm(name):suffix=' híbrido'
    return ('Módulo' if module else 'Inversor')+' '+brand+' '+power+suffix
def equipment_rows(items):
    rows=[]
    for i in items:
        if i.get('kitComponents'):
            rows.extend({**c,'quantity':c.get('quantity',0)*i.get('quantity',1)} for c in i['kitComponents'] if norm(c.get('kind')) in ('modulo','inversor','bateria'))
        else:rows.append(i)
    return rows
class ServiceOption(BaseModel):
    name:str=Field(min_length=1,max_length=150)
    unit:str=Field(pattern='^(projeto|placa|serviço|visita|unidade)
    excludedBrands:list[str]=Field(default_factory=list,max_length=100)
    regionalPhases:dict[str,list[str]]=Field(default_factory=dict,max_length=200)
    templateId:str=Field(default='',max_length=100)
    services:list[ServiceOption]=Field(default_factory=default_services,max_length=100)
def install(app,g):
    Base=g['Base'];ctx=g['context'];role=g['req_role']
    class CompanyPolicy(Base):
        __tablename__='sv_proposal_policy'
        id=Column(String,primary_key=True)
        body=Column(Text,nullable=False)
    Base.metadata.create_all(g['engine'])
    def get(d,oid):
        r=d.get(CompanyPolicy,oid)
        return Policy.model_validate_json(r.body).model_copy(update={'regionalPhases':{}}) if r else Policy()
    g['sv_proposal_policy']=get
    def catalog_allowed(d,oid,item):return allowed_brand(item,get(d,oid).excludedBrands)
    g['sv_catalog_allowed']=catalog_allowed
    @app.get('/api/proposal-policy')
    def read(c=Depends(ctx)):
        d,u,_=c;role(u,{'owner','admin','manager','seller'});return get(d,u.org_id)
    @app.get('/api/proposal-policy/brands')
    def brands(c=Depends(ctx)):
        d,u,_=c;role(u,{'owner','admin','manager'})
        R=g['Record']
        excluded=get(d,u.org_id).excludedBrands
        items=[json.loads(r.body) for r in d.scalars(select(R).where(R.org_id==u.org_id,R.kind=='equipment'))]
        return {'brands':unique_brands([x.get('brand') for x in items]+[b.partition('::')[-1] for b in excluded]),'groups':brand_groups(items,excluded)}
    @app.get('/api/proposal-policy/clients')
    def clients(q:str='',c=Depends(ctx)):
        d,u,_=c;role(u,{'owner','admin','manager','seller'})
        query=norm(q)
        if len(query)<2 or len(query)>160:return []
        R=g['Record'];rows=[]
        for r in d.scalars(select(R).where(R.org_id==u.org_id,R.kind=='leads').order_by(R.updated.desc()).execution_options(yield_per=200)):
            x=g['serialize'](r)
            if query in norm(x.get('name')):rows.append({k:x.get(k) for k in ('id','name','phone','city','state','consumption','kwp','latitude','longitude')})
            if len(rows)>=30:break
        return rows
    @app.get('/api/proposal-policy/services')
    def services(c=Depends(ctx)):
        d,u,_=c;role(u,{'owner','admin','manager','seller'})
        return [s for s in get(d,u.org_id).services if s.active or u.role in {'owner','admin'}]
    @app.put('/api/proposal-policy/services')
    def save_services(b:list[ServiceOption],c=Depends(ctx)):
        d,u,_=c;role(u,{'owner','admin'})
        if len(b)>100 or any(not norm(x.name) for x in b) or len({norm(x.name) for x in b})!=len(b):raise HTTPException(422,'Informe até 100 serviços distintos.')
        p=get(d,u.org_id);p.services=b
        d.merge(CompanyPolicy(id=u.org_id,body=p.model_dump_json()));g['add_audit'](d,u,u.org_id,'proposal.services',{});d.commit();return b
    @app.put('/api/proposal-policy')
    def save(b:Policy,c=Depends(ctx)):
        d,u,_=c;role(u,{'owner','admin','manager'})
        if any(len(x.strip())>100 for x in b.excludedBrands):raise HTTPException(422,'Marca muito longa.')
        b.excludedBrands=unique_brands(b.excludedBrands)
        b.services=get(d,u.org_id).services  # service catalog has separate owner/admin access
        b.regionalPhases={}  # compatibility with older clients; never enforce per-company regional restrictions
        if b.templateId and not g['sv_template_is_mapped'](d,u.org_id,b.templateId):raise HTTPException(422,'Modelo próprio não está pronto ou não pertence à empresa.')
        d.merge(CompanyPolicy(id=u.org_id,body=b.model_dump_json()))
        g['add_audit'](d,u,u.org_id,'proposal.policy',{});d.commit();return b
)
    price:float=Field(default=0,ge=0,le=1e8)
    active:bool=True

def default_services():
    return [ServiceOption(name=n,unit=u) for n,u in [
        ('Projeto fotovoltaico','projeto'),('Projeto elétrico','projeto'),
        ('Instalação fotovoltaica','placa'),('Instalação avulsa de módulos','placa'),
        ('Lavagem de placas solares','placa'),('Manutenção preventiva','serviço'),
        ('Manutenção corretiva','serviço'),('Visita técnica','visita'),
        ('Homologação fotovoltaica','projeto'),('Venda avulsa de módulos','unidade')]]

class Policy(BaseModel):
    excludedBrands:list[str]=Field(default_factory=list,max_length=100)
    regionalPhases:dict[str,list[str]]=Field(default_factory=dict,max_length=200)
    templateId:str=Field(default='',max_length=100)
def install(app,g):
    Base=g['Base'];ctx=g['context'];role=g['req_role']
    class CompanyPolicy(Base):
        __tablename__='sv_proposal_policy'
        id=Column(String,primary_key=True)
        body=Column(Text,nullable=False)
    Base.metadata.create_all(g['engine'])
    def get(d,oid):
        r=d.get(CompanyPolicy,oid)
        return Policy.model_validate_json(r.body).model_copy(update={'regionalPhases':{}}) if r else Policy()
    g['sv_proposal_policy']=get
    def catalog_allowed(d,oid,item):return allowed_brand(item,get(d,oid).excludedBrands)
    g['sv_catalog_allowed']=catalog_allowed
    @app.get('/api/proposal-policy')
    def read(c=Depends(ctx)):
        d,u,_=c;role(u,{'owner','admin','manager','seller'});return get(d,u.org_id)
    @app.get('/api/proposal-policy/brands')
    def brands(c=Depends(ctx)):
        d,u,_=c;role(u,{'owner','admin','manager'})
        R=g['Record']
        excluded=get(d,u.org_id).excludedBrands
        items=[json.loads(r.body) for r in d.scalars(select(R).where(R.org_id==u.org_id,R.kind=='equipment'))]
        return {'brands':unique_brands([x.get('brand') for x in items]+[b.partition('::')[-1] for b in excluded]),'groups':brand_groups(items,excluded)}
    @app.get('/api/proposal-policy/clients')
    def clients(q:str='',c=Depends(ctx)):
        d,u,_=c;role(u,{'owner','admin','manager','seller'})
        query=norm(q)
        if len(query)<2 or len(query)>160:return []
        R=g['Record'];rows=[]
        for r in d.scalars(select(R).where(R.org_id==u.org_id,R.kind=='leads').order_by(R.updated.desc()).execution_options(yield_per=200)):
            x=g['serialize'](r)
            if query in norm(x.get('name')):rows.append({k:x.get(k) for k in ('id','name','phone','city','state','consumption','kwp','latitude','longitude')})
            if len(rows)>=30:break
        return rows
    @app.put('/api/proposal-policy')
    def save(b:Policy,c=Depends(ctx)):
        d,u,_=c;role(u,{'owner','admin','manager'})
        if any(len(x.strip())>100 for x in b.excludedBrands):raise HTTPException(422,'Marca muito longa.')
        b.excludedBrands=unique_brands(b.excludedBrands)
        b.regionalPhases={}  # compatibility with older clients; never enforce per-company regional restrictions
        if b.templateId and not g['sv_template_is_mapped'](d,u.org_id,b.templateId):raise HTTPException(422,'Modelo próprio não está pronto ou não pertence à empresa.')
        d.merge(CompanyPolicy(id=u.org_id,body=b.model_dump_json()))
        g['add_audit'](d,u,u.org_id,'proposal.policy',{});d.commit();return b
