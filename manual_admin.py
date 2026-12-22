"""Painel da plataforma: identidade e sessão independentes das contas das empresas."""
import os, hashlib, hmac, json, re, secrets
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from fastapi import Depends, HTTPException, Request, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import select, func, delete
from account_modules import ModuleSelection, normalize

class AdminLogin(BaseModel):
    email:str=Field(max_length=254)
    password:str=Field(max_length=128)
    otp:str=Field(default='',max_length=6)
class PaymentInput(BaseModel):
    plan:str|None=None  # Compatibility for older clients; not offered by the admin UI.
    validUntil:date
    amount:Decimal=Field(ge=0,le=1000000,decimal_places=2,allow_inf_nan=False)
    paidOn:date
    method:str=Field(pattern='^(Pix|Transferência|Dinheiro|Outro|Cortesia)$')
    reference:str=Field(default='',max_length=200)
class InviteInput(PaymentInput):
    company:str=Field(min_length=2,max_length=150)
    email:str=Field(min_length=5,max_length=254)
    modules:list[str]|None=Field(default=None,max_length=9)
    seatLimit:int|None=Field(default=None,ge=1,le=10000)
class ContactInput(BaseModel):
    whatsapp:str=Field(default='',max_length=30)
    email:str=Field(default='',max_length=254)

EMAIL=re.compile(r'^[^\s@]+@[^\s@]+\.[^\s@]+$')
def normalize_email(email):
    email=email.strip().lower()
    if not EMAIL.fullmatch(email):raise HTTPException(422,'Informe um e-mail válido')
    return email

def install_admin_routes(app,g):
    # Importações via namespace do servidor também funcionam ao rodar o script local.
    db,utc,PH=g['db'],g['utc'],g['PH']
    Org,User,ManualSubscription=g['Org'],g['User'],g['ManualSubscription']
    Admin,AdminSession,Invite=g['PlatformAdmin'],g['PlatformSession'],g['ClientInvite']
    Payment,Audit,Config=g['ManualPayment'],g['PlatformAudit'],g['PlatformConfig']
    today, status, paid=g['business_day'],g['manual_status'],g['paid_access']
    names=g['PLAN_NAMES']
    def admin_context(req:Request,d=Depends(db)):
        raw=req.cookies.get('sv_admin','')
        sess=d.get(AdminSession,hashlib.sha256(raw.encode()).hexdigest()) if raw else None
        if not sess or sess.expires<=utc():raise HTTPException(401,'Entre na administração')
        admin=d.get(Admin,sess.admin_id)
        if not admin:raise HTTPException(401,'Sessão inválida')
        if os.getenv('REQUIRE_ADMIN_MFA','false').lower()=='true' and not d.get(g['AdminMFA'],admin.id):raise HTTPException(403,'Ative o autenticador no servidor antes de entrar')
        if req.method not in ('GET','HEAD','OPTIONS') and not hmac.compare_digest(req.headers.get('x-csrf-token',''),sess.csrf):
            raise HTTPException(403,'Token de segurança inválido')
        return d,admin,sess
    g['sv_admin_context']=admin_context
    from v16 import install as install_v16
    install_v16(app,g,admin_context)
    from v22 import install_admin
    install_admin(app,g,admin_context)
    def log(d,a,org,action,detail):
        d.add(Audit(admin_id=a.id,org_id=org,action=action,detail=json.dumps(detail,ensure_ascii=False)))
    def get_org(d,oid):
        org=d.get(Org,oid)
        if not org:raise HTTPException(404,'Empresa não encontrada')
        return org
    def validate_payment(body):
        if body.plan is not None and body.plan not in names:raise HTTPException(422,'Configuração comercial inválida')
        if body.validUntil.isoformat()<today():raise HTTPException(422,'Validade precisa ser hoje ou uma data futura')
        if body.paidOn.isoformat()>today():raise HTTPException(422,'Data de recebimento não pode ser futura')
        if (body.amount==0)!=(body.method=='Cortesia'):raise HTTPException(422,'Use Cortesia somente para valor zero')
    def apply_payment(d,a,org,body):
        validate_payment(body)
        bill=d.get(ManualSubscription,org.id)
        if bill and bill.valid_until>body.validUntil.isoformat():raise HTTPException(422,'A renovação não pode reduzir a validade existente')
        chosen='custom' if g['stored_modules'](d,Config,org.id) is not None else (body.plan or (bill.plan if bill else org.plan))
        if chosen not in names or (chosen=='custom' and g['stored_modules'](d,Config,org.id) is None):raise HTTPException(422,'Defina os módulos da empresa antes de liberar o acesso.')
        if not bill:bill=ManualSubscription(org_id=org.id);d.add(bill)
        bill.plan=chosen;bill.status='ACTIVE';bill.valid_until=body.validUntil.isoformat();org.plan=chosen
        payment=Payment(org_id=org.id,admin_id=a.id,amount_cents=int(body.amount*100),paid_on=body.paidOn.isoformat(),method=body.method,reference=body.reference.strip(),plan=chosen,valid_until=bill.valid_until)
        d.add(payment);d.flush();log(d,a,org.id,'payment.recorded',{'paymentId':payment.id,'amountCents':payment.amount_cents,'validUntil':bill.valid_until,'plan':chosen})
        return payment
    def issue(d,a,org,email):
        if d.scalar(select(User).where(User.org_id==org.id)):raise HTTPException(409,'A empresa já tem conta; o cliente deve usar o login existente.')
        if not paid(d,org.id):raise HTTPException(409,'Libere a assinatura antes de emitir um convite.')
        token=secrets.token_urlsafe(36);row=d.get(Invite,org.id)
        if not row:row=Invite(org_id=org.id);d.add(row)
        row.email=email;row.token_hash=hashlib.sha256(token.encode()).hexdigest();row.expires=utc()+timedelta(days=7);row.used='false'
        log(d,a,org.id,'invite.issued',{'email':email});return token
    def contact(d):
        row=d.get(Config,'contact')
        return json.loads(row.value) if row else {'whatsapp':'','email':''}
    @app.get('/api/public/contact')
    def public_contact(d=Depends(db)):return contact(d)
    @app.get('/administracao')
    def admin_page():return FileResponse(g['ROOT']/'static'/'admin.html',headers={'Cache-Control':'no-store'})
    @app.post('/api/platform/login')
    def login(body:AdminLogin,req:Request,response:Response,d=Depends(db)):
        email=body.email.strip().lower();g['throttle'](req,'platform:'+email)
        admin=d.scalar(select(Admin).where(Admin.email==email))
        ok=False
        if admin:
            try:ok=PH.verify(admin.password,body.password)
            except Exception:pass
        if not ok:raise HTTPException(401,'Credenciais administrativas inválidas')
        mfa=d.get(g['AdminMFA'],admin.id)
        if mfa:
            from security_v15 import verify
            if not verify(d,g['AdminMFA'],mfa,g['FERNET'],body.otp):raise HTTPException(401,'Código do autenticador ausente, inválido ou já utilizado')
        elif os.getenv('REQUIRE_ADMIN_MFA','false').lower()=='true':raise HTTPException(403,'Ative o autenticador no servidor antes de entrar')
        raw=secrets.token_urlsafe(48);sess=AdminSession(hash=hashlib.sha256(raw.encode()).hexdigest(),admin_id=admin.id,csrf=secrets.token_urlsafe(32),expires=utc()+timedelta(hours=8))
        d.add(sess);d.commit();response.set_cookie('sv_admin',raw,httponly=True,secure=g['COOKIE_SECURE'],samesite='strict',max_age=28800,path='/api/platform')
        return {'email':admin.email,'csrf':sess.csrf}
    @app.get('/api/platform/me')
    def me(ctx=Depends(admin_context)):
        _,a,s=ctx;return {'email':a.email,'csrf':s.csrf}
    @app.post('/api/platform/logout')
    def logout(response:Response,ctx=Depends(admin_context)):
        d,a,s=ctx;d.delete(s);d.commit();response.delete_cookie('sv_admin',path='/api/platform');return {'ok':True}
    @app.get('/api/platform/overview')
    def overview(ctx=Depends(admin_context)):
        d,a,_=ctx;rows=[]
        for org in d.scalars(select(Org).order_by(Org.created.desc())).all():
            bill=d.get(ManualSubscription,org.id);inv=d.get(Invite,org.id)
            owner=d.scalar(select(User).where(User.org_id==org.id,User.role=='owner').order_by(User.created))
            rows.append({'id':org.id,'company':org.name,'email':owner.email if owner else inv.email if inv else '', 'hasAccount':bool(owner),'status':status(bill),'plan':bill.plan if bill else 'pending','validUntil':bill.valid_until if bill else None,**g['account_access'](d,org.id)})
        month=today()[:7]
        total=d.scalar(select(func.sum(Payment.amount_cents)).where(Payment.paid_on.like(month+'%'))) or 0
        return {'companies':rows,'receivedMonthCents':total,'contact':contact(d),'today':today(),'moduleCatalog':g['module_catalog']()}
    @app.post('/api/platform/contact')
    def save_contact(body:ContactInput,ctx=Depends(admin_context)):
        d,a,_=ctx;phone=re.sub(r'\D','',body.whatsapp);email=normalize_email(body.email) if body.email.strip() else ''
        if phone and not 10<=len(phone)<=15:raise HTTPException(422,'Use número internacional com DDI e DDD')
        cfg=d.get(Config,'contact');value=json.dumps({'whatsapp':phone,'email':email})
        if cfg:cfg.value=value
        else:d.add(Config(id='contact',value=value))
        log(d,a,None,'contact.updated',{});d.commit();return {'ok':True}
    @app.post('/api/platform/invite',status_code=201)
    def new_invite(body:InviteInput,ctx=Depends(admin_context)):
        d,a,_=ctx;validate_payment(body);email=normalize_email(body.email)
        if d.scalar(select(User).where(User.email==email)) or d.scalar(select(Invite).where(Invite.email==email)):
            raise HTTPException(409,'E-mail já cadastrado ou convidado. Procure a empresa na administração.')
        if body.modules is None and body.plan not in ('starter','pro','business'):raise HTTPException(422,'Selecione os módulos da empresa.')
        chosen='custom' if body.modules is not None else body.plan
        org=Org(name=body.company.strip(),slug='cliente-'+secrets.token_hex(8),plan=chosen);d.add(org);d.flush()
        if body.modules is not None:
            selection=g['save_modules'](d,Config,org.id,ModuleSelection(modules=body.modules,seatLimit=body.seatLimit))
            log(d,a,org.id,'modules.updated',selection.model_dump())
        apply_payment(d,a,org,body);token=issue(d,a,org,email);d.commit();return {'orgId':org.id,'invite':token,'email':email}
    @app.put('/api/platform/companies/{oid}/modules')
    def configure_modules(oid:str,body:ModuleSelection,ctx=Depends(admin_context)):
        d,a,_=ctx;org=get_org(d,oid)
        selection=g['save_modules'](d,Config,oid,body)
        org.plan='custom';bill=d.get(ManualSubscription,oid)
        if bill:bill.plan='custom'
        log(d,a,oid,'modules.updated',selection.model_dump());d.commit()
        return {'ok':True,**g['account_access'](d,oid)}
    @app.post('/api/platform/companies/{oid}/payment')
    def register_payment(oid:str,body:PaymentInput,ctx=Depends(admin_context)):
        d,a,_=ctx;org=get_org(d,oid);payment=apply_payment(d,a,org,body);d.commit();return {'ok':True,'paymentId':payment.id}
    @app.post('/api/platform/companies/{oid}/suspend')
    def suspend(oid:str,ctx=Depends(admin_context)):
        d,a,_=ctx;get_org(d,oid);bill=d.get(ManualSubscription,oid)
        if not bill:raise HTTPException(409,'Empresa ainda não tem assinatura')
        bill.status='SUSPENDED';log(d,a,oid,'subscription.suspended',{});d.commit();return {'ok':True}
    @app.post('/api/platform/companies/{oid}/resume')
    def resume(oid:str,ctx=Depends(admin_context)):
        d,a,_=ctx;get_org(d,oid);bill=d.get(ManualSubscription,oid)
        if not bill or bill.status!='SUSPENDED' or bill.valid_until<today():raise HTTPException(409,'Só é possível reativar uma assinatura suspensa ainda válida. Para vencidas, registre a renovação.')
        bill.status='ACTIVE';log(d,a,oid,'subscription.resumed',{});d.commit();return {'ok':True}
    @app.post('/api/platform/companies/{oid}/invite')
    def reissue(oid:str,ctx=Depends(admin_context)):
        d,a,_=ctx;org=get_org(d,oid);inv=d.get(Invite,oid)
        if not inv:raise HTTPException(409,'Não há convite anterior')
        token=issue(d,a,org,inv.email);d.commit();return {'invite':token,'email':inv.email}
    @app.get('/api/platform/companies/{oid}/history')
    def history(oid:str,ctx=Depends(admin_context)):
        d,a,_=ctx;get_org(d,oid)
        payments=d.scalars(select(Payment).where(Payment.org_id==oid).order_by(Payment.created.desc())).all()
        logs=d.scalars(select(Audit).where(Audit.org_id==oid).order_by(Audit.created.desc()).limit(100)).all()
        return {'payments':[{'id':p.id,'amountCents':p.amount_cents,'paidOn':p.paid_on,'method':p.method,'reference':p.reference,'plan':p.plan,'validUntil':p.valid_until} for p in payments], 'events':[{'action':l.action,'at':l.created.isoformat()+'Z','admin':d.get(Admin,l.admin_id).email if d.get(Admin,l.admin_id) else '—'} for l in logs]}
