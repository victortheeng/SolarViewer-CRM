"""Separate customer identities. Invite and session tokens stored as digests only."""
import hashlib,json,secrets
from datetime import timedelta
from fastapi import Depends,HTTPException,Request
from fastapi.responses import FileResponse
from pydantic import BaseModel,Field
from sqlalchemy import Column,String,DateTime,Integer,Text,select,delete,update
from argon2.exceptions import VerificationError
class Enrollment(BaseModel):
    token:str=Field(min_length=32,max_length=100)
    password:str=Field(min_length=12,max_length=128)
class Login(BaseModel):
    code:str=Field(min_length=10,max_length=80)
    password:str=Field(min_length=1,max_length=128)
class Support(BaseModel):
    message:str=Field(min_length=5,max_length=1000)
def digest(t):return hashlib.sha256(t.encode()).hexdigest()
def install(app,g):
    Base,Record=g['Base'],g['Record'];ctx,db=g['context'],g['db'];utc=g['utc'];get=g['get_record'];role=g['req_role'];audit=g['add_audit'];PH=g['PH']
    class Client(Base):
        __tablename__='v17_client_accounts';lead_id=Column(String,primary_key=True);org_id=Column(String,index=True);code=Column(String,unique=True,nullable=False);password=Column(Text,default='');active=Column(Integer,default=0);invite=Column(String,unique=True,nullable=True);expires=Column(DateTime);used=Column(Integer,default=0)
    class Session(Base):
        __tablename__='v17_client_sessions';digest=Column(String,primary_key=True);lead_id=Column(String,index=True);expires=Column(DateTime)
    Base.metadata.create_all(g['engine']);dummy=PH.hash(secrets.token_urlsafe(32))
    @app.post('/api/v17/client-accounts/{lid}/invite')
    def invite(lid:str,c=Depends(ctx)):
        d,u,_=c;role(u,{'owner','admin','manager'});get(d,u.org_id,'leads',lid);r=d.get(Client,lid)
        if not r:r=Client(lead_id=lid,org_id=u.org_id,code=secrets.token_hex(8));d.add(r)
        token=secrets.token_urlsafe(36);r.invite=digest(token);r.expires=utc()+timedelta(days=2);r.used=0;r.active=0;r.password='';d.execute(delete(Session).where(Session.lead_id==lid));audit(d,u,u.org_id,'client.invite',{'leadId':lid});d.commit();return {'path':'/cliente#'+token,'code':r.code}
    @app.get('/api/v17/client-accounts')
    def accounts(c=Depends(ctx)):
        d,u,_=c;role(u,{'owner','admin','manager'});return [{'leadId':x.lead_id,'code':x.code,'active':bool(x.active),'pending':bool(not x.used and x.invite and x.expires>utc())} for x in d.scalars(select(Client).where(Client.org_id==u.org_id)) if x.lead_id in g['sv351_visible_lead_ids'](d,u.org_id)]
    @app.post('/api/v17/client-accounts/{lid}/revoke')
    def revoke(lid:str,c=Depends(ctx)):
        d,u,_=c;role(u,{'owner','admin','manager'});get(d,u.org_id,'leads',lid);r=d.get(Client,lid)
        if not r:raise HTTPException(404,'Conta inexistente')
        r.active=0;r.used=1;r.password='';d.execute(delete(Session).where(Session.lead_id==lid));audit(d,u,u.org_id,'client.revoke',{'leadId':lid});d.commit();return {'ok':True}
    @app.post('/api/v17/client/enroll')
    def enroll(body:Enrollment,req:Request,d=Depends(db)):
        g['throttle'](req,'client-enroll');r=d.scalar(select(Client).where(Client.invite==digest(body.token)))
        if not r or r.expires<=utc() or not g['paid_access'](d,r.org_id) or not g['module_enabled'](d,r.org_id,'clientportal'):raise HTTPException(401,'Convite inválido ou expirado')
        if r.used:raise HTTPException(409,'Convite já usado')
        get(d,r.org_id,'leads',r.lead_id)
        hashed=PH.hash(body.password)
        if d.execute(update(Client).where(Client.lead_id==r.lead_id,Client.used==0,Client.invite==digest(body.token)).values(password=hashed,active=1,used=1)).rowcount!=1:raise HTTPException(409,'Convite já usado')
        d.commit();return {'code':r.code}
    @app.post('/api/v17/client/login')
    def login(body:Login,req:Request,d=Depends(db)):
        g['throttle'](req,'client-login');r=d.scalar(select(Client).where(Client.code==body.code.strip().lower()));valid=False
        try:valid=PH.verify(r.password if r and r.active and r.password else dummy,body.password)
        except VerificationError:pass
        if not r or not valid or not r.active or not g['paid_access'](d,r.org_id) or not g['module_enabled'](d,r.org_id,'clientportal'):raise HTTPException(401,'Código ou senha inválidos')
        get(d,r.org_id,'leads',r.lead_id);token=secrets.token_urlsafe(36);d.execute(delete(Session).where(Session.lead_id==r.lead_id));d.add(Session(digest=digest(token),lead_id=r.lead_id,expires=utc()+timedelta(hours=8)));d.commit();return {'token':token}
    def access(d,req):
        t=req.headers.get('x-client-token','');s=d.get(Session,digest(t)) if 32<=len(t)<=100 else None
        r=d.get(Client,s.lead_id) if s and s.expires>utc() else None
        if not r or not r.active or not g['paid_access'](d,r.org_id) or not g['module_enabled'](d,r.org_id,'clientportal'):raise HTTPException(401,'Sessão inválida ou expirada')
        get(d,r.org_id,'leads',r.lead_id);return r,s
    @app.get('/api/v17/client/view')
    def view(req:Request,d=Depends(db)):
        r,_=access(d,req);out={'company':d.get(g['Org'],r.org_id).name}
        for kind,fields in [('installations',('name','status','progress','due')),('plants',('name','status','kwp','lastGenerationKwh')),('contracts',('name','status','number','signedAt')),('proposals',('status','kwp','price'))]:
            out[kind]=[{k:x.get(k) for k in fields} for row in d.scalars(select(Record).where(Record.org_id==r.org_id,Record.kind==kind)) if (x:=json.loads(row.body)).get('leadId')==r.lead_id and (kind!='contracts' or x.get('status')!='Rascunho') and (kind!='proposals' or x.get('status')=='Aprovada')]
        out['obras']=g['sv_eng_lead_links'](d,r.org_id,r.lead_id) if 'sv_eng_lead_links' in g else [];d.commit()
        return out
    @app.post('/api/v17/client/support')
    def support(body:Support,req:Request,d=Depends(db)):
        r,_=access(d,req);g['throttle'](req,'client-support:'+r.lead_id);d.add(Record(org_id=r.org_id,kind='tasks',body=json.dumps({'title':'Solicitação pelo portal','description':body.message,'leadId':r.lead_id,'status':'Pendente'},ensure_ascii=False)));d.commit();return {'ok':True}
    @app.post('/api/v17/client/logout')
    def logout(req:Request,d=Depends(db)):
        _,s=access(d,req);d.delete(s);d.commit();return {'ok':True}
    @app.get('/cliente')
    def page():return FileResponse(g['ROOT']/'static'/'client17.html',headers={'Cache-Control':'no-store'})
