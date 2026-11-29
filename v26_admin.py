"""Private project documentation: company-scoped staff access and expiring upload links."""
import hashlib, json, secrets, io, warnings, re
from datetime import timedelta
from fastapi import Depends, HTTPException, Request, UploadFile, File
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy import Column, String, DateTime, Text, LargeBinary, select, func
from PIL import Image, ImageOps

class Unit(BaseModel):
    number:str=Field(default='',max_length=80)
    holder:str=Field(default='',max_length=160)
    address:str=Field(default='',max_length=300)
    utility:str=Field(default='',max_length=80)
    share:float=Field(default=0,ge=0,le=100)
class Units(BaseModel):
    generator:Unit=Field(default_factory=Unit)
    beneficiaries:list[Unit]=Field(default_factory=list,max_length=20)
class Review(BaseModel):
    status:str=Field(pattern='^(approved|rejected|pending)$')
class Signature(BaseModel):
    status:str=Field(pattern='^(pending|sent|signed|cancelled)$')
    reference:str=Field(default='',max_length=160)

def install(app,g):
    Base,R=g['Base'],g['Record'];db,ctx=g['db'],g['context'];utc,role,audit=g['utc'],g['req_role'],g['add_audit'];managers={'owner','admin','manager'}
    class Case(Base):
        __tablename__='sv26_admin_cases'
        id=Column(String,primary_key=True);org_id=Column(String,index=True,nullable=False);lead_id=Column(String,index=True,nullable=False)
        units=Column(LargeBinary,nullable=True);token_hash=Column(String,index=True,unique=True,nullable=True);expires=Column(DateTime,nullable=True)
        signature=Column(String,nullable=False,default='pending');signature_ref=Column(String,nullable=False,default='');released=Column(DateTime,nullable=True)
    class Doc(Base):
        __tablename__='sv26_admin_docs'
        id=Column(String,primary_key=True);org_id=Column(String,index=True,nullable=False);case_id=Column(String,index=True,nullable=False)
        kind=Column(String,nullable=False);mime=Column(String,nullable=False);data=Column(LargeBinary,nullable=False);status=Column(String,nullable=False,default='pending');created=Column(DateTime,nullable=False)
    Base.metadata.create_all(g['engine'])
    def crypto():
        key=g.get('FERNET')
        if key is None:raise HTTPException(503,'Configure a chave de criptografia para documentos pessoais.')
        return key
    def init_case(d,oid,contract_id,lid):
        x=d.get(Case,contract_id)
        if not x:
            x=Case(id=contract_id,org_id=oid,lead_id=lid);d.add(x);d.flush()
        return x
    g['sv26_admin_init']=init_case
    def staff_case(d,u,rid):
        role(u,managers);contract=g['get_record'](d,u.org_id,'contracts',rid);data=json.loads(contract.body)
        lid=data.get('leadId')
        if not lid:raise HTTPException(422,'Contrato sem cliente vinculado.')
        x=init_case(d,u.org_id,rid,lid)
        if x.lead_id!=lid:raise HTTPException(409,'Cliente do contrato foi alterado. Preserve o vínculo original do dossiê.')
        return x
    def units(x):
        if not x.units:return Units()
        return Units.model_validate_json(crypto().decrypt(x.units))
    def docs(d,x):
        return list(d.scalars(select(Doc).where(Doc.org_id==x.org_id,Doc.case_id==x.id).order_by(Doc.created)))
    def checklist(x):
        u=units(x)
        return {'identity':'Documento com foto','generator':'Conta da unidade geradora','address':'Comprovante de endereço',**{'beneficiary_'+str(i+1):'Conta da beneficiária '+str(i+1) for i in range(len(u.beneficiaries))},'contract':'Contrato assinado','power':'Procuração (quando necessária)'}
    def detail(d,x):
        rows=docs(d,x);names=checklist(x)
        return {'id':x.id,'units':units(x).model_dump(),'signature':x.signature,'signatureRef':x.signature_ref,'released':bool(x.released),'linkActive':bool(x.token_hash and x.expires and x.expires>utc()),'checklist':[{'kind':k,'name':n,'status':next((z.status for z in rows if z.kind==k),'missing')} for k,n in names.items()]}
    @app.get('/api/sv26/admin')
    def list_cases(c=Depends(ctx)):
        d,u,_=c;role(u,managers);out=[]
        for contract in d.scalars(select(R).where(R.org_id==u.org_id,R.kind=='contracts').order_by(R.updated.desc()).limit(500)):
            body=json.loads(contract.body)
            if not body.get('leadId'):continue
            x=d.get(Case,contract.id)
            approved=d.scalar(select(func.count()).select_from(Doc).where(Doc.org_id==u.org_id,Doc.case_id==contract.id,Doc.status=='approved')) if x else 0
            out.append({'id':contract.id,'name':body.get('name','Contrato'),'value':body.get('value',0),'signature':x.signature if x else 'pending','released':bool(x and x.released),'approvedDocs':approved,'proposalId':body.get('proposalId','')})
        return out
    @app.get('/api/sv26/admin/{rid}')
    def get_case(rid:str,c=Depends(ctx)):
        d,u,_=c;x=staff_case(d,u,rid);result=detail(d,x);d.commit();return result
    @app.put('/api/sv26/admin/{rid}/units')
    def save_units(rid:str,b:Units,c=Depends(ctx)):
        d,u,_=c;x=staff_case(d,u,rid)
        if sum(y.share for y in b.beneficiaries)>100.00001:raise HTTPException(422,'Rateio total acima de 100%.')
        previous=units(x)
        if any(z.kind.startswith('beneficiary_') and z.status=='approved' for z in docs(d,x)) and previous.beneficiaries!=b.beneficiaries:raise HTTPException(409,'Reabra a conferência das contas beneficiárias antes de alterá-las.')
        x.units=crypto().encrypt(b.model_dump_json().encode());x.released=None
        audit(d,u,u.org_id,'admin.units',{'id':rid});d.commit();return detail(d,x)
    @app.post('/api/sv26/admin/{rid}/link')
    def new_link(rid:str,c=Depends(ctx)):
        d,u,_=c;x=staff_case(d,u,rid);crypto()
        if x.released:raise HTTPException(409,'Dossiê liberado. Reabra a conferência antes de emitir outro link.')
        token=secrets.token_urlsafe(40);x.token_hash=hashlib.sha256(token.encode()).hexdigest();x.expires=utc()+timedelta(days=7);audit(d,u,u.org_id,'admin.upload_link',{'id':rid});d.commit();return {'path':'/documentacao#'+token}
    @app.delete('/api/sv26/admin/{rid}/link')
    def revoke(rid:str,c=Depends(ctx)):
        d,u,_=c;x=staff_case(d,u,rid);x.token_hash=None;x.expires=None;audit(d,u,u.org_id,'admin.revoke_link',{'id':rid});d.commit();return {'ok':True}
    def public_case(req,d):
        t=req.headers.get('x-doc-token','')
        x=d.scalar(select(Case).where(Case.token_hash==hashlib.sha256(t.encode()).hexdigest())) if 40<=len(t)<=100 else None
        if not x or not x.expires or x.expires<=utc() or x.released or not g['paid_access'](d,x.org_id):raise HTTPException(401,'Link inválido, encerrado ou expirado.')
        contract=g['get_record'](d,x.org_id,'contracts',x.id)
        if json.loads(contract.body).get('leadId')!=x.lead_id:raise HTTPException(401,'Link inválido.')
        return x
    @app.get('/documentacao')
    def upload_page():return FileResponse(g['ROOT']/'static'/'doc-upload.html',headers={'Cache-Control':'no-store'})
    @app.get('/api/sv26/public/docs')
    def public_docs(req:Request,d=Depends(db)):
        x=public_case(req,d);rows=docs(d,x)
        return {'checklist':[{'kind':k,'name':n,'status':next((z.status for z in rows if z.kind==k),'missing')} for k,n in checklist(x).items() if k!='contract']}
    @app.post('/api/sv26/public/docs/{kind}')
    async def public_upload(kind:str,req:Request,file:UploadFile=File(...),d=Depends(db)):
        x=public_case(req,d)
        if kind=='contract' or kind not in checklist(x):raise HTTPException(422,'Documento não solicitado.')
        return await store(d,x,kind,file)
    async def store(d,x,kind,file):
        key=crypto();rid=x.id+':'+kind;old=d.get(Doc,rid)
        if old and old.status=='approved':raise HTTPException(409,'Documento já aprovado.')
        raw=await file.read(5*1024*1024+1)
        if not raw or len(raw)>5*1024*1024:raise HTTPException(413,'Arquivo vazio ou acima de 5 MB.')
        if raw.startswith(b'%PDF-'):mime='application/pdf'
        else:
            try:
                with warnings.catch_warnings():
                    warnings.simplefilter('error',Image.DecompressionBombWarning)
                    with Image.open(io.BytesIO(raw)) as im:
                        if im.format not in ('PNG','JPEG') or im.width*im.height>16_000_000:raise ValueError()
                        im=ImageOps.exif_transpose(im);im.thumbnail((2600,2600));buf=io.BytesIO();im.convert('RGB').save(buf,'JPEG',quality=92);raw=buf.getvalue()
                mime='image/jpeg'
            except (OSError,ValueError,Image.DecompressionBombError,Image.DecompressionBombWarning):raise HTTPException(422,'Envie PDF, JPEG ou PNG válido.') from None
        d.merge(Doc(id=rid,org_id=x.org_id,case_id=x.id,kind=kind,mime=mime,data=key.encrypt(raw),status='pending',created=utc()));x.released=None;d.commit();return {'ok':True}
    @app.post('/api/sv26/admin/{rid}/docs/{kind}')
    async def staff_upload(rid:str,kind:str,file:UploadFile=File(...),c=Depends(ctx)):
        d,u,_=c;x=staff_case(d,u,rid)
        if kind not in checklist(x):raise HTTPException(422,'Documento não solicitado.')
        result=await store(d,x,kind,file);audit(d,u,u.org_id,'admin.upload',{'id':rid,'kind':kind});d.commit();return result
    @app.get('/api/sv26/admin/{rid}/docs/{kind}')
    def download(rid:str,kind:str,c=Depends(ctx)):
        d,u,_=c;x=staff_case(d,u,rid);z=d.get(Doc,x.id+':'+kind)
        if not z or z.org_id!=u.org_id:raise HTTPException(404,'Arquivo não encontrado.')
        audit(d,u,u.org_id,'admin.download',{'id':rid,'kind':kind});d.commit()
        extension='pdf' if z.mime=='application/pdf' else 'jpg'
        return Response(crypto().decrypt(z.data),media_type=z.mime,headers={'Content-Disposition':f'attachment; filename="documento.{extension}"','Cache-Control':'no-store'})
    @app.put('/api/sv26/admin/{rid}/docs/{kind}')
    def review(rid:str,kind:str,b:Review,c=Depends(ctx)):
        d,u,_=c;x=staff_case(d,u,rid);z=d.get(Doc,x.id+':'+kind)
        if not z or z.org_id!=u.org_id:raise HTTPException(404,'Arquivo não encontrado.')
        z.status=b.status;x.released=None;audit(d,u,u.org_id,'admin.review',{'id':rid,'kind':kind,'status':b.status});d.commit();return detail(d,x)
    @app.delete('/api/sv26/admin/{rid}/docs/{kind}')
    def remove(rid:str,kind:str,c=Depends(ctx)):
        d,u,_=c;x=staff_case(d,u,rid);z=d.get(Doc,x.id+':'+kind)
        if not z or z.org_id!=u.org_id:raise HTTPException(404,'Arquivo não encontrado.')
        d.delete(z);x.released=None;audit(d,u,u.org_id,'admin.remove',{'id':rid,'kind':kind});d.commit();return detail(d,x)
    @app.put('/api/sv26/admin/{rid}/signature')
    def signature(rid:str,b:Signature,c=Depends(ctx)):
        d,u,_=c;x=staff_case(d,u,rid);x.signature=b.status;x.signature_ref=b.reference;x.released=None
        contract=g['get_record'](d,u.org_id,'contracts',rid);data=json.loads(contract.body);data['status']={'pending':'Rascunho','sent':'Enviado','signed':'Assinado','cancelled':'Cancelado'}[b.status];contract.body=json.dumps(data,ensure_ascii=False);contract.updated=utc()
        audit(d,u,u.org_id,'admin.signature_manual',{'id':rid,'status':b.status});d.commit();return detail(d,x)
    @app.post('/api/sv26/admin/{rid}/release')
    def release(rid:str,c=Depends(ctx)):
        d,u,_=c;x=staff_case(d,u,rid);approved={z.kind for z in docs(d,x) if z.status=='approved'};required=set(checklist(x))-{'power'}
        if x.signature!='signed' or not required.issubset(approved):raise HTTPException(409,'Conclua a conferência documental e a assinatura.')
        udata=units(x)
        if not udata.generator.number.strip() or any(not q.number.strip() for q in udata.beneficiaries):raise HTTPException(422,'Preencha os números das unidades consumidoras.')
        x.released=utc();x.token_hash=None;x.expires=None;audit(d,u,u.org_id,'admin.release',{'id':rid});d.commit();return detail(d,x)
