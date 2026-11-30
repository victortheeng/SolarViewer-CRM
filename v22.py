"""V22: operational safeguards, location-first solar query and diagnostics."""
import os, time
from pathlib import Path
from fastapi import Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, ConfigDict
from sqlalchemy import text, Index

def production_issues(config):
    """Conservative preflight; checks configuration, not infrastructure or connectivity."""
    from urllib.parse import urlparse
    from cryptography.fernet import Fernet
    issues=[]
    try:
        url=urlparse(config.get('PUBLIC_BASE_URL',''))
        if url.scheme!='https' or not url.hostname or url.hostname in ('localhost','127.0.0.1','::1') or url.username or url.password:raise ValueError
    except (ValueError,TypeError):issues.append('PUBLIC_BASE_URL deve ser um endereço HTTPS público.')
    if config.get('COOKIE_SECURE','').lower()!='true':issues.append('COOKIE_SECURE=true obrigatório.')
    if config.get('REQUIRE_ADMIN_MFA','').lower()!='true':issues.append('REQUIRE_ADMIN_MFA=true obrigatório.')
    if not config.get('DATABASE_URL','').startswith(('postgresql://','postgresql+psycopg://','postgresql+psycopg2://')):issues.append('DATABASE_URL deve apontar para PostgreSQL.')
    try:Fernet(config.get('APP_ENCRYPTION_KEY','').encode())
    except Exception:issues.append('APP_ENCRYPTION_KEY precisa ser válida e privada.')
    return issues

class BodyLimit:
    """Bound request bodies before multipart/JSON parsing, including chunked requests."""
    def __init__(self, app, max_bytes=8*1024*1024):
        self.app=app; self.max_bytes=max_bytes
    async def __call__(self, scope, receive, send):
        if scope['type']!='http' or scope['method'] not in ('POST','PUT','PATCH','DELETE') or not scope['path'].startswith('/api/'):
            return await self.app(scope,receive,send)
        # PDF templates have a larger bounded multipart allowance; other APIs retain their original protection.
        limit=max(self.max_bytes,13*1024*1024) if scope['method']=='POST' and scope['path'] in ('/api/pdf-templates','/api/pdf-templates/inspect') else self.max_bytes
        async def reject():
            await JSONResponse({'detail':f'Requisição maior que {limit//(1024*1024)} MB.'},status_code=413,headers={'Cache-Control':'no-store','X-Content-Type-Options':'nosniff'})(scope,receive,send)
        for k,v in scope.get('headers',[]):
            if k==b'content-length' and v.isdigit() and int(v)>limit:return await reject()
        buf=bytearray()
        while True:
            msg=await receive()
            if msg['type']=='http.disconnect':return
            chunk=msg.get('body',b'')
            if len(buf)+len(chunk)>limit:return await reject()
            buf.extend(chunk)
            if not msg.get('more_body',False):break
        sent=False
        async def replay():
            nonlocal sent
            if not sent:
                sent=True;return {'type':'http.request','body':bytes(buf),'more_body':False}
            return await receive()
        return await self.app(scope,replay,send)

class CityLocation(BaseModel):
    model_config=ConfigDict(extra='forbid')
    city:str=Field(min_length=1,max_length=100)
    uf:str=Field(min_length=2,max_length=2)

def install_indexes(g):
    # create() with checkfirst also upgrades existing SQLite/PostgreSQL installations.
    for table,cols,name in [(g['Record'].__table__,('org_id','kind','updated','id'),'ix_sv22_record_org_kind_updated'),(g['Record'].__table__,('org_id','updated','id'),'ix_sv22_record_org_updated'),(g['Record'].__table__,('org_id','kind','created'),'ix_sv22_record_org_kind_created'),(g['Audit'].__table__,('org_id','created'),'ix_sv22_audit_org_created'),(g['User'].__table__,('org_id','active'),'ix_sv22_user_org_active')]:
        Index(name,*(table.c[c] for c in cols)).create(g['engine'],checkfirst=True)

def install_admin(app,g,admin_context):
    @app.get('/api/platform/v22/diagnostics')
    def diagnostics(a=Depends(admin_context)):
        d,admin,_=a;start=time.perf_counter()
        d.execute(text('SELECT 1')).scalar_one()
        from municipios_v21 import load_rows
        try:municipalities=len(load_rows() or [])
        except (OSError,ValueError,KeyError):municipalities=0
        from pathlib import Path
        backup=bool(os.getenv('SV_AUTO_BACKUP_DIR','').strip())
        checks=[{'name':'Chave de criptografia','status':'Configurada' if g['FERNET'] else 'Pendente'}, {'name':'Cookie seguro HTTPS','status':'Configurado' if g['COOKIE_SECURE'] else 'Ambiente local / pendente'}, {'name':'MFA administrativo obrigatório','status':'Ativado' if os.getenv('REQUIRE_ADMIN_MFA','false').lower()=='true' else 'Opcional'}, {'name':'Groq / IA','status':'Configurada; sem chamada real' if g['ai_ready']() else 'Pendente'}, {'name':'SMTP','status':'Configurado; entrega não testada' if os.getenv('SMTP_HOST') and os.getenv('SMTP_FROM') else 'Pendente'}, {'name':'Base de municípios','status':f'{municipalities} municípios' if municipalities else 'Execute baixar_municipios.bat'}, {'name':'Backup SQLite diário','status':'Diretório configurado; verifique restauração' if backup and g['engine'].dialect.name=='sqlite' else 'Pendente / configure backup adequado ao banco'}, {'name':'NASA POWER','status':'Conector instalado; teste real pelo dimensionamento'}, {'name':'Deye e fornecedores','status':'Consulte Integrações; sem validação externa neste diagnóstico'}]
        return {'version':'22','database':{'status':'ok','type':g['engine'].dialect.name,'queryMs':round((time.perf_counter()-start)*1000,2)},'checks':checks,'notice':'Verificação local de configuração; não certifica segurança, conexões externas ou restauração.'}

def install(app,g):
    from municipios_v21 import load_rows, norm, UF, find_city
    ctx=g['context']
    def commercial(c):g['req_role'](c[1],{'owner','admin','manager','seller'})
    @app.get('/api/ready')
    def ready():
        try:
            with g['engine'].connect() as c:c.execute(text('SELECT 1')).scalar_one()
        except Exception:return JSONResponse({'status':'unavailable'},status_code=503)
        return {'status':'ok'}
    @app.get('/api/v22/municipalities')
    def cities(uf:str,q:str='',c=Depends(ctx)):
        commercial(c);uf=uf.upper();q=norm(q[:100])
        if uf not in UF.values():raise HTTPException(422,'Selecione uma UF válida.')
        try:rows=load_rows()
        except (OSError,ValueError,KeyError):raise HTTPException(503,'Base inválida; execute baixar_municipios.bat.') from None
        if rows is None:raise HTTPException(503,'Base de municípios não instalada. Execute baixar_municipios.bat no servidor.')
        names=sorted({x['city'] for x in rows if x['uf']==uf and q in norm(x['city'])},key=norm)
        return {'cities':names[:100],'total':len(names)}
    @app.post('/api/v22/irradiance')
    def irradiation(body:CityLocation,req:Request,c=Depends(ctx)):
        commercial(c)
        if body.uf.upper() not in UF.values():raise HTTPException(422,'Selecione uma UF válida.')
        try:rows=find_city(body.city,body.uf)
        except (OSError,ValueError,KeyError):raise HTTPException(503,'Base inválida; execute baixar_municipios.bat.') from None
        if rows is None:raise HTTPException(503,'Execute baixar_municipios.bat no servidor para consultar por cidade.')
        if len(rows)!=1:raise HTTPException(404,'Município não encontrado. Confira cidade e UF.')
        from v21 import power_result
        g['throttle'](req,'nasa-power:'+c[1].id)
        r=rows[0];return {**power_result(r['latitude'],r['longitude']),'city':r['city'],'uf':r['uf']}
    install_indexes(g)
    app.add_middleware(BodyLimit)
