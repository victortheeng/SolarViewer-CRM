"""V16 add-on: tenant-scoped productivity and read-only Deye pilot."""
import os,json,re,hashlib,math,base64,asyncio,io
from datetime import date,timedelta
from fastapi import Depends,HTTPException,Request,UploadFile,File,Form
from fastapi.responses import Response
from sqlalchemy import Column,String,Text,Integer,DateTime,select,func
from pydantic import BaseModel,Field
import httpx

REGIONS={'am':'https://us1-developer.deyecloud.com','eu':'https://eu1-developer.deyecloud.com'}
async def deye_call(client,cfg,path,body,token=None,params=None):
    stage={'account/token':'autenticação','account/info':'consulta de empresas','station/list':'lista de usinas','station/history':'histórico','station/device':'lista de dispositivos'}.get(path,'consulta')
    try:
        r=await client.post(REGIONS[cfg['region']]+'/v1.0/'+path,json=body,params=params,headers={'Authorization':'Bearer '+token} if token else {})
    except httpx.TimeoutException:
        raise HTTPException(502,f'Deye [{stage}]: tempo de resposta excedido.') from None
    except httpx.RequestError:
        raise HTTPException(502,f'Deye [{stage}]: falha de rede, DNS ou TLS.') from None
    if r.status_code==429:raise HTTPException(429,f'Deye [{stage}]: limite de consultas atingido.')
    try:x=r.json()
    except (ValueError,TypeError):x=None
    # Do not return raw provider messages, request URLs, headers or bodies.
    code=str(x.get('code','')) if isinstance(x,dict) else ''
    suffix=f'; código Deye {code}' if re.fullmatch(r'[0-9]{1,10}',code) else ''
    if not 200<=r.status_code<300:
        raise HTTPException(502,f'Deye [{stage}]: HTTP {r.status_code}{suffix}.')
    if not isinstance(x,dict):raise HTTPException(502,f'Deye [{stage}]: resposta não é um objeto JSON válido.')
    if x.get('success') is False:
        raise HTTPException(502,f'Deye [{stage}]: solicitação recusada (HTTP {r.status_code}{suffix}).')
    return x
async def deye_auth(client,cfg):
    body={'appSecret':cfg['appSecret'],'email':cfg['email'].strip(),'password':hashlib.sha256(cfg['password'].encode()).hexdigest()}
    if cfg.get('companyId'):
        cid=str(cfg['companyId']).strip()
        if not re.fullmatch(r'[0-9]{1,19}',cid) or not 0<int(cid)<=2**63-1:
            raise HTTPException(422,'Deye: Company ID deve ser um identificador numérico válido.')
        body['companyId']=int(cid)
    auth=await deye_call(client,cfg,'account/token',body,params={'appId':cfg['appId']});token=auth.get('accessToken')
    if not isinstance(token,str) or not token:raise HTTPException(502,'Deye [autenticação]: resposta sem token de acesso.')
    return token
async def deye_company_hint(client,cfg,token):
    if cfg.get('companyId'):return
    try:info=await deye_call(client,cfg,'account/info',{},token)
    except HTTPException as exc:
        if exc.status_code==429:raise
        return
    orgs=info.get('orgInfoList')
    ids=[]
    if isinstance(orgs,list):
        for org in orgs:
            cid=str(org.get('companyId','')) if isinstance(org,dict) else ''
            if re.fullmatch(r'[0-9]{1,19}',cid) and 0<int(cid)<=2**63-1 and cid not in ids:ids.append(cid)
    if ids:
        raise HTTPException(422,'Deye: autenticação aprovada. Company ID: '+', '.join(ids[:5])+'. Informe o ID da empresa correta e repita o teste após 1 minuto.')
async def fetch_stations(cfg):
    async with httpx.AsyncClient(timeout=20,follow_redirects=False) as client:
        token=await deye_auth(client,cfg);out=[]
        for page in range(1,6):
            try:result=await deye_call(client,cfg,'station/list',{'page':page,'size':100},token)
            except HTTPException as exc:
                # Business accounts may be rejected before a list is returned.
                if page==1 and exc.status_code!=429:await deye_company_hint(client,cfg,token)
                raise HTTPException(exc.status_code,'Deye: token recebido. '+str(exc.detail)) from None
            rows=result.get('stationList')
            if page==1 and (rows is None or rows==[]):await deye_company_hint(client,cfg,token)
            total=result.get('total')
            zero=type(total) is int and total==0
            if page==1 and rows is None and result.get('success') is True and zero:rows=[]
            if not isinstance(rows,list) or (page==1 and not rows and type(total) is int and total>0):
                raise HTTPException(502,'Deye: token recebido, mas resposta sem uma lista válida de usinas. Confira Company ID e Station Monitoring.')
            for s in rows:
                if not isinstance(s,dict) or s.get('id') is None:continue
                out.append({k:s.get(k) for k in ('id','name','connectionStatus','generationPower','installedCapacity','lastUpdateTime')})
            if len(rows)<100:break
        return out
async def fetch_station_detail(cfg,sid,start,end):
    # Daily buckets (granularity 2); only show data with explicit year/month/day fields.
    async with httpx.AsyncClient(timeout=20,follow_redirects=False) as client:
        token=await deye_auth(client,cfg)
        history=await deye_call(client,cfg,'station/history',{'stationId':int(sid),'granularity':2,'startAt':start,'endAt':end},token)
        if not isinstance(history.get('stationDataItems'),list):raise HTTPException(502,'Deye: histórico indisponível.')
        days={}
        for x in history['stationDataItems']:
            try:
                day=date(int(x['year']),int(x['month']),int(x['day'])).isoformat();val=float(x['generationValue'])
                if start<=day<=end and math.isfinite(val) and val>=0:days[day]=val
            except (ValueError,TypeError,KeyError):continue
        devices=[];warning=''
        try:
            r=await deye_call(client,cfg,'station/device',{'stationId':int(sid),'page':1,'size':100},token)
            devices=[{k:x.get(k) for k in ('deviceSn','deviceType','connectStatus')} for x in r.get('deviceListItems',[]) if isinstance(x,dict)]
        except HTTPException:warning='Lista de dispositivos não retornada; confira permissão Device Monitoring.'
        return {'days':[{'date':k,'generation':v} for k,v in sorted(days.items())],'devices':devices,'warning':warning}

class DeyeInput(BaseModel):
    appId:str=Field(default='',max_length=200)
    appSecret:str=Field(default='',max_length=300)
    email:str=Field(min_length=3,max_length=254)
    password:str=Field(min_length=1,max_length=256)
    region:str=Field(default='am',pattern='^(am|eu)$')
    companyId:str=Field(default='',max_length=30)
class BrandInput(BaseModel):
    logo:str|None=Field(default=None,max_length=700000)
    displayName:str=Field(default='',max_length=150)
    color:str=Field(default='#7652AC',pattern='^#[0-9a-fA-F]{6}$')
    contact:str=Field(default='',max_length=150)
    secondaryColor:str=Field(default='#7652AC',pattern='^#[0-9a-fA-F]{6}$')
    useBrandColor:bool=False
    crmColor:str|None=Field(default=None,pattern='^#[0-9a-fA-F]{6}$')
    crmSecondaryColor:str|None=Field(default=None,pattern='^#[0-9a-fA-F]{6}$')
    crmDisplayName:str|None=Field(default=None,max_length=150)
    crmTexture:str|None=Field(default=None,pattern='^(none|noise|grid|dots|lines)
    pdfStyle:str=Field(default='modern',pattern='^(modern|classic)$')
    pdfTitle:str=Field(default='Proposta comercial de energia solar',max_length=120)
    intro:str=Field(default='',max_length=2000)
    footer:str=Field(default='',max_length=250)
    guarantees:str=Field(default='',max_length=2000)
    pdfSubtitle:str=Field(default='',max_length=180)
    howTitle:str=Field(default='',max_length=120)
    howText:str=Field(default='',max_length=2000)
    guaranteeTitle:str=Field(default='',max_length=120)
    systemTitle:str=Field(default='',max_length=120)
    includedText:str=Field(default='',max_length=2000)
    investmentTitle:str=Field(default='',max_length=120)
    nextSteps:str=Field(default='',max_length=2000)
    showHow:bool=True
    showGuarantees:bool=True
    showIncluded:bool=True
    showNextSteps:bool=True
    showGeneration:bool=True
    showEquipment:bool=True
    showPhotos:bool=True
    showPayment:bool=True
class SupportInput(BaseModel):
    subject:str=Field(min_length=3,max_length=150)
    message:str=Field(min_length=5,max_length=3000)
class ReplyInput(BaseModel):
    reply:str=Field(min_length=1,max_length=3000)
    closed:bool=False
class AILimitInput(BaseModel):
    orgId:str=Field(min_length=1,max_length=100)
    limit:int|None=Field(default=None,ge=0,le=1000)
class Expense(BaseModel):
    name:str=Field(min_length=2,max_length=150)
    cents:int=Field(gt=0,le=100000000)
    day:date
class DraftInput(BaseModel):
    data:dict
    recordId:str=Field(default="",max_length=80)
class Duplicates(BaseModel):
    email:str=Field(default="",max_length=254)
    phone:str=Field(default="",max_length=80)
class ChatSave(BaseModel):
    id:str|None=None
    title:str=Field(min_length=1,max_length=100)
    messages:list[dict]=Field(max_length=40)
class ConfigInput(BaseModel):
    deyeEnabled:bool|None=None
    deyeShared:bool|None=None
    deyeAuto:bool|None=None
    deyePlans:list[str]|None=Field(default=None,max_length=3)
    appId:str|None=Field(default=None,max_length=200)
    appSecret:str|None=Field(default=None,max_length=300)
    groqKey:str|None=Field(default=None,max_length=500)
    smtpHost:str|None=Field(default=None,max_length=200)
    smtpUser:str|None=Field(default=None,max_length=254)
    smtpPassword:str|None=Field(default=None,max_length=500)
    smtpFrom:str|None=Field(default=None,max_length=300)
    aiDaily:int|None=Field(default=None,ge=0,le=1000)

def install(app,g,admin_context):
    Base,Record=g['Base'],g['Record'];db,ctx,utc,ident=g['db'],g['context'],g['utc'],g['ident'];role=g['req_role'];Config=g['PlatformConfig']
    class Trash(Base):
        __tablename__='v16_trash';id=Column(String,primary_key=True);org_id=Column(String,index=True);kind=Column(String);body=Column(Text);created=Column(DateTime);deleted=Column(DateTime,default=utc)
    class Setting(Base):
        __tablename__='v16_settings';key=Column(String,primary_key=True);value=Column(Text,nullable=False)
    class Ticket(Base):
        __tablename__='v16_support';id=Column(String,primary_key=True,default=ident);org_id=Column(String,index=True);subject=Column(String);message=Column(Text);reply=Column(Text,default='');closed=Column(Integer,default=0);created=Column(DateTime,default=utc)
    class Entry(Base):
        __tablename__='v16_expenses';id=Column(String,primary_key=True,default=ident);name=Column(String);cents=Column(Integer);day=Column(String)
    class Chat(Base):
        __tablename__='v16_chats';id=Column(String,primary_key=True,default=ident);org_id=Column(String,index=True);user_id=Column(String,index=True);body=Column(Text);updated=Column(DateTime,default=utc)
    class Attachment(Base):
        __tablename__='v16_files';id=Column(String,primary_key=True,default=ident);org_id=Column(String,index=True);name=Column(String);mime=Column(String);data=Column(Text);created=Column(DateTime,default=utc)
    Base.metadata.create_all(g['engine']);g['TrashV16']=Trash
    def read(d,key,default=None):
        r=d.get(Setting,key);return json.loads(r.value) if r else default
    def write(d,key,val):
        r=d.get(Setting,key)
        if not r:r=Setting(key=key);d.add(r)
        r.value=json.dumps(val,ensure_ascii=False)
    def enc(obj):
        if not g['FERNET']:raise HTTPException(503,'Configure APP_ENCRYPTION_KEY antes de salvar credenciais.')
        return g['FERNET'].encrypt(json.dumps(obj).encode()).decode()
    def dec(s):
        try:return json.loads(g['FERNET'].decrypt(s.encode()))
        except Exception:raise HTTPException(503,'Credenciais indisponíveis. Confira a chave de criptografia original.')
    envmap={'groqKey':'GROQ_API_KEY','smtpHost':'SMTP_HOST','smtpUser':'SMTP_USER','smtpPassword':'SMTP_PASSWORD','smtpFrom':'SMTP_FROM','aiDaily':'GROQ_DAILY_REQUEST_LIMIT'}
    with g['SessionLocal']() as d:
        stored=read(d,'platform:env')
        if stored:
            try:os.environ.update(dec(stored))
            except HTTPException:pass # Existing .env remains usable; panel reports encryption problem.
    def global_status(d):
        return {'deyeEnabled':bool(read(d,'deye:enabled',False)),'deyeShared':bool(read(d,'deye:shared',False)),'deyeAuto':bool(read(d,'deye:auto',False)),'deyePlans':read(d,'deye:plans',['starter','pro','business']),'deyeUsage':read(d,'deye:usage:'+utc().date().isoformat(),0),'deyeAppConfigured':bool(read(d,'deye:app')),'groqConfigured':bool(os.getenv('GROQ_API_KEY')),'smtpConfigured':bool(os.getenv('SMTP_HOST') and os.getenv('SMTP_FROM')),'encryption':bool(g['FERNET']),'aiDaily':os.getenv('GROQ_DAILY_REQUEST_LIMIT','60')}
    @app.get('/api/platform/v16/integrations')
    def integrations(a=Depends(admin_context)):return global_status(a[0])
    @app.post('/api/platform/v16/integrations')
    def save_integrations(body:ConfigInput,a=Depends(admin_context)):
        d,admin,_=a;v=body.model_dump(exclude_none=True)
        if v.get('deyeShared') is True and not (read(d,'deye:app') or (v.get('appId') and v.get('appSecret'))):raise HTTPException(422,'Configure a aplicação antes de permitir compartilhamento.')
        if 'deyePlans' in v:
            if set(v['deyePlans'])-{'starter','pro','business'}:raise HTTPException(422,'Plano inválido')
            write(d,'deye:plans',v['deyePlans'])
        if 'deyeAuto' in v:write(d,'deye:auto',v['deyeAuto'])
        if 'deyeEnabled' in v:write(d,'deye:enabled',v['deyeEnabled'])
        if 'deyeShared' in v:write(d,'deye:shared',v['deyeShared'])
        if v.get('appId') or v.get('appSecret'):
            if not v.get('appId') or not v.get('appSecret'):raise HTTPException(422,'Informe ambas as chaves Deye.')
            write(d,'deye:app',enc({'appId':v['appId'],'appSecret':v['appSecret']}))
        changes={envmap[k]:str(v[k]) for k in envmap if k in v and v[k]!=''}
        if changes:
            old=read(d,'platform:env');new=dec(old) if old else {};new.update(changes);write(d,'platform:env',enc(new))
        d.add(g['PlatformAudit'](admin_id=admin.id,action='integrations.update',detail=json.dumps({'fields':list(v)})));d.commit();os.environ.update(changes)
        return global_status(d)
    @app.post('/api/platform/v16/deye/test')
    async def test_deye(body:DeyeInput,a=Depends(admin_context)):
        cfg=body.model_dump();stored=read(a[0],'deye:app')
        if not cfg['appId'] and not cfg['appSecret'] and stored:cfg.update(dec(stored))
        if not cfg['appId'] or not cfg['appSecret']:raise HTTPException(422,'Informe as chaves da aplicação.')
        reserve(a[0],'deye:admin-test');stations=await fetch_stations(cfg);return {'ok':True,'count':len(stations)}
    def available(d,oid):
        org=d.get(g['Org'],oid)
        return bool(org and read(d,'deye:enabled',False) and (g['module_enabled'](d,oid,'deye') if org.plan=='custom' else org.plan in read(d,'deye:plans',['starter','pro','business'])))
    def station_limit(d,oid):
        org=d.get(g['Org'],oid);return {'starter':10,'pro':100,'business':500,'custom':500}.get(org.plan,0) if org else 0
    def deye_state(d,u):
        k='deye:'+u.org_id
        return {'enabled':available(d,u.org_id),'stationLimit':station_limit(d,u.org_id),'sharedAllowed':bool(read(d,'deye:shared',False)),'connected':bool(read(d,k+':cred')),'stations':read(d,k+':stations',[])[:station_limit(d,u.org_id)] if available(d,u.org_id) else [],'syncedAt':read(d,k+':at')}
    g['sv354_deye_state']=deye_state
    @app.get('/api/v16/deye')
    def deye_status(c=Depends(ctx)):return deye_state(c[0],c[1])
    @app.post('/api/v16/deye/connect')
    async def connect(body:DeyeInput,c=Depends(ctx)):
        d,u,_=c;role(u,{'owner','admin'});k='deye:'+u.org_id
        if not available(d,u.org_id):raise HTTPException(403,'Deye desativada para sua empresa pela administração.')
        cfg=body.model_dump();shared=not cfg['appId'] and not cfg['appSecret']
        if shared:
            if not read(d,'deye:shared',False):raise HTTPException(403,'Use a aplicação própria autorizada da integradora.')
            cfg.update(dec(read(d,'deye:app')))
        if not cfg['appId'] or not cfg['appSecret']:raise HTTPException(422,'Informe as duas chaves da aplicação.')
        encrypted=enc({**body.model_dump(),'shared':shared})
        reserve(d,k)
        rows=(await fetch_stations(cfg))[:station_limit(d,u.org_id)]
        if not available(d,u.org_id):raise HTTPException(403,'Integração desativada.')
        for cached in d.scalars(select(Setting).where(Setting.key.like(k+':history:%'))):d.delete(cached)
        write(d,k+':cred',encrypted);write(d,k+':stations',rows);write(d,k+':at',utc().isoformat()+'Z');d.commit();return deye_state(d,u)
    def reserve(d,k):
        from datetime import datetime
        last=read(d,k+':attempt')
        if last and (utc()-datetime.fromisoformat(last)).total_seconds()<60:raise HTTPException(429,'Aguarde um minuto entre consultas Deye.')
        day=utc().date().isoformat();n=read(d,'deye:usage:'+day,0)
        if n>=60:raise HTTPException(429,'Limite diário local de sincronizações Deye atingido.')
        write(d,k+':attempt',utc().isoformat());write(d,'deye:usage:'+day,n+1);d.commit()
    async def sync_org(d,oid):
        k='deye:'+oid
        if not available(d,oid) or not g['paid_access'](d,oid):raise HTTPException(403,'Deye indisponível para esta empresa.')
        raw=read(d,k+':cred')
        if not raw:raise HTTPException(409,'Conecte uma conta primeiro.')
        cfg=dec(raw)
        if cfg.get('shared'):
            if not read(d,'deye:shared',False):raise HTTPException(403,'Compartilhamento desativado.')
            cfg.update(dec(read(d,'deye:app')))
        reserve(d,k);rows=(await fetch_stations(cfg))[:station_limit(d,oid)]
        d.expire_all()
        if read(d,k+':cred')!=raw or not available(d,oid):raise HTTPException(409,'Conexão alterada durante a consulta.')
        write(d,k+':stations',rows);write(d,k+':at',utc().isoformat()+'Z');d.commit()
    @app.post('/api/v16/deye/sync')
    async def sync(c=Depends(ctx)):
        d,u,_=c;role(u,{'owner','admin','manager'});await sync_org(d,u.org_id);return deye_state(d,u)
    @app.post('/api/v16/deye/history/{sid}')
    async def history(sid:str,c=Depends(ctx)):
        d,u,_=c;k='deye:'+u.org_id
        if not available(d,u.org_id):raise HTTPException(403,'Deye indisponível para seu plano.')
        if not sid.isdigit() or not any(str(s['id'])==sid for s in read(d,k+':stations',[])[:station_limit(d,u.org_id)]):raise HTTPException(404,'Usina não encontrada na conta conectada.')
        raw=read(d,k+':cred')
        if not raw:raise HTTPException(409,'Conecte uma conta primeiro.')
        cfg=dec(raw)
        if cfg.get('shared'):
            if not read(d,'deye:shared',False):raise HTTPException(403,'Compartilhamento desativado.')
            cfg.update(dec(read(d,'deye:app')))
        end=date.fromisoformat(g['business_day']());start=end-timedelta(days=29)
        cachekey=k+':history:'+sid
        cached=read(d,cachekey)
        from datetime import datetime
        if cached and (utc()-datetime.fromisoformat(cached['at'])).total_seconds()<3600:return cached['data']
        reserve(d,k);data=await fetch_station_detail(cfg,sid,start.isoformat(),end.isoformat());d.expire_all()
        if read(d,k+':cred')!=raw or not available(d,u.org_id):raise HTTPException(409,'Conexão alterada.')
        write(d,cachekey,{'at':utc().isoformat(),'data':data});d.commit();return data
    @app.post('/api/v16/deye/import/{sid}')
    def import_station(sid:str,c=Depends(ctx)):
        d,u,_=c;role(u,{'owner','admin','manager'});g['write_kind']('plants',u)
        if not available(d,u.org_id):raise HTTPException(403,'Deye indisponível para seu plano.')
        station=next((s for s in read(d,'deye:'+u.org_id+':stations',[])[:station_limit(d,u.org_id)] if str(s['id'])==sid),None)
        if station is None:raise HTTPException(404,'Usina não encontrada na conta conectada.')
        for r in d.scalars(select(Record).where(Record.org_id==u.org_id,Record.kind=='plants')):
            if json.loads(r.body).get('deyeStationId')==sid:return {'id':r.id,'created':False}
        data={'name':str(station.get('name') or 'Usina Deye '+sid)[:150],'inverter':'Deye','deyeStationId':sid,'status':'Pendente'}
        r=Record(org_id=u.org_id,kind='plants',body=json.dumps(data,ensure_ascii=False));d.add(r);d.commit();return {'id':r.id,'created':True}
    # Single-process deployment. Opt-in only; automatic synchronization does not run when server is off.
    worker=None
    async def auto_worker():
        while True:
            await asyncio.sleep(60)
            try:
                with g['SessionLocal']() as d:
                    if not read(d,'deye:auto',False):continue
                    ids=[r.key.split(':')[1] for r in d.scalars(select(Setting).where(Setting.key.like('deye:%:cred')))]
                for oid in ids:
                    try:
                        with g['SessionLocal']() as d:
                            from datetime import datetime
                            last=read(d,'deye:'+oid+':attempt')
                            if last and (utc()-datetime.fromisoformat(last)).total_seconds()<3600:continue
                            await sync_org(d,oid)
                    except (HTTPException,ValueError,TypeError):continue
            except Exception:
                # Do not log credentials or raw third-party errors. Manual sync exposes a sanitized error.
                continue
    @app.on_event('startup')
    async def start_auto():
        nonlocal worker
        worker=asyncio.create_task(auto_worker())
    @app.on_event('shutdown')
    async def stop_auto():
        if worker:
            worker.cancel()
            try:await worker
            except asyncio.CancelledError:pass
    @app.post('/api/v16/deye/disconnect')
    def disconnect(c=Depends(ctx)):
        d,u,_=c;role(u,{'owner','admin'});k='deye:'+u.org_id
        for cached in d.scalars(select(Setting).where(Setting.key.like(k+':history:%'))):d.delete(cached)
        for suffix in (':cred',':stations',':at'):
            r=d.get(Setting,k+suffix)
            if r:d.delete(r)
        d.commit();return deye_state(d,u)
    @app.get('/api/v16/brand')
    def get_brand(c=Depends(ctx)):return read(c[0],'brand:'+c[1].org_id,{})
    @app.post('/api/v16/brand')
    def brand(body:BrandInput,c=Depends(ctx)):
        d,u,_=c;role(u,{'owner','admin'});old=read(d,'brand:'+u.org_id,{});value={**old,**body.model_dump(exclude={'logo','crmLogo'},exclude_unset=True)};value.pop('logo',None)
        if body.logo is not None:
            if body.logo:
                try:
                    from PIL import Image
                    raw=base64.b64decode(body.logo,validate=True)
                    if len(raw)>500000:raise ValueError()
                    im=Image.open(io.BytesIO(raw))
                    if im.format not in ('PNG','JPEG') or im.width*im.height>4000000:raise ValueError()
                    im.thumbnail((400,200));output=io.BytesIO();im.convert('RGBA').save(output,format='PNG')
                    value['logo']=base64.b64encode(output.getvalue()).decode()
                except Exception:raise HTTPException(422,'Logotipo inválido. Use PNG/JPEG de até 500 KB e 4 megapixels.')
        elif old.get('logo'):value['logo']=old['logo']
        if body.crmLogo is not None:
            if body.crmLogo:
                try:
                    from PIL import Image
                    raw=base64.b64decode(body.crmLogo,validate=True)
                    if len(raw)>500000:raise ValueError()
                    im=Image.open(io.BytesIO(raw))
                    if im.format not in ('PNG','JPEG') or im.width*im.height>4000000:raise ValueError()
                    im.thumbnail((600,300));output=io.BytesIO();im.convert('RGBA').save(output,format='PNG')
                    value['crmLogo']=base64.b64encode(output.getvalue()).decode()
                except Exception:raise HTTPException(422,'Logotipo inválido. Use PNG/JPEG de até 500 KB.')
            else:value['crmLogo']=''
        write(d,'brand:'+u.org_id,value);d.commit();return value
    g['v16_brand']=lambda d,oid:read(d,'brand:'+oid,{})
    def ticket(t):return {'id':t.id,'orgId':t.org_id,'subject':t.subject,'message':t.message,'reply':t.reply or '', 'closed':bool(t.closed),'created':t.created.isoformat()}
    @app.get('/api/v16/support')
    def support(c=Depends(ctx)):
        d,u,_=c;return [ticket(t) for t in d.scalars(select(Ticket).where(Ticket.org_id==u.org_id).order_by(Ticket.created.desc()).limit(100))]
    @app.post('/api/v16/support')
    def new_support(body:SupportInput,c=Depends(ctx)):
        d,u,_=c;role(u,{'owner','admin','manager','seller','technician'});t=Ticket(org_id=u.org_id,**body.model_dump());d.add(t);d.commit();return ticket(t)
    @app.get('/api/platform/v16/support')
    def admin_support(a=Depends(admin_context)):return [ticket(t) for t in a[0].scalars(select(Ticket).order_by(Ticket.created.desc()).limit(200))]
    @app.post('/api/platform/v16/support/{rid}')
    def reply(rid:str,body:ReplyInput,a=Depends(admin_context)):
        d=a[0];t=d.get(Ticket,rid)
        if not t:raise HTTPException(404,'Chamado não encontrado')
        t.reply=body.reply;t.closed=int(body.closed);d.commit();return ticket(t)
    def effective_limit(d,oid):
        override=read(d,'ai:limit:'+oid)
        return override if override is not None else g['ai_limit'](d.get(g['Org'],oid).plan)
    g['v16_ai_limit']=effective_limit
    @app.get('/api/platform/v16/ai')
    def ai_usage(a=Depends(admin_context)):
        d=a[0];month=utc().strftime('%Y-%m');M=g['AIUsage'];out=[]
        for o in d.scalars(select(g['Org']).order_by(g['Org'].name).limit(1000)):
            used=d.scalar(select(M.requests).where(M.org_id==o.id,M.month==month)) or 0
            out.append({'id':o.id,'name':o.name,'plan':o.plan,'used':used,'limit':effective_limit(d,o.id),'override':read(d,'ai:limit:'+o.id)})
        return out
    @app.post('/api/platform/v16/ai')
    def set_ai_limit(body:AILimitInput,a=Depends(admin_context)):
        d,admin,_=a
        if not d.get(g['Org'],body.orgId):raise HTTPException(404,'Empresa não encontrada')
        write(d,'ai:limit:'+body.orgId,body.limit);d.commit();return {'ok':True}
    @app.get('/api/platform/v16/finance')
    def finance(a=Depends(admin_context)):
        d=a[0];month=g['business_day']()[:7];P=g['ManualPayment'];revenue=d.scalar(select(func.sum(P.amount_cents)).where(P.paid_on.like(month+'%'))) or 0
        expenses=[{'id':x.id,'name':x.name,'day':x.day,'cents':x.cents} for x in d.scalars(select(Entry).order_by(Entry.day.desc()).limit(500))];total=d.scalar(select(func.sum(Entry.cents)).where(Entry.day.like(month+'%'))) or 0
        return {'month':month,'revenue':revenue,'expenses':total,'balance':revenue-total,'entries':expenses}
    @app.post('/api/platform/v16/finance')
    def expense(body:Expense,a=Depends(admin_context)):
        if body.day.isoformat()>g['business_day']():raise HTTPException(422,'Data futura.')
        d=a[0];d.add(Entry(name=body.name,cents=body.cents,day=body.day.isoformat()));d.commit();return finance(a)
    @app.get('/api/v16/trash')
    def trash(c=Depends(ctx)):
        d,u,_=c;role(u,{'owner','admin'});out=[]
        for t in d.scalars(select(Trash).where(Trash.org_id==u.org_id).order_by(Trash.deleted.desc()).limit(500)):
            try:g['read_kind'](t.kind,u)
            except HTTPException:continue
            v=json.loads(t.body);out.append({'id':t.id,'kind':t.kind,'name':v.get('name') or v.get('title') or t.kind,'deleted':t.deleted.isoformat()})
        return out
    @app.post('/api/v16/trash/{rid}')
    def restore(rid:str,c=Depends(ctx)):
        d,u,_=c;role(u,{'owner','admin'});t=d.get(Trash,rid)
        if not t or t.org_id!=u.org_id:raise HTTPException(404,'Registro não encontrado')
        g['write_kind'](t.kind,u);g['validate_links'](d,u,t.kind,json.loads(t.body))
        if d.get(Record,rid):raise HTTPException(409,'Registro já existente')
        d.add(Record(id=t.id,org_id=u.org_id,kind=t.kind,body=t.body,created=t.created));d.delete(t);d.commit();return {'ok':True}
    @app.get('/api/v16/chats')
    def chats(c=Depends(ctx)):
        d,u,_=c;return [{'id':x.id,**json.loads(x.body)} for x in d.scalars(select(Chat).where(Chat.org_id==u.org_id,Chat.user_id==u.id).order_by(Chat.updated.desc()).limit(50))]
    @app.post('/api/v16/chats')
    def save_chat(body:ChatSave,c=Depends(ctx)):
        d,u,_=c;role(u,{'owner','admin','manager','seller'})
        if any(set(m)!={'role','content'} or m['role'] not in ('user','assistant') or not isinstance(m['content'],str) or len(m['content'])>8000 for m in body.messages):raise HTTPException(422,'Mensagens inválidas')
        if body.id:
            x=d.get(Chat,body.id)
            if not x or x.org_id!=u.org_id or x.user_id!=u.id:raise HTTPException(404,'Conversa não encontrada')
        else:
            if (d.scalar(select(func.count()).select_from(Chat).where(Chat.user_id==u.id)) or 0)>=50:raise HTTPException(409,'Limite de conversas atingido.')
            x=Chat(org_id=u.org_id,user_id=u.id);d.add(x)
        x.body=json.dumps(body.model_dump(exclude={'id'}),ensure_ascii=False);x.updated=utc();d.commit();return {'id':x.id}
    @app.get('/api/v16/files')
    def files(c=Depends(ctx)):
        d,u,_=c;return [{'id':x.id,'name':x.name,'mime':x.mime} for x in d.scalars(select(Attachment).where(Attachment.org_id==u.org_id).limit(100))]
    @app.post('/api/v16/files')
    async def upload(file:UploadFile=File(...),name:str=Form(default='',max_length=150),c=Depends(ctx)):
        d,u,_=c;role(u,{'owner','admin','manager','seller','technician'});raw=await file.read(5*1024*1024+1)
        if len(raw)>5*1024*1024:raise HTTPException(413,'Limite de 5 MB')
        mime= 'application/pdf' if raw.startswith(b'%PDF-') else 'image/png' if raw.startswith(b'\x89PNG\r\n\x1a\n') else 'image/jpeg' if raw.startswith(b'\xff\xd8\xff') else None
        if not raw:raise HTTPException(422,'Arquivo vazio.')
        if not mime:mime='application/octet-stream'
        if mime.startswith('image/'):
            from v17 import safe_image
            raw=safe_image(raw);mime='image/jpeg'
        # PDF remains download-only; a magic header alone is not antivirus scanning.
        if (d.scalar(select(func.count()).select_from(Attachment).where(Attachment.org_id==u.org_id)) or 0)>=100:raise HTTPException(409,'Limite de 100 arquivos')
        name=(name.strip() or file.filename or 'arquivo').replace('\\','/').split('/')[-1][:150];name=re.sub(r'[\x00-\x1f\x7f]','',name).strip() or 'arquivo';x=Attachment(org_id=u.org_id,name=name,mime=mime,data=base64.b64encode(raw).decode());d.add(x);d.commit();return {'id':x.id,'name':name}
    @app.get('/api/v16/files/{rid}')
    def download(rid:str,c=Depends(ctx)):
        d,u,_=c;x=d.get(Attachment,rid)
        if not x or x.org_id!=u.org_id:raise HTTPException(404,'Arquivo não encontrado')
        from urllib.parse import quote
        return Response(base64.b64decode(x.data),media_type=x.mime,headers={'Content-Disposition':"attachment; filename*=UTF-8''"+quote(x.name,safe=''),'X-Content-Type-Options':'nosniff'})
    @app.get('/api/v16/lookup/{kind}/{number}')
    async def lookup(kind:str,number:str,req:Request,c=Depends(ctx)):
        g['req_role'](c[1],{'owner','admin','manager','seller'})
        n=re.sub(r'[.\-/\s]','',number).upper()
        if kind=='cep' and re.fullmatch(r'[0-9]{8}',n):
            urls=[('ViaCEP','https://viacep.com.br/ws/'+n+'/json/')]
        elif kind=='cnpj' and re.fullmatch(r'[A-Z0-9]{12}[0-9]{2}',n):
            urls=([('BrasilAPI','https://brasilapi.com.br/api/cnpj/v1/'+n)] if n.isdigit() else [])+[('OpenCNPJ','https://api.opencnpj.com.br/cnpj/'+n)]
        else:raise HTTPException(422,'Número inválido')
        g['throttle'](req,'public-lookup:'+c[1].id)
        fields=('logradouro','numero','complemento','bairro','localidade','uf','municipio','razao_social','nome_fantasia','cep','data_inicio_atividade','cnae_fiscal','cnae_fiscal_descricao','descricao_situacao_cadastral','porte')
        async with httpx.AsyncClient(timeout=8,follow_redirects=False) as client:
            for source,url in urls:
                try:
                    r=await client.get(url);r.raise_for_status();x=r.json()
                    if not isinstance(x,dict) or x.get('erro'):continue
                    if source=='OpenCNPJ':
                        e=x.get('estabelecimento') or {}
                        if not isinstance(e,dict) or not x.get('razao_social'):continue
                        cnae=e.get('atividade_principal') or {}
                        x={**e,'razao_social':x.get('razao_social'),'municipio':(e.get('cidade') or {}).get('nome'),'uf':(e.get('estado') or {}).get('sigla'),'porte':(x.get('porte') or {}).get('descricao'),'descricao_situacao_cadastral':e.get('situacao_cadastral'),'cnae_fiscal':cnae.get('id'),'cnae_fiscal_descricao':cnae.get('descricao')}
                    if kind=='cnpj' and not x.get('razao_social'):continue
                    return {**{k:x[k] for k in fields if isinstance(x.get(k),(str,int,float))},'source':source}
                except (httpx.HTTPError,ValueError,TypeError,AttributeError):continue
        raise HTTPException(502,'Consulta indisponível ou cadastro não encontrado nas fontes públicas.')

    def draft_key(u,kind):return 'draft:'+u.org_id+':'+u.id+':'+kind
    @app.get('/api/v16/drafts/{kind}')
    def get_draft(kind:str,c=Depends(ctx)):
        d,u,_=c;g['write_kind'](kind,u);return read(d,draft_key(u,kind))
    @app.post('/api/v16/drafts/{kind}')
    def save_draft(kind:str,body:DraftInput,c=Depends(ctx)):
        d,u,_=c;g['write_kind'](kind,u);data=g['clean'](kind,body.data,True)
        if body.recordId:g['get_record'](d,u.org_id,kind,body.recordId)
        write(d,draft_key(u,kind),{'data':data,'recordId':body.recordId});d.commit();return {'ok':True}
    @app.delete('/api/v16/drafts/{kind}')
    def delete_draft(kind:str,c=Depends(ctx)):
        d,u,_=c;g['write_kind'](kind,u);r=d.get(Setting,draft_key(u,kind))
        if r:d.delete(r);d.commit()
        return {'ok':True}
    @app.post('/api/v16/duplicates')
    def duplicates(body:Duplicates,c=Depends(ctx)):
        d,u,_=c;g['read_kind']('leads',u);email=body.email.strip().casefold();phone=re.sub(r'\D','',body.phone);out=[]
        for r in d.scalars(select(Record).where(Record.org_id==u.org_id,Record.kind=='leads')):
            x=json.loads(r.body)
            if (email and email==str(x.get('email','')).strip().casefold()) or (len(phone)>=8 and phone==re.sub(r'\D','',str(x.get('phone','')))):
                out.append({'id':r.id,'name':x.get('name','Lead')})
        return out[:20]
)
    crmLogo:str|None=Field(default=None,max_length=700000)
    pdfStyle:str=Field(default='modern',pattern='^(modern|classic)$')
    pdfTitle:str=Field(default='Proposta comercial de energia solar',max_length=120)
    intro:str=Field(default='',max_length=2000)
    footer:str=Field(default='',max_length=250)
    guarantees:str=Field(default='',max_length=2000)
    pdfSubtitle:str=Field(default='',max_length=180)
    howTitle:str=Field(default='',max_length=120)
    howText:str=Field(default='',max_length=2000)
    guaranteeTitle:str=Field(default='',max_length=120)
    systemTitle:str=Field(default='',max_length=120)
    includedText:str=Field(default='',max_length=2000)
    investmentTitle:str=Field(default='',max_length=120)
    nextSteps:str=Field(default='',max_length=2000)
    showHow:bool=True
    showGuarantees:bool=True
    showIncluded:bool=True
    showNextSteps:bool=True
    showGeneration:bool=True
    showEquipment:bool=True
    showPhotos:bool=True
    showPayment:bool=True
class SupportInput(BaseModel):
    subject:str=Field(min_length=3,max_length=150)
    message:str=Field(min_length=5,max_length=3000)
class ReplyInput(BaseModel):
    reply:str=Field(min_length=1,max_length=3000)
    closed:bool=False
class AILimitInput(BaseModel):
    orgId:str=Field(min_length=1,max_length=100)
    limit:int|None=Field(default=None,ge=0,le=1000)
class Expense(BaseModel):
    name:str=Field(min_length=2,max_length=150)
    cents:int=Field(gt=0,le=100000000)
    day:date
class DraftInput(BaseModel):
    data:dict
    recordId:str=Field(default="",max_length=80)
class Duplicates(BaseModel):
    email:str=Field(default="",max_length=254)
    phone:str=Field(default="",max_length=80)
class ChatSave(BaseModel):
    id:str|None=None
    title:str=Field(min_length=1,max_length=100)
    messages:list[dict]=Field(max_length=40)
class ConfigInput(BaseModel):
    deyeEnabled:bool|None=None
    deyeShared:bool|None=None
    deyeAuto:bool|None=None
    deyePlans:list[str]|None=Field(default=None,max_length=3)
    appId:str|None=Field(default=None,max_length=200)
    appSecret:str|None=Field(default=None,max_length=300)
    groqKey:str|None=Field(default=None,max_length=500)
    smtpHost:str|None=Field(default=None,max_length=200)
    smtpUser:str|None=Field(default=None,max_length=254)
    smtpPassword:str|None=Field(default=None,max_length=500)
    smtpFrom:str|None=Field(default=None,max_length=300)
    aiDaily:int|None=Field(default=None,ge=0,le=1000)

def install(app,g,admin_context):
    Base,Record=g['Base'],g['Record'];db,ctx,utc,ident=g['db'],g['context'],g['utc'],g['ident'];role=g['req_role'];Config=g['PlatformConfig']
    class Trash(Base):
        __tablename__='v16_trash';id=Column(String,primary_key=True);org_id=Column(String,index=True);kind=Column(String);body=Column(Text);created=Column(DateTime);deleted=Column(DateTime,default=utc)
    class Setting(Base):
        __tablename__='v16_settings';key=Column(String,primary_key=True);value=Column(Text,nullable=False)
    class Ticket(Base):
        __tablename__='v16_support';id=Column(String,primary_key=True,default=ident);org_id=Column(String,index=True);subject=Column(String);message=Column(Text);reply=Column(Text,default='');closed=Column(Integer,default=0);created=Column(DateTime,default=utc)
    class Entry(Base):
        __tablename__='v16_expenses';id=Column(String,primary_key=True,default=ident);name=Column(String);cents=Column(Integer);day=Column(String)
    class Chat(Base):
        __tablename__='v16_chats';id=Column(String,primary_key=True,default=ident);org_id=Column(String,index=True);user_id=Column(String,index=True);body=Column(Text);updated=Column(DateTime,default=utc)
    class Attachment(Base):
        __tablename__='v16_files';id=Column(String,primary_key=True,default=ident);org_id=Column(String,index=True);name=Column(String);mime=Column(String);data=Column(Text);created=Column(DateTime,default=utc)
    Base.metadata.create_all(g['engine']);g['TrashV16']=Trash
    def read(d,key,default=None):
        r=d.get(Setting,key);return json.loads(r.value) if r else default
    def write(d,key,val):
        r=d.get(Setting,key)
        if not r:r=Setting(key=key);d.add(r)
        r.value=json.dumps(val,ensure_ascii=False)
    def enc(obj):
        if not g['FERNET']:raise HTTPException(503,'Configure APP_ENCRYPTION_KEY antes de salvar credenciais.')
        return g['FERNET'].encrypt(json.dumps(obj).encode()).decode()
    def dec(s):
        try:return json.loads(g['FERNET'].decrypt(s.encode()))
        except Exception:raise HTTPException(503,'Credenciais indisponíveis. Confira a chave de criptografia original.')
    envmap={'groqKey':'GROQ_API_KEY','smtpHost':'SMTP_HOST','smtpUser':'SMTP_USER','smtpPassword':'SMTP_PASSWORD','smtpFrom':'SMTP_FROM','aiDaily':'GROQ_DAILY_REQUEST_LIMIT'}
    with g['SessionLocal']() as d:
        stored=read(d,'platform:env')
        if stored:
            try:os.environ.update(dec(stored))
            except HTTPException:pass # Existing .env remains usable; panel reports encryption problem.
    def global_status(d):
        return {'deyeEnabled':bool(read(d,'deye:enabled',False)),'deyeShared':bool(read(d,'deye:shared',False)),'deyeAuto':bool(read(d,'deye:auto',False)),'deyePlans':read(d,'deye:plans',['starter','pro','business']),'deyeUsage':read(d,'deye:usage:'+utc().date().isoformat(),0),'deyeAppConfigured':bool(read(d,'deye:app')),'groqConfigured':bool(os.getenv('GROQ_API_KEY')),'smtpConfigured':bool(os.getenv('SMTP_HOST') and os.getenv('SMTP_FROM')),'encryption':bool(g['FERNET']),'aiDaily':os.getenv('GROQ_DAILY_REQUEST_LIMIT','60')}
    @app.get('/api/platform/v16/integrations')
    def integrations(a=Depends(admin_context)):return global_status(a[0])
    @app.post('/api/platform/v16/integrations')
    def save_integrations(body:ConfigInput,a=Depends(admin_context)):
        d,admin,_=a;v=body.model_dump(exclude_none=True)
        if v.get('deyeShared') is True and not (read(d,'deye:app') or (v.get('appId') and v.get('appSecret'))):raise HTTPException(422,'Configure a aplicação antes de permitir compartilhamento.')
        if 'deyePlans' in v:
            if set(v['deyePlans'])-{'starter','pro','business'}:raise HTTPException(422,'Plano inválido')
            write(d,'deye:plans',v['deyePlans'])
        if 'deyeAuto' in v:write(d,'deye:auto',v['deyeAuto'])
        if 'deyeEnabled' in v:write(d,'deye:enabled',v['deyeEnabled'])
        if 'deyeShared' in v:write(d,'deye:shared',v['deyeShared'])
        if v.get('appId') or v.get('appSecret'):
            if not v.get('appId') or not v.get('appSecret'):raise HTTPException(422,'Informe ambas as chaves Deye.')
            write(d,'deye:app',enc({'appId':v['appId'],'appSecret':v['appSecret']}))
        changes={envmap[k]:str(v[k]) for k in envmap if k in v and v[k]!=''}
        if changes:
            old=read(d,'platform:env');new=dec(old) if old else {};new.update(changes);write(d,'platform:env',enc(new))
        d.add(g['PlatformAudit'](admin_id=admin.id,action='integrations.update',detail=json.dumps({'fields':list(v)})));d.commit();os.environ.update(changes)
        return global_status(d)
    @app.post('/api/platform/v16/deye/test')
    async def test_deye(body:DeyeInput,a=Depends(admin_context)):
        cfg=body.model_dump();stored=read(a[0],'deye:app')
        if not cfg['appId'] and not cfg['appSecret'] and stored:cfg.update(dec(stored))
        if not cfg['appId'] or not cfg['appSecret']:raise HTTPException(422,'Informe as chaves da aplicação.')
        reserve(a[0],'deye:admin-test');stations=await fetch_stations(cfg);return {'ok':True,'count':len(stations)}
    def available(d,oid):
        org=d.get(g['Org'],oid)
        return bool(org and read(d,'deye:enabled',False) and (g['module_enabled'](d,oid,'deye') if org.plan=='custom' else org.plan in read(d,'deye:plans',['starter','pro','business'])))
    def station_limit(d,oid):
        org=d.get(g['Org'],oid);return {'starter':10,'pro':100,'business':500,'custom':500}.get(org.plan,0) if org else 0
    def deye_state(d,u):
        k='deye:'+u.org_id
        return {'enabled':available(d,u.org_id),'stationLimit':station_limit(d,u.org_id),'sharedAllowed':bool(read(d,'deye:shared',False)),'connected':bool(read(d,k+':cred')),'stations':read(d,k+':stations',[])[:station_limit(d,u.org_id)] if available(d,u.org_id) else [],'syncedAt':read(d,k+':at')}
    g['sv354_deye_state']=deye_state
    @app.get('/api/v16/deye')
    def deye_status(c=Depends(ctx)):return deye_state(c[0],c[1])
    @app.post('/api/v16/deye/connect')
    async def connect(body:DeyeInput,c=Depends(ctx)):
        d,u,_=c;role(u,{'owner','admin'});k='deye:'+u.org_id
        if not available(d,u.org_id):raise HTTPException(403,'Deye desativada para sua empresa pela administração.')
        cfg=body.model_dump();shared=not cfg['appId'] and not cfg['appSecret']
        if shared:
            if not read(d,'deye:shared',False):raise HTTPException(403,'Use a aplicação própria autorizada da integradora.')
            cfg.update(dec(read(d,'deye:app')))
        if not cfg['appId'] or not cfg['appSecret']:raise HTTPException(422,'Informe as duas chaves da aplicação.')
        encrypted=enc({**body.model_dump(),'shared':shared})
        reserve(d,k)
        rows=(await fetch_stations(cfg))[:station_limit(d,u.org_id)]
        if not available(d,u.org_id):raise HTTPException(403,'Integração desativada.')
        for cached in d.scalars(select(Setting).where(Setting.key.like(k+':history:%'))):d.delete(cached)
        write(d,k+':cred',encrypted);write(d,k+':stations',rows);write(d,k+':at',utc().isoformat()+'Z');d.commit();return deye_state(d,u)
    def reserve(d,k):
        from datetime import datetime
        last=read(d,k+':attempt')
        if last and (utc()-datetime.fromisoformat(last)).total_seconds()<60:raise HTTPException(429,'Aguarde um minuto entre consultas Deye.')
        day=utc().date().isoformat();n=read(d,'deye:usage:'+day,0)
        if n>=60:raise HTTPException(429,'Limite diário local de sincronizações Deye atingido.')
        write(d,k+':attempt',utc().isoformat());write(d,'deye:usage:'+day,n+1);d.commit()
    async def sync_org(d,oid):
        k='deye:'+oid
        if not available(d,oid) or not g['paid_access'](d,oid):raise HTTPException(403,'Deye indisponível para esta empresa.')
        raw=read(d,k+':cred')
        if not raw:raise HTTPException(409,'Conecte uma conta primeiro.')
        cfg=dec(raw)
        if cfg.get('shared'):
            if not read(d,'deye:shared',False):raise HTTPException(403,'Compartilhamento desativado.')
            cfg.update(dec(read(d,'deye:app')))
        reserve(d,k);rows=(await fetch_stations(cfg))[:station_limit(d,oid)]
        d.expire_all()
        if read(d,k+':cred')!=raw or not available(d,oid):raise HTTPException(409,'Conexão alterada durante a consulta.')
        write(d,k+':stations',rows);write(d,k+':at',utc().isoformat()+'Z');d.commit()
    @app.post('/api/v16/deye/sync')
    async def sync(c=Depends(ctx)):
        d,u,_=c;role(u,{'owner','admin','manager'});await sync_org(d,u.org_id);return deye_state(d,u)
    @app.post('/api/v16/deye/history/{sid}')
    async def history(sid:str,c=Depends(ctx)):
        d,u,_=c;k='deye:'+u.org_id
        if not available(d,u.org_id):raise HTTPException(403,'Deye indisponível para seu plano.')
        if not sid.isdigit() or not any(str(s['id'])==sid for s in read(d,k+':stations',[])[:station_limit(d,u.org_id)]):raise HTTPException(404,'Usina não encontrada na conta conectada.')
        raw=read(d,k+':cred')
        if not raw:raise HTTPException(409,'Conecte uma conta primeiro.')
        cfg=dec(raw)
        if cfg.get('shared'):
            if not read(d,'deye:shared',False):raise HTTPException(403,'Compartilhamento desativado.')
            cfg.update(dec(read(d,'deye:app')))
        end=date.fromisoformat(g['business_day']());start=end-timedelta(days=29)
        cachekey=k+':history:'+sid
        cached=read(d,cachekey)
        from datetime import datetime
        if cached and (utc()-datetime.fromisoformat(cached['at'])).total_seconds()<3600:return cached['data']
        reserve(d,k);data=await fetch_station_detail(cfg,sid,start.isoformat(),end.isoformat());d.expire_all()
        if read(d,k+':cred')!=raw or not available(d,u.org_id):raise HTTPException(409,'Conexão alterada.')
        write(d,cachekey,{'at':utc().isoformat(),'data':data});d.commit();return data
    @app.post('/api/v16/deye/import/{sid}')
    def import_station(sid:str,c=Depends(ctx)):
        d,u,_=c;role(u,{'owner','admin','manager'});g['write_kind']('plants',u)
        if not available(d,u.org_id):raise HTTPException(403,'Deye indisponível para seu plano.')
        station=next((s for s in read(d,'deye:'+u.org_id+':stations',[])[:station_limit(d,u.org_id)] if str(s['id'])==sid),None)
        if station is None:raise HTTPException(404,'Usina não encontrada na conta conectada.')
        for r in d.scalars(select(Record).where(Record.org_id==u.org_id,Record.kind=='plants')):
            if json.loads(r.body).get('deyeStationId')==sid:return {'id':r.id,'created':False}
        data={'name':str(station.get('name') or 'Usina Deye '+sid)[:150],'inverter':'Deye','deyeStationId':sid,'status':'Pendente'}
        r=Record(org_id=u.org_id,kind='plants',body=json.dumps(data,ensure_ascii=False));d.add(r);d.commit();return {'id':r.id,'created':True}
    # Single-process deployment. Opt-in only; automatic synchronization does not run when server is off.
    worker=None
    async def auto_worker():
        while True:
            await asyncio.sleep(60)
            try:
                with g['SessionLocal']() as d:
                    if not read(d,'deye:auto',False):continue
                    ids=[r.key.split(':')[1] for r in d.scalars(select(Setting).where(Setting.key.like('deye:%:cred')))]
                for oid in ids:
                    try:
                        with g['SessionLocal']() as d:
                            from datetime import datetime
                            last=read(d,'deye:'+oid+':attempt')
                            if last and (utc()-datetime.fromisoformat(last)).total_seconds()<3600:continue
                            await sync_org(d,oid)
                    except (HTTPException,ValueError,TypeError):continue
            except Exception:
                # Do not log credentials or raw third-party errors. Manual sync exposes a sanitized error.
                continue
    @app.on_event('startup')
    async def start_auto():
        nonlocal worker
        worker=asyncio.create_task(auto_worker())
    @app.on_event('shutdown')
    async def stop_auto():
        if worker:
            worker.cancel()
            try:await worker
            except asyncio.CancelledError:pass
    @app.post('/api/v16/deye/disconnect')
    def disconnect(c=Depends(ctx)):
        d,u,_=c;role(u,{'owner','admin'});k='deye:'+u.org_id
        for cached in d.scalars(select(Setting).where(Setting.key.like(k+':history:%'))):d.delete(cached)
        for suffix in (':cred',':stations',':at'):
            r=d.get(Setting,k+suffix)
            if r:d.delete(r)
        d.commit();return deye_state(d,u)
    @app.get('/api/v16/brand')
    def get_brand(c=Depends(ctx)):return read(c[0],'brand:'+c[1].org_id,{})
    @app.post('/api/v16/brand')
    def brand(body:BrandInput,c=Depends(ctx)):
        d,u,_=c;role(u,{'owner','admin'});old=read(d,'brand:'+u.org_id,{});value={**old,**body.model_dump(exclude={'logo','crmLogo'},exclude_unset=True)};value.pop('logo',None)
        if body.logo is not None:
            if body.logo:
                try:
                    from PIL import Image
                    raw=base64.b64decode(body.logo,validate=True)
                    if len(raw)>500000:raise ValueError()
                    im=Image.open(io.BytesIO(raw))
                    if im.format not in ('PNG','JPEG') or im.width*im.height>4000000:raise ValueError()
                    im.thumbnail((400,200));output=io.BytesIO();im.convert('RGBA').save(output,format='PNG')
                    value['logo']=base64.b64encode(output.getvalue()).decode()
                except Exception:raise HTTPException(422,'Logotipo inválido. Use PNG/JPEG de até 500 KB e 4 megapixels.')
        elif old.get('logo'):value['logo']=old['logo']
        if body.crmLogo is not None:
            if body.crmLogo:
                try:
                    from PIL import Image
                    raw=base64.b64decode(body.crmLogo,validate=True)
                    if len(raw)>500000:raise ValueError()
                    im=Image.open(io.BytesIO(raw))
                    if im.format not in ('PNG','JPEG') or im.width*im.height>4000000:raise ValueError()
                    im.thumbnail((600,300));output=io.BytesIO();im.convert('RGBA').save(output,format='PNG')
                    value['crmLogo']=base64.b64encode(output.getvalue()).decode()
                except Exception:raise HTTPException(422,'Logotipo inválido. Use PNG/JPEG de até 500 KB.')
            else:value['crmLogo']=''
        write(d,'brand:'+u.org_id,value);d.commit();return value
    g['v16_brand']=lambda d,oid:read(d,'brand:'+oid,{})
    def ticket(t):return {'id':t.id,'orgId':t.org_id,'subject':t.subject,'message':t.message,'reply':t.reply or '', 'closed':bool(t.closed),'created':t.created.isoformat()}
    @app.get('/api/v16/support')
    def support(c=Depends(ctx)):
        d,u,_=c;return [ticket(t) for t in d.scalars(select(Ticket).where(Ticket.org_id==u.org_id).order_by(Ticket.created.desc()).limit(100))]
    @app.post('/api/v16/support')
    def new_support(body:SupportInput,c=Depends(ctx)):
        d,u,_=c;role(u,{'owner','admin','manager','seller','technician'});t=Ticket(org_id=u.org_id,**body.model_dump());d.add(t);d.commit();return ticket(t)
    @app.get('/api/platform/v16/support')
    def admin_support(a=Depends(admin_context)):return [ticket(t) for t in a[0].scalars(select(Ticket).order_by(Ticket.created.desc()).limit(200))]
    @app.post('/api/platform/v16/support/{rid}')
    def reply(rid:str,body:ReplyInput,a=Depends(admin_context)):
        d=a[0];t=d.get(Ticket,rid)
        if not t:raise HTTPException(404,'Chamado não encontrado')
        t.reply=body.reply;t.closed=int(body.closed);d.commit();return ticket(t)
    def effective_limit(d,oid):
        override=read(d,'ai:limit:'+oid)
        return override if override is not None else g['ai_limit'](d.get(g['Org'],oid).plan)
    g['v16_ai_limit']=effective_limit
    @app.get('/api/platform/v16/ai')
    def ai_usage(a=Depends(admin_context)):
        d=a[0];month=utc().strftime('%Y-%m');M=g['AIUsage'];out=[]
        for o in d.scalars(select(g['Org']).order_by(g['Org'].name).limit(1000)):
            used=d.scalar(select(M.requests).where(M.org_id==o.id,M.month==month)) or 0
            out.append({'id':o.id,'name':o.name,'plan':o.plan,'used':used,'limit':effective_limit(d,o.id),'override':read(d,'ai:limit:'+o.id)})
        return out
    @app.post('/api/platform/v16/ai')
    def set_ai_limit(body:AILimitInput,a=Depends(admin_context)):
        d,admin,_=a
        if not d.get(g['Org'],body.orgId):raise HTTPException(404,'Empresa não encontrada')
        write(d,'ai:limit:'+body.orgId,body.limit);d.commit();return {'ok':True}
    @app.get('/api/platform/v16/finance')
    def finance(a=Depends(admin_context)):
        d=a[0];month=g['business_day']()[:7];P=g['ManualPayment'];revenue=d.scalar(select(func.sum(P.amount_cents)).where(P.paid_on.like(month+'%'))) or 0
        expenses=[{'id':x.id,'name':x.name,'day':x.day,'cents':x.cents} for x in d.scalars(select(Entry).order_by(Entry.day.desc()).limit(500))];total=d.scalar(select(func.sum(Entry.cents)).where(Entry.day.like(month+'%'))) or 0
        return {'month':month,'revenue':revenue,'expenses':total,'balance':revenue-total,'entries':expenses}
    @app.post('/api/platform/v16/finance')
    def expense(body:Expense,a=Depends(admin_context)):
        if body.day.isoformat()>g['business_day']():raise HTTPException(422,'Data futura.')
        d=a[0];d.add(Entry(name=body.name,cents=body.cents,day=body.day.isoformat()));d.commit();return finance(a)
    @app.get('/api/v16/trash')
    def trash(c=Depends(ctx)):
        d,u,_=c;role(u,{'owner','admin'});out=[]
        for t in d.scalars(select(Trash).where(Trash.org_id==u.org_id).order_by(Trash.deleted.desc()).limit(500)):
            try:g['read_kind'](t.kind,u)
            except HTTPException:continue
            v=json.loads(t.body);out.append({'id':t.id,'kind':t.kind,'name':v.get('name') or v.get('title') or t.kind,'deleted':t.deleted.isoformat()})
        return out
    @app.post('/api/v16/trash/{rid}')
    def restore(rid:str,c=Depends(ctx)):
        d,u,_=c;role(u,{'owner','admin'});t=d.get(Trash,rid)
        if not t or t.org_id!=u.org_id:raise HTTPException(404,'Registro não encontrado')
        g['write_kind'](t.kind,u);g['validate_links'](d,u,t.kind,json.loads(t.body))
        if d.get(Record,rid):raise HTTPException(409,'Registro já existente')
        d.add(Record(id=t.id,org_id=u.org_id,kind=t.kind,body=t.body,created=t.created));d.delete(t);d.commit();return {'ok':True}
    @app.get('/api/v16/chats')
    def chats(c=Depends(ctx)):
        d,u,_=c;return [{'id':x.id,**json.loads(x.body)} for x in d.scalars(select(Chat).where(Chat.org_id==u.org_id,Chat.user_id==u.id).order_by(Chat.updated.desc()).limit(50))]
    @app.post('/api/v16/chats')
    def save_chat(body:ChatSave,c=Depends(ctx)):
        d,u,_=c;role(u,{'owner','admin','manager','seller'})
        if any(set(m)!={'role','content'} or m['role'] not in ('user','assistant') or not isinstance(m['content'],str) or len(m['content'])>8000 for m in body.messages):raise HTTPException(422,'Mensagens inválidas')
        if body.id:
            x=d.get(Chat,body.id)
            if not x or x.org_id!=u.org_id or x.user_id!=u.id:raise HTTPException(404,'Conversa não encontrada')
        else:
            if (d.scalar(select(func.count()).select_from(Chat).where(Chat.user_id==u.id)) or 0)>=50:raise HTTPException(409,'Limite de conversas atingido.')
            x=Chat(org_id=u.org_id,user_id=u.id);d.add(x)
        x.body=json.dumps(body.model_dump(exclude={'id'}),ensure_ascii=False);x.updated=utc();d.commit();return {'id':x.id}
    @app.get('/api/v16/files')
    def files(c=Depends(ctx)):
        d,u,_=c;return [{'id':x.id,'name':x.name,'mime':x.mime} for x in d.scalars(select(Attachment).where(Attachment.org_id==u.org_id).limit(100))]
    @app.post('/api/v16/files')
    async def upload(file:UploadFile=File(...),name:str=Form(default='',max_length=150),c=Depends(ctx)):
        d,u,_=c;role(u,{'owner','admin','manager','seller','technician'});raw=await file.read(5*1024*1024+1)
        if len(raw)>5*1024*1024:raise HTTPException(413,'Limite de 5 MB')
        mime= 'application/pdf' if raw.startswith(b'%PDF-') else 'image/png' if raw.startswith(b'\x89PNG\r\n\x1a\n') else 'image/jpeg' if raw.startswith(b'\xff\xd8\xff') else None
        if not raw:raise HTTPException(422,'Arquivo vazio.')
        if not mime:mime='application/octet-stream'
        if mime.startswith('image/'):
            from v17 import safe_image
            raw=safe_image(raw);mime='image/jpeg'
        # PDF remains download-only; a magic header alone is not antivirus scanning.
        if (d.scalar(select(func.count()).select_from(Attachment).where(Attachment.org_id==u.org_id)) or 0)>=100:raise HTTPException(409,'Limite de 100 arquivos')
        name=(name.strip() or file.filename or 'arquivo').replace('\\','/').split('/')[-1][:150];name=re.sub(r'[\x00-\x1f\x7f]','',name).strip() or 'arquivo';x=Attachment(org_id=u.org_id,name=name,mime=mime,data=base64.b64encode(raw).decode());d.add(x);d.commit();return {'id':x.id,'name':name}
    @app.get('/api/v16/files/{rid}')
    def download(rid:str,c=Depends(ctx)):
        d,u,_=c;x=d.get(Attachment,rid)
        if not x or x.org_id!=u.org_id:raise HTTPException(404,'Arquivo não encontrado')
        from urllib.parse import quote
        return Response(base64.b64decode(x.data),media_type=x.mime,headers={'Content-Disposition':"attachment; filename*=UTF-8''"+quote(x.name,safe=''),'X-Content-Type-Options':'nosniff'})
    @app.get('/api/v16/lookup/{kind}/{number}')
    async def lookup(kind:str,number:str,req:Request,c=Depends(ctx)):
        g['req_role'](c[1],{'owner','admin','manager','seller'})
        n=re.sub(r'[.\-/\s]','',number).upper()
        if kind=='cep' and re.fullmatch(r'[0-9]{8}',n):
            urls=[('ViaCEP','https://viacep.com.br/ws/'+n+'/json/')]
        elif kind=='cnpj' and re.fullmatch(r'[A-Z0-9]{12}[0-9]{2}',n):
            urls=([('BrasilAPI','https://brasilapi.com.br/api/cnpj/v1/'+n)] if n.isdigit() else [])+[('OpenCNPJ','https://api.opencnpj.com.br/cnpj/'+n)]
        else:raise HTTPException(422,'Número inválido')
        g['throttle'](req,'public-lookup:'+c[1].id)
        fields=('logradouro','numero','complemento','bairro','localidade','uf','municipio','razao_social','nome_fantasia','cep','data_inicio_atividade','cnae_fiscal','cnae_fiscal_descricao','descricao_situacao_cadastral','porte')
        async with httpx.AsyncClient(timeout=8,follow_redirects=False) as client:
            for source,url in urls:
                try:
                    r=await client.get(url);r.raise_for_status();x=r.json()
                    if not isinstance(x,dict) or x.get('erro'):continue
                    if source=='OpenCNPJ':
                        e=x.get('estabelecimento') or {}
                        if not isinstance(e,dict) or not x.get('razao_social'):continue
                        cnae=e.get('atividade_principal') or {}
                        x={**e,'razao_social':x.get('razao_social'),'municipio':(e.get('cidade') or {}).get('nome'),'uf':(e.get('estado') or {}).get('sigla'),'porte':(x.get('porte') or {}).get('descricao'),'descricao_situacao_cadastral':e.get('situacao_cadastral'),'cnae_fiscal':cnae.get('id'),'cnae_fiscal_descricao':cnae.get('descricao')}
                    if kind=='cnpj' and not x.get('razao_social'):continue
                    return {**{k:x[k] for k in fields if isinstance(x.get(k),(str,int,float))},'source':source}
                except (httpx.HTTPError,ValueError,TypeError,AttributeError):continue
        raise HTTPException(502,'Consulta indisponível ou cadastro não encontrado nas fontes públicas.')

    def draft_key(u,kind):return 'draft:'+u.org_id+':'+u.id+':'+kind
    @app.get('/api/v16/drafts/{kind}')
    def get_draft(kind:str,c=Depends(ctx)):
        d,u,_=c;g['write_kind'](kind,u);return read(d,draft_key(u,kind))
    @app.post('/api/v16/drafts/{kind}')
    def save_draft(kind:str,body:DraftInput,c=Depends(ctx)):
        d,u,_=c;g['write_kind'](kind,u);data=g['clean'](kind,body.data,True)
        if body.recordId:g['get_record'](d,u.org_id,kind,body.recordId)
        write(d,draft_key(u,kind),{'data':data,'recordId':body.recordId});d.commit();return {'ok':True}
    @app.delete('/api/v16/drafts/{kind}')
    def delete_draft(kind:str,c=Depends(ctx)):
        d,u,_=c;g['write_kind'](kind,u);r=d.get(Setting,draft_key(u,kind))
        if r:d.delete(r);d.commit()
        return {'ok':True}
    @app.post('/api/v16/duplicates')
    def duplicates(body:Duplicates,c=Depends(ctx)):
        d,u,_=c;g['read_kind']('leads',u);email=body.email.strip().casefold();phone=re.sub(r'\D','',body.phone);out=[]
        for r in d.scalars(select(Record).where(Record.org_id==u.org_id,Record.kind=='leads')):
            x=json.loads(r.body)
            if (email and email==str(x.get('email','')).strip().casefold()) or (len(phone)>=8 and phone==re.sub(r'\D','',str(x.get('phone','')))):
                out.append({'id':r.id,'name':x.get('name','Lead')})
        return out[:20]
