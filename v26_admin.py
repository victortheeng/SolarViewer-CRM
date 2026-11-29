"""Private project documentation: company-scoped staff access and expiring upload links."""
import hashlib, json, secrets, io, warnings, re, subprocess, sys, tempfile, unicodedata
import httpx
from urllib.parse import urlparse, quote
from pathlib import Path
from datetime import timedelta, date
from fastapi import Depends, HTTPException, Request, UploadFile, File
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy import Column, String, DateTime, Text, LargeBinary, select, func
from sqlalchemy.orm import defer
from sqlalchemy.exc import IntegrityError
from PIL import Image, ImageOps

class Unit(BaseModel):
    customer_code:str=Field(default='',max_length=80)
    number:str=Field(default='',max_length=80)
    holder:str=Field(default='',max_length=160)
    address:str=Field(default='',max_length=300)
    utility:str=Field(default='',max_length=80)
    share:float=Field(default=0,ge=0,le=100)
class Units(BaseModel):
    generator:Unit=Field(default_factory=Unit)
    beneficiaries:list[Unit]=Field(default_factory=list,max_length=20)
class Profile(BaseModel):
    name:str=Field(default='',max_length=160)
    email:str=Field(default='',max_length=160)
    cpf:str=Field(default='',max_length=24)
    rg:str=Field(default='',max_length=40)
    rg_issuer:str=Field(default='',max_length=80)
    rg_issue_date:str=Field(default='',max_length=10)
    phone:str=Field(default='',max_length=40)
class Review(BaseModel):
    status:str=Field(pattern='^(approved|rejected|pending)$')
class Signature(BaseModel):
    status:str=Field(pattern='^(pending|sent|signed|cancelled)$')
    reference:str=Field(default='',max_length=160)

def install(app,g):
    Base,R=g['Base'],g['Record'];db,ctx=g['db'],g['context'];utc,role,audit=g['utc'],g['req_role'],g['add_audit'];managers={'owner','admin','manager','administrative'};commercial=managers|{'seller'}
    class Case(Base):
        __tablename__='sv26_admin_cases'
        id=Column(String,primary_key=True);org_id=Column(String,index=True,nullable=False);lead_id=Column(String,index=True,nullable=False)
        units=Column(LargeBinary,nullable=True);token_hash=Column(String,index=True,unique=True,nullable=True);expires=Column(DateTime,nullable=True)
        signature=Column(String,nullable=False,default='pending');signature_ref=Column(String,nullable=False,default='');released=Column(DateTime,nullable=True)
    class Doc(Base):
        __tablename__='sv26_admin_docs'
        id=Column(String,primary_key=True);org_id=Column(String,index=True,nullable=False);case_id=Column(String,index=True,nullable=False)
        kind=Column(String,nullable=False);mime=Column(String,nullable=False);data=Column(LargeBinary,nullable=False);status=Column(String,nullable=False,default='pending');created=Column(DateTime,nullable=False)
    class Workflow(Base):
        __tablename__='sv272_admin_workflow'
        id=Column(String,primary_key=True);org_id=Column(String,index=True,nullable=False)
        profile=Column(LargeBinary,nullable=True);submitted=Column(DateTime,nullable=True);called=Column(DateTime,nullable=True)
        call_by=Column(String,nullable=True)
    class AdminStep(Base):
        __tablename__='sv276_admin_steps'
        id=Column(String,primary_key=True);org_id=Column(String,index=True,nullable=False)
        step=Column(String,nullable=False,default='1')
    class ClickJob(Base):
        __tablename__='sv273_clicksign_jobs'
        id=Column(String,primary_key=True);org_id=Column(String,index=True,nullable=False)
        mode=Column(String,nullable=False);envelope=Column(String,nullable=True);document=Column(String,nullable=True)
        phase=Column(String,nullable=False,default='creating')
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
    def meta(d,x):
        m=d.get(Workflow,x.id)
        if not m:
            m=Workflow(id=x.id,org_id=x.org_id);d.add(m);d.flush()
        return m
    def staff_case(d,u,rid,write=False):
        role(u,commercial);contract=g['get_record'](d,u.org_id,'contracts',rid);data=json.loads(contract.body)
        lid=data.get('leadId')
        if not lid:raise HTTPException(422,'Contrato sem cliente vinculado.')
        x=init_case(d,u.org_id,rid,lid)
        if x.lead_id!=lid:raise HTTPException(409,'Cliente do contrato foi alterado.')
        m=meta(d,x)
        if u.role=='seller' and (m.submitted or x.released):
            raise HTTPException(403,'Documentação encaminhada ao administrativo.')
        if write and x.released:raise HTTPException(409,'Processo concluído; somente leitura. Solicite reabertura à direção.')
        return x
    def units(x):
        if not x.units:return Units()
        return Units.model_validate_json(crypto().decrypt(x.units))
    def profile(d,x):
        m=meta(d,x)
        if m.profile:return Profile.model_validate_json(crypto().decrypt(m.profile))
        lead=g['serialize'](g['get_record'](d,x.org_id,'leads',x.lead_id))
        return Profile(name=lead.get('name') or '',email=lead.get('email') or '',phone=lead.get('phone') or '')
    def docs(d,x):
        return list(d.scalars(select(Doc).options(defer(Doc.data)).where(Doc.org_id==x.org_id,Doc.case_id==x.id).order_by(Doc.created)))
    def checklist(x):
        u=units(x)
        return {'rg_front':'RG — frente','rg_back':'RG — verso','generator':'Conta de energia geradora','meter':'Foto do relógio de energia','roof':'Foto do telhado',**{'beneficiary_'+str(i+1):'Conta da beneficiária '+str(i+1) for i in range(len(u.beneficiaries))},'contract':'Contrato assinado','material_invoice':'Nota fiscal dos materiais'}
    def intake_kinds(x):
        return set(checklist(x))-{'contract','material_invoice','customer_invoice'}
    def required_intake(x):
        return {'rg_front','rg_back','generator','meter','roof'}
    def required_admin(x):
        return required_intake(x)|{'contract','material_invoice'}
    def valid_email(value):
        return bool(re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+',value.strip()))
    def cpf_valid(value):
        n=re.sub(r'\D','',value)
        if len(n)!=11 or len(set(n))==1:return False
        for i in (9,10):
            if int(n[i])!=(sum(int(n[k])*(i+1-k) for k in range(i))*10%11)%10:return False
        return True
    def issue_date_valid(value):
        try:return date.fromisoformat(value)<=utc().date()
        except (ValueError,TypeError):return False
    def pending_groups(d,x,rows=None):
        rows=docs(d,x) if rows is None else rows
        names=checklist(x);state={z.kind:z.status for z in rows};m=meta(d,x);pr=profile(d,x);u=units(x)
        intake=[names[k] for k in names if k in required_intake(x) and state.get(k) in (None,'rejected')]
        if not valid_email(pr.email):intake.append('E-mail do cliente')
        first=[];second=[]
        for k in names:
            if (k in required_admin(x) or k in state) and state.get(k)!='approved':
                label=names[k]+' — '+('anexar' if k not in state else 'solicitar novo arquivo' if state[k]=='rejected' else 'conferir')
                (second if k in {'contract','material_invoice'} else first).append(label)
        for ok,label in [(pr.name.strip(),'Nome completo'),(cpf_valid(pr.cpf),'CPF válido'),(pr.rg.strip(),'Número do RG'),(pr.rg_issuer.strip(),'Órgão expedidor do RG'),(issue_date_valid(pr.rg_issue_date),'Data de expedição do RG'),(valid_email(pr.email),'E-mail válido')]:
            if not ok:first.append(label)
        if not u.generator.customer_code.strip():first.append('Código do cliente — geradora')
        for i,b in enumerate(u.beneficiaries):
            if not b.customer_code.strip() and (b.number.strip() or b.holder.strip() or b.address.strip() or b.utility.strip() or b.share or 'beneficiary_'+str(i+1) in state):first.append('Código do cliente — beneficiária '+str(i+1))
        if x.signature!='signed':second.append('Assinatura do contrato')
        return intake,[first,second,[] if m.called else ['Confirmar contato com o cliente']]
    def pending(d,x,rows=None):
        intake,groups=pending_groups(d,x,rows)
        return intake,[t for group in groups for t in group]
    def current_step(d,x,groups):
        st=d.get(AdminStep,x.id)
        requested=int(st.step) if st and st.step in ('1','2','3') else 1
        limit=1 if groups[0] else 2 if groups[1] else 3
        return min(requested,limit)
    @app.put('/api/sv26/admin/{rid}/step/{step}')
    def set_step(rid:str,step:int,c=Depends(ctx)):
        d,u,_=c;role(u,managers);x=staff_case(d,u,rid,True)
        if not meta(d,x).submitted:raise HTTPException(409,'Aguardando envio comercial.')
        _,groups=pending_groups(d,x)
        now=current_step(d,x,groups)
        if step not in (1,2,3) or step>now+1:raise HTTPException(422,'Etapa inválida.')
        if step>now and groups[now-1]:raise HTTPException(409,'Conclua as pendências desta etapa antes de avançar.')
        st=d.get(AdminStep,x.id)
        if not st:st=AdminStep(id=x.id,org_id=x.org_id,step=str(step));d.add(st)
        else:st.step=str(step)
        audit(d,u,u.org_id,'admin.step',{'id':rid,'step':step});d.commit();return detail(d,x)
    def detail(d,x):
        rows=docs(d,x);names=checklist(x);m=meta(d,x);intake,groups=pending_groups(d,x,rows);todo=[t for group in groups for t in group];pr=profile(d,x)
        legacy={'customer_invoice':'Nota fiscal do cliente (histórico)','identity':'Documento de identificação anterior','address':'Comprovante de endereço anterior','power':'Procuração'}
        for z in rows:
            if z.kind not in names:names[z.kind]=legacy.get(z.kind,'Documento anterior')
        contract=g['serialize'](g['get_record'](d,x.org_id,'contracts',x.id))
        return {'id':x.id,'name':contract.get('name','Contrato'),'value':contract.get('value',0),'proposalId':contract.get('proposalId',''),'profile':pr.model_dump(),'units':units(x).model_dump(),'signature':x.signature,'signatureRef':x.signature_ref,'released':bool(x.released),'legacyCompleted':bool(x.released and not m.called),'submitted':bool(m.submitted),'called':bool(m.called),'intakeMissing':intake,'pending':todo,'step':current_step(d,x,groups),'stepPending':groups,'checklist':[{'kind':k,'name':n,'status':next((z.status for z in rows if z.kind==k),'missing'),'required':k in required_admin(x)} for k,n in names.items()]}
    def summaries(d,oid):
        out=[]
        for contract in d.scalars(select(R).where(R.org_id==oid,R.kind=='contracts').order_by(R.updated.desc()).limit(1500)):
            body=json.loads(contract.body);lid=body.get('leadId')
            if not lid:continue
            x=d.get(Case,contract.id)
            if not x:continue
            m=meta(d,x);intake,groups=pending_groups(d,x);todo=[t for group in groups for t in group]
            out.append({'id':x.id,'leadId':lid,'name':body.get('name','Contrato'),'value':body.get('value',0),'signature':x.signature,'released':bool(x.released),'legacyCompleted':bool(x.released and not m.called),'submitted':bool(m.submitted),'intakeMissing':intake,'pending':todo,'step':current_step(d,x,groups),'stepPending':groups,'proposalId':body.get('proposalId','')})
        return out
    def pipeline_flags(d,oid):
        out={}
        for x in d.scalars(select(Case).outerjoin(Workflow,Workflow.id==Case.id).where(Case.org_id==oid,Case.released.is_(None),Workflow.submitted.is_(None))):
            missing,_=pending(d,x);out[x.lead_id]=out.get(x.lead_id,0)+max(1,len(missing))
        return out
    g['sv272_pipeline_flags']=pipeline_flags
    g['sv273_has_case']=lambda d,oid,kind,rid: bool(d.scalar(select(Case.id).where(Case.org_id==oid,(Case.id if kind=='contracts' else Case.lead_id)==rid).limit(1)))
    @app.get('/api/sv26/admin')
    def list_cases(c=Depends(ctx)):
        d,u,_=c;role(u,managers);out=summaries(d,u.org_id);d.commit();return [x for x in out if x['submitted'] or x['released']]
    @app.get('/api/sv26/intake/{lid}')
    def sale_cases(lid:str,c=Depends(ctx)):
        d,u,_=c;role(u,commercial);g['get_record'](d,u.org_id,'leads',lid)
        out=[{'id':x['id'],'name':x['name'],'value':x['value'],'submitted':x['submitted'],'released':x['released']} for x in summaries(d,u.org_id) if x['leadId']==lid]
        d.commit();return out
    @app.get('/api/sv26/notifications')
    def notifications(c=Depends(ctx)):
        d,u,_=c;role(u,commercial);out=[]
        for x in summaries(d,u.org_id):
            if x['released']:continue
            if not x['submitted']:
                if u.role!='administrative':out.append({'id':'intake-'+x['id'],'route':'pipeline','name':x['name'],'message':'Enviar documentação da venda'+(': '+', '.join(x['intakeMissing']) if x['intakeMissing'] else '')})
            elif u.role in managers and x['pending']:out.append({'id':'admin-'+x['id'],'route':'adminops','name':x['name'],'message':'; '.join(x['pending'])})
        d.commit();return out
    @app.get('/api/sv26/admin/{rid}')
    def get_case(rid:str,c=Depends(ctx)):
        d,u,_=c;x=staff_case(d,u,rid);result=detail(d,x)
        if u.role=='seller':
            result['pending']=[]
            result['stepPending']=[]
            result['profile']={k:result['profile'][k] for k in ('name','email','phone')}
            result['checklist']=[z for z in result['checklist'] if z['kind'] in intake_kinds(x)]
        d.commit();return result
    @app.put('/api/sv26/admin/{rid}/profile')
    def save_profile(rid:str,b:Profile,c=Depends(ctx)):
        d,u,_=c;x=staff_case(d,u,rid,True);m=meta(d,x)
        if b.email and not valid_email(b.email):raise HTTPException(422,'E-mail inválido.')
        if b.rg_issue_date and not issue_date_valid(b.rg_issue_date):raise HTTPException(422,'Data de expedição inválida.')
        if u.role=='seller':
            old=profile(d,x);old.email=b.email;pr=old
        else:pr=b
        if profile(d,x)!=pr:
            m.profile=crypto().encrypt(pr.model_dump_json().encode());m.called=None
        audit(d,u,u.org_id,'admin.profile',{'id':rid});d.commit();return {'ok':True}
    @app.put('/api/sv26/admin/{rid}/units')
    def save_units(rid:str,b:Units,c=Depends(ctx)):
        d,u,_=c;x=staff_case(d,u,rid,True)
        if sum(y.share for y in b.beneficiaries)>100.00001:raise HTTPException(422,'Rateio total acima de 100%.')
        old=units(x)
        if len(b.beneficiaries)<len(old.beneficiaries) and any(z.kind.startswith('beneficiary_') and int(z.kind.split('_')[-1])>len(b.beneficiaries) for z in docs(d,x)):
            raise HTTPException(409,'Exclua primeiro os anexos das últimas beneficiárias removidas.')
        if len(b.beneficiaries)<len(old.beneficiaries) and b.beneficiaries!=old.beneficiaries[:len(b.beneficiaries)]:raise HTTPException(409,'Remova beneficiárias a partir da última para preservar os anexos.')
        if old!=b:
            for z in docs(d,x):
                if z.kind=='generator' and old.generator!=b.generator or z.kind.startswith('beneficiary_') and old.beneficiaries!=b.beneficiaries:
                    if z.status=='approved':z.status='pending'
            x.units=crypto().encrypt(b.model_dump_json().encode());meta(d,x).called=None
        audit(d,u,u.org_id,'admin.units',{'id':rid});d.commit();return {'ok':True}
    @app.post('/api/sv26/admin/{rid}/submit')
    def submit(rid:str,c=Depends(ctx)):
        d,u,_=c;x=staff_case(d,u,rid,True);missing,_=pending(d,x)
        if missing:raise HTTPException(422,'Faltam: '+', '.join(missing))
        meta(d,x).submitted=utc();x.token_hash=None;x.expires=None;audit(d,u,u.org_id,'admin.intake_submitted',{'id':rid});d.commit();return {'ok':True}
    @app.get('/documentacao')
    def upload_page():return Response('Envio externo de documentos desativado. Procure a empresa.',status_code=410,media_type='text/plain')
    @app.post('/api/sv26/admin/{rid}/extract')
    def extract(rid:str,c=Depends(ctx)):
        d,u,_=c;role(u,managers);x=staff_case(d,u,rid,True);profile_fields={};generator_fields={}
        from v21 import bill_candidates
        for kind in ('rg_front','rg_back','generator'):
            z=d.get(Doc,x.id+':'+kind)
            if not z or z.org_id!=u.org_id:continue
            try:
                with tempfile.TemporaryDirectory(prefix='sv-doc-') as tmp:
                    path=Path(tmp)/'doc';path.write_bytes(crypto().decrypt(z.data))
                    r=subprocess.run([sys.executable,str(g['ROOT']/'bill_worker_v21.py'),'pdf' if z.mime=='application/pdf' else 'image',str(path)],capture_output=True,timeout=30)
                    if r.returncode:continue
                    txt=r.stdout.decode('utf-8',errors='replace')[:40000]
            except subprocess.TimeoutExpired:continue
            if kind=='generator':
                cand=bill_candidates(txt)
                for k,target in [('name','holder'),('address','address'),('utility','utility')]:
                    if len(cand.get(k,[]))==1:generator_fields[target]=cand[k][0]
            normalized=unicodedata.normalize('NFKD',txt)
            normalized=''.join(ch for ch in normalized if not unicodedata.combining(ch))
            for key,pattern in [('cpf',r'(?im)\bCPF\s*[:.-]?\s*(\d{3}[. ]?\d{3}[. ]?\d{3}[- ]?\d{2})\b'),('rg',r'(?im)\b(?:RG|REGISTRO GERAL)\s*[:.-]?\s*([\d.\-]{5,18})'),('name',r'(?im)^\s*(?:NOME COMPLETO|NOME)\s*:\s*([^\r\n]{3,160})')]:
                if kind=='generator' and key!='cpf':continue
                values={m.strip() for m in re.findall(pattern,normalized)}
                if key=='cpf':values={n for n in values if cpf_valid(n)}
                if len(values)==1:
                    value=next(iter(values))
                    if key in profile_fields and profile_fields[key]!=value:profile_fields.pop(key,None)
                    else:profile_fields[key]=value
            if kind=='generator':
                nums=set(re.findall(r'(?im)\b(?:UNIDADE CONSUMIDORA|UC|CONTA CONTRATO)\s*[:.-]?\s*(\d{5,20})\b',normalized))
                if len(nums)==1:generator_fields['number']=next(iter(nums))
                codes=set(re.findall(r'(?im)\b(?:CODIGO\s+(?:DO\s+)?CLIENTE|COD\.?\s+(?:DO\s+)?CLIENTE)\s*[:.-]?\s*(\d{4,25})\b',normalized))
                if len(codes)==1:generator_fields['customer_code']=next(iter(codes))
        audit(d,u,u.org_id,'admin.extract',{'id':rid});d.commit()
        return {'profile':profile_fields,'generator':generator_fields,'notice':'Sugestões de leitura. Confira nos documentos originais antes de salvar.'}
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
        d.merge(Doc(id=rid,org_id=x.org_id,case_id=x.id,kind=kind,mime=mime,data=key.encrypt(raw),status='pending',created=utc()));meta(d,x).called=None;d.flush();return {'ok':True}
    @app.post('/api/sv26/admin/{rid}/docs/{kind}')
    async def staff_upload(rid:str,kind:str,file:UploadFile=File(...),c=Depends(ctx)):
        d,u,_=c;x=staff_case(d,u,rid,True)
        if u.role=='seller' and kind not in intake_kinds(x):raise HTTPException(403,'Documento administrativo.')
        if kind not in checklist(x):raise HTTPException(422,'Documento não solicitado.')
        result=await store(d,x,kind,file);audit(d,u,u.org_id,'admin.upload',{'id':rid,'kind':kind});d.commit();return result
    @app.get('/api/sv26/admin/{rid}/docs/{kind}')
    def download(rid:str,kind:str,view:bool=False,c=Depends(ctx)):
        d,u,_=c;x=staff_case(d,u,rid)
        if u.role=='seller' and kind not in intake_kinds(x):raise HTTPException(403,'Documento administrativo.')
        z=d.get(Doc,x.id+':'+kind)
        if not z or z.org_id!=u.org_id:raise HTTPException(404,'Arquivo não encontrado.')
        audit(d,u,u.org_id,'admin.download',{'id':rid,'kind':kind});d.commit()
        extension='pdf' if z.mime=='application/pdf' else 'jpg'
        return Response(crypto().decrypt(z.data),media_type=z.mime,headers={'Content-Disposition':f'{"inline" if view else "attachment"}; filename="documento.{extension}"','Cache-Control':'no-store','X-Content-Type-Options':'nosniff'})
    @app.put('/api/sv26/admin/{rid}/docs/{kind}')
    def review(rid:str,kind:str,b:Review,c=Depends(ctx)):
        d,u,_=c;role(u,managers);x=staff_case(d,u,rid,True);z=d.get(Doc,x.id+':'+kind)
        if not z or z.org_id!=u.org_id:raise HTTPException(404,'Arquivo não encontrado.')
        z.status=b.status;meta(d,x).called=None;audit(d,u,u.org_id,'admin.review',{'id':rid,'kind':kind,'status':b.status});d.commit();return detail(d,x)
    @app.delete('/api/sv26/admin/{rid}/docs/{kind}')
    def remove(rid:str,kind:str,c=Depends(ctx)):
        d,u,_=c;x=staff_case(d,u,rid,True)
        if u.role=='seller' and kind not in intake_kinds(x):raise HTTPException(403,'Documento administrativo.')
        z=d.get(Doc,x.id+':'+kind)
        if not z or z.org_id!=u.org_id:raise HTTPException(404,'Arquivo não encontrado.')
        if u.role=='seller' and z.status=='approved':raise HTTPException(403,'Documento aprovado.')
        d.delete(z);meta(d,x).called=None;audit(d,u,u.org_id,'admin.remove',{'id':rid,'kind':kind});d.commit();return detail(d,x)
    @app.put('/api/sv26/admin/{rid}/signature')
    def signature(rid:str,b:Signature,c=Depends(ctx)):
        d,u,_=c;role(u,managers);x=staff_case(d,u,rid,True)
        job=d.get(ClickJob,rid)
        if b.status=='signed':
            if job and job.mode=='production':raise HTTPException(409,'Use Registrar assinatura para consultar a assinatura real pela Clicksign.')
            doc=d.get(Doc,rid+':contract')
            if not doc or doc.status!='approved':raise HTTPException(409,'Anexe e aprove o contrato assinado antes do registro manual.')
        x.signature=b.status;x.signature_ref=b.reference;meta(d,x).called=None
        contract=g['get_record'](d,u.org_id,'contracts',rid);data=json.loads(contract.body);data['status']={'pending':'Rascunho','sent':'Enviado','signed':'Assinado','cancelled':'Cancelado'}[b.status];contract.body=json.dumps(data,ensure_ascii=False);contract.updated=utc()
        audit(d,u,u.org_id,'admin.signature_manual',{'id':rid,'status':b.status});d.commit();return detail(d,x)
    @app.post('/api/sv26/admin/{rid}/call')
    def call(rid:str,c=Depends(ctx)):
        d,u,_=c;role(u,managers);x=staff_case(d,u,rid,True);m=meta(d,x)
        _,todo=pending(d,x)
        if not m.submitted or any(t!='Confirmar contato com o cliente' for t in todo):raise HTTPException(409,'Conclua a documentação, assinatura e notas fiscais antes de confirmar o contato.')
        m.called=utc();m.call_by=u.id;audit(d,u,u.org_id,'admin.customer_contact',{'id':rid});d.commit();return {'ok':True}
    @app.post('/api/sv26/admin/{rid}/release')
    def release(rid:str,c=Depends(ctx)):
        d,u,_=c;role(u,managers);x=staff_case(d,u,rid,True);m=meta(d,x);_,todo=pending(d,x)
        if not m.submitted or todo:raise HTTPException(409,'Pendências: '+('; '.join(todo) or 'Envio comercial'))
        if current_step(d,x,pending_groups(d,x)[1])!=3:raise HTTPException(409,'Avance até a confirmação final.')
        x.released=utc();x.token_hash=None;x.expires=None
        contract=g['get_record'](d,u.org_id,'contracts',rid);data=json.loads(contract.body);data['status']='Assinado';contract.body=json.dumps(data,ensure_ascii=False);contract.updated=utc()
        audit(d,u,u.org_id,'admin.release',{'id':rid});d.commit();return {'ok':True}
    @app.post('/api/sv26/admin/{rid}/reopen')
    def reopen(rid:str,c=Depends(ctx)):
        d,u,_=c;role(u,{'owner','admin','manager'});x=staff_case(d,u,rid);x.released=None;m=meta(d,x);m.called=None;m.submitted=m.submitted or utc()
        st=d.get(AdminStep,x.id)
        if st:st.step='1'
        audit(d,u,u.org_id,'admin.reopen',{'id':rid});d.commit();return {'ok':True}

    class ClickConfig(BaseModel):
        token:str=Field(default='',max_length=2000)
        template:str=Field(min_length=8,max_length=80)
        company_name:str=Field(min_length=2,max_length=160)
        company_email:str=Field(min_length=5,max_length=160)
        mode:str=Field(default='production',pattern='^production
    def click_config(d,oid):
        return {k:g['read_secret'](d,oid,'clicksign_'+k) for k in ('token','template','company_name','company_email','mode')}
    def configured(cfg):
        return all(cfg.values()) and cfg['mode']=='production'
    @app.get('/api/sv26/clicksign-config')
    def get_click_config(c=Depends(ctx)):
        d,u,_=c;role(u,managers);cfg=click_config(d,u.org_id)
        return {**{k:v for k,v in cfg.items() if k!='token'},'configured':configured(cfg),'tokenSaved':bool(cfg['token'])}
    @app.put('/api/sv26/clicksign-config')
    def set_click_config(b:ClickConfig,c=Depends(ctx)):
        d,u,_=c;role(u,{'owner','admin'})
        if not valid_email(b.company_email):raise HTTPException(422,'E-mail do representante inválido.')
        if not re.fullmatch(r'[a-zA-Z0-9-]{8,80}',b.template):raise HTTPException(422,'Chave do modelo inválida.')
        prior=click_config(d,u.org_id)
        if not b.token.strip() and prior['mode']!=b.mode:raise HTTPException(422,'Informe o token do ambiente selecionado.')
        vals=b.model_dump();vals['token']=b.token.strip() or prior['token']
        if not vals['token']:raise HTTPException(422,'Informe o token Clicksign.')
        Secret=g['SecretSetting']
        for k,val in vals.items():
            key='clicksign_'+k;row=d.scalar(select(Secret).where(Secret.org_id==u.org_id,Secret.key==key));enc=crypto().encrypt(val.encode()).decode()
            if row:row.encrypted_value=enc
            else:d.add(Secret(org_id=u.org_id,key=key,encrypted_value=enc))
        audit(d,u,u.org_id,'clicksign.configure',{});d.commit();return {'ok':True}
    class ClickTemplateLookup(BaseModel):
        token:str=Field(default='',max_length=2000)
        mode:str=Field(default='sandbox',pattern='^(sandbox|production)$')
        page:int=Field(default=1,ge=1,le=1000)
    @app.post('/api/sv26/clicksign-templates')
    def list_click_templates(b:ClickTemplateLookup,c=Depends(ctx)):
        d,u,_=c;role(u,{'owner','admin'})
        prior=click_config(d,u.org_id)
        token=b.token.strip()
        if not token:
            if prior['mode']!=b.mode:raise HTTPException(422,'Informe o token do ambiente selecionado.')
            token=prior['token']
        if not token:raise HTTPException(422,'Informe o token da API Clicksign.')
        host='https://app.clicksign.com'
        try:
            with httpx.Client(timeout=15,follow_redirects=False) as client:
                res=client.get(host+'/api/v3/templates',params={'page[number]':b.page,'page[size]':20},headers={'Authorization':token,'Accept':'application/vnd.api+json'})
                if res.status_code==401:raise HTTPException(422,'Token recusado. Confira se ele pertence ao ambiente escolhido.')
                if res.status_code==403:raise HTTPException(403,'A Clicksign não autorizou a consulta de modelos. Confira as permissões da conta.')
                if res.status_code==429:raise HTTPException(429,'Limite de consultas da Clicksign atingido. Tente novamente mais tarde.')
                res.raise_for_status()
                payload=res.json()
            rows=payload.get('data') if isinstance(payload,dict) else None
            if not isinstance(rows,list):raise ValueError('invalid response')
            templates=[]
            for row in rows:
                if not isinstance(row,dict):continue
                key=row.get('id','');attrs=row.get('attributes') or {}
                if not isinstance(key,str) or not re.fullmatch(r'[a-zA-Z0-9-]{8,80}',key) or not isinstance(attrs,dict):continue
                name=attrs.get('name')
                templates.append({'id':key,'name':str(name or 'Modelo sem nome')[:200]})
            links=payload.get('links') or {};info=payload.get('meta') or {}
            total=info.get('record_count') if isinstance(info,dict) else None
            more=bool(isinstance(links,dict) and links.get('next')) or (isinstance(total,int) and b.page*20<total)
            return {'templates':templates,'more':bool(more and b.page<1000)}
        except (httpx.HTTPError,ValueError):
            raise HTTPException(502,'Não foi possível consultar os modelos da Clicksign. Confira o ambiente e tente novamente.') from None

    def cs_request(cfg,method,path,payload=None):
        host='https://sandbox.clicksign.com' if cfg['mode']=='sandbox' else 'https://app.clicksign.com'
        try:
            with httpx.Client(timeout=20,follow_redirects=False) as client:
                r=client.request(method,host+'/api/v3'+path,headers={'Authorization':cfg['token'],'Content-Type':'application/vnd.api+json','Accept':'application/vnd.api+json'},json=payload)
                r.raise_for_status()
                return r.json() if r.content else {}
        except (httpx.HTTPError,ValueError):
            raise HTTPException(502,'Clicksign não confirmou a operação. Confira o painel da Clicksign antes de repetir.') from None
    def cs_payload(typ,attrs,relationships=None):
        return {'data':{'type':typ,'attributes':attrs,**({'relationships':relationships} if relationships else {})}}
    def cs_id(result):
        val=result.get('data',{}).get('id')
        if not isinstance(val,str) or not re.fullmatch(r'[A-Za-z0-9-]{8,80}',val):raise HTTPException(502,'Clicksign não devolveu um identificador válido.')
        return val
    def cs_path(job):
        if not job.envelope:raise HTTPException(409,'Envelope ainda não confirmado. Confira o painel Clicksign.')
        return '/envelopes/'+quote(job.envelope,safe='')
    @app.post('/api/sv26/admin/{rid}/clicksign-send')
    def send_clicksign(rid:str,c=Depends(ctx)):
        d,u,_=c;role(u,managers);x=staff_case(d,u,rid,True);m=meta(d,x)
        cfg=click_config(d,u.org_id)
        if not configured(cfg):raise HTTPException(409,'Configure o token e o modelo da Clicksign de produção em Administrativo.')
        pr=profile(d,x);ud=units(x);approved={z.kind for z in docs(d,x) if z.status=='approved'}
        if not m.submitted or pending_groups(d,x)[1][0] or not required_intake(x)<=approved or not pr.name.strip() or not cpf_valid(pr.cpf) or not pr.rg.strip() or not valid_email(pr.email) or not ud.generator.customer_code.strip() or any(not b.customer_code.strip() and (b.number.strip() or b.holder.strip() or b.address.strip() or b.utility.strip() or b.share or 'beneficiary_'+str(i+1) in {z.kind for z in docs(d,x)}) for i,b in enumerate(ud.beneficiaries)):
            raise HTTPException(409,'Confira os dados pessoais, unidades e documentos obrigatórios antes de enviar.')
        prior_job=d.get(ClickJob,rid)
        if prior_job and prior_job.mode!='sandbox':raise HTTPException(409,'Já existe um envio real iniciado. Use Registrar assinatura ou confira o painel da Clicksign.')
        if x.signature=='signed':raise HTTPException(409,'Contrato já assinado.')
        phone=re.sub(r'\D','',pr.phone or '')
        if len(phone) in (12,13) and phone.startswith('55'):phone=phone[2:]
        if not re.fullmatch(r'[1-9]\d{9,10}',phone):raise HTTPException(422,'Informe o telefone/WhatsApp do cliente com DDD nos dados cadastrais antes de enviar.')
        rec=g['serialize'](g['get_record'](d,u.org_id,'contracts',rid))
        if not rec.get('proposalId'):raise HTTPException(422,'Contrato sem proposta vinculada.')
        prop=g['serialize'](g['get_record'](d,u.org_id,'proposals',rec['proposalId']))
        if prop.get('leadId')!=x.lead_id:raise HTTPException(409,'Vínculo comercial inconsistente.')
        org=d.get(g['Org'],u.org_id)
        fields={'nome':pr.name,'cpf':pr.cpf,'rg':pr.rg,'rg_issuer':pr.rg_issuer,'rg_issue_date':pr.rg_issue_date,'email':pr.email,'telefone':pr.phone,'endereco':ud.generator.address,'unidade_geradora':ud.generator.number,'codigo_cliente_geradora':ud.generator.customer_code,'codigos_clientes_beneficiarias':'; '.join(b.customer_code for b in ud.beneficiaries if b.customer_code.strip()),'beneficiarias':'; '.join(b.number+' / '+b.holder for b in ud.beneficiaries if b.number.strip()),'valor':('%.2f'%float(rec.get('value') or 0)).replace('.',','),'condicoes_pagamento':prop.get('paymentTerms') or '', 'potencia_kwp':str(prop.get('kwp') or ''),'empresa':org.name,'proposta':rec['proposalId']}
        if prior_job:
            from sqlalchemy import update
            changed=d.execute(update(ClickJob).where(ClickJob.id==rid,ClickJob.org_id==u.org_id,ClickJob.mode=='sandbox').values(mode='production',phase='creating',envelope=None,document=None))
            if changed.rowcount!=1:d.rollback();raise HTTPException(409,'Envio real já iniciado.')
            audit(d,u,u.org_id,'clicksign.sandbox_replaced',{'id':rid})
            job=prior_job
        else:
            job=ClickJob(id=rid,org_id=u.org_id,mode='production',phase='creating');d.add(job)
        try:d.commit()
        except IntegrityError:d.rollback();raise HTTPException(409,'Envio já iniciado.') from None
        try:
            job.envelope=cs_id(cs_request(cfg,'POST','/envelopes',cs_payload('envelopes',{'name':'Contrato SolarViewer '+rid,'auto_close':True})));d.commit()
            path=cs_path(job)
            job.document=cs_id(cs_request(cfg,'POST',path+'/documents',cs_payload('documents',{'filename':'Contrato.docx','template':{'key':cfg['template'],'data':fields}})));d.commit()
            for attrs,auth in [({'name':pr.name,'email':pr.email,'phone_number':phone,'documentation':re.sub(r'\D','',pr.cpf),'communicate_events':{'signature_request':'whatsapp','signature_reminder':'none','document_signed':'whatsapp'}},'whatsapp'),({'name':cfg['company_name'],'email':cfg['company_email'],'communicate_events':{'signature_request':'email','signature_reminder':'email','document_signed':'email'}},'email')]:
                signer=cs_id(cs_request(cfg,'POST',path+'/signers',cs_payload('signers',attrs)))
                rel={'document':{'data':{'type':'documents','id':job.document}},'signer':{'data':{'type':'signers','id':signer}}}
                cs_request(cfg,'POST',path+'/requirements',cs_payload('requirements',{'action':'agree','role':'sign'},rel))
                cs_request(cfg,'POST',path+'/requirements',cs_payload('requirements',{'action':'provide_evidence','auth':auth},rel))
            cs_request(cfg,'PATCH',path,{'data':{'id':job.envelope,'type':'envelopes','attributes':{'status':'running'}}})
            job.phase='active';d.commit()
            cs_request(cfg,'POST',path+'/notifications',cs_payload('notifications',{}))
            job.phase='sent'
            if job.mode=='production':x.signature='sent';x.signature_ref=job.envelope
            audit(d,u,u.org_id,'clicksign.sent',{'id':rid,'mode':job.mode});d.commit()
            return {'ok':True,'mode':job.mode}
        except HTTPException:
            if job.phase!='active':job.phase='check'
            d.commit();raise
    @app.get('/api/sv26/admin/{rid}/clicksign-status')
    def clicksign_status(rid:str,c=Depends(ctx)):
        d,u,_=c;role(u,managers);x=staff_case(d,u,rid);job=d.get(ClickJob,rid)
        live_job=job if job and job.mode=='production' else None
        return {'phase':live_job.phase if live_job else '', 'mode':'production', 'configured':configured(click_config(d,u.org_id)), 'legacyTest':bool(job and job.mode=='sandbox')}
    @app.post('/api/sv26/admin/{rid}/clicksign-sync')
    def sync_clicksign(rid:str,c=Depends(ctx)):
        d,u,_=c;role(u,managers);x=staff_case(d,u,rid,True);job=d.get(ClickJob,rid);cfg=click_config(d,u.org_id)
        if not job or not job.document or job.phase not in ('active','sent','signed','test_signed'):raise HTTPException(409,'Nenhum envio confirmado para sincronizar.')
        if cfg['mode']!=job.mode or not configured(cfg):raise HTTPException(409,'Confira a configuração e ambiente da Clicksign.')
        result=cs_request(cfg,'GET',cs_path(job)+'/documents/'+quote(job.document,safe='')).get('data',{})
        status=result.get('attributes',{}).get('status')
        signed_url=result.get('links',{}).get('files',{}).get('signed')
        if status=='canceled':
            job.phase='canceled'
            if job.mode=='production':x.signature='cancelled'
            d.commit();return {'status':'Cancelado'}
        if status!='closed' or not signed_url:return {'status':'Aguardando documento assinado'}
        if job.mode=='sandbox':
            job.phase='test_signed';d.commit();return {'status':'Teste concluído; nenhum contrato real foi alterado'}
        old=d.get(Doc,rid+':contract')
        if job.phase!='signed' or not old:
            url=urlparse(signed_url);host=url.hostname or ''
            if url.scheme!='https' or url.username or url.password or url.port not in (None,443) or not (host.endswith('.amazonaws.com') or host.endswith('.clicksign.com')):raise HTTPException(502,'Endereço de download não reconhecido. Anexe o PDF manualmente.')
            try:
                with httpx.Client(timeout=20,follow_redirects=False) as client,client.stream('GET',signed_url) as response:
                    response.raise_for_status();raw=bytearray()
                    for chunk in response.iter_bytes():
                        raw.extend(chunk)
                        if len(raw)>5*1024*1024:raise HTTPException(413,'Contrato assinado acima de 5 MB; anexe manualmente.')
            except httpx.HTTPError:raise HTTPException(502,'Não foi possível baixar o PDF assinado.') from None
            if not raw.startswith(b'%PDF-'):raise HTTPException(502,'Documento assinado não retornou PDF.')
            if old:
                old.data=crypto().encrypt(bytes(raw));old.mime='application/pdf';old.status='pending';old.created=utc()
            else:d.add(Doc(id=rid+':contract',org_id=u.org_id,case_id=rid,kind='contract',mime='application/pdf',data=crypto().encrypt(bytes(raw)),status='pending',created=utc()))
            meta(d,x).called=None
        job.phase='signed';x.signature='signed';x.signature_ref=job.envelope
        audit(d,u,u.org_id,'clicksign.signed_sync',{'id':rid});d.commit();return {'status':'Assinado — conferir documento'}
)
    def click_config(d,oid):
        return {k:g['read_secret'](d,oid,'clicksign_'+k) for k in ('token','template','company_name','company_email','mode')}
    def configured(cfg):
        return all(cfg.values()) and cfg['mode'] in ('sandbox','production')
    @app.get('/api/sv26/clicksign-config')
    def get_click_config(c=Depends(ctx)):
        d,u,_=c;role(u,managers);cfg=click_config(d,u.org_id)
        return {**{k:v for k,v in cfg.items() if k!='token'},'configured':configured(cfg),'tokenSaved':bool(cfg['token'])}
    @app.put('/api/sv26/clicksign-config')
    def set_click_config(b:ClickConfig,c=Depends(ctx)):
        d,u,_=c;role(u,{'owner','admin'})
        if not valid_email(b.company_email):raise HTTPException(422,'E-mail do representante inválido.')
        if not re.fullmatch(r'[a-zA-Z0-9-]{8,80}',b.template):raise HTTPException(422,'Chave do modelo inválida.')
        prior=click_config(d,u.org_id)
        if not b.token.strip() and prior['mode']!=b.mode:raise HTTPException(422,'Informe o token do ambiente selecionado.')
        vals=b.model_dump();vals['token']=b.token.strip() or prior['token']
        if not vals['token']:raise HTTPException(422,'Informe o token Clicksign.')
        Secret=g['SecretSetting']
        for k,val in vals.items():
            key='clicksign_'+k;row=d.scalar(select(Secret).where(Secret.org_id==u.org_id,Secret.key==key));enc=crypto().encrypt(val.encode()).decode()
            if row:row.encrypted_value=enc
            else:d.add(Secret(org_id=u.org_id,key=key,encrypted_value=enc))
        audit(d,u,u.org_id,'clicksign.configure',{});d.commit();return {'ok':True}
    class ClickTemplateLookup(BaseModel):
        token:str=Field(default='',max_length=2000)
        mode:str=Field(default='production',pattern='^production
        page:int=Field(default=1,ge=1,le=1000)
    @app.post('/api/sv26/clicksign-templates')
    def list_click_templates(b:ClickTemplateLookup,c=Depends(ctx)):
        d,u,_=c;role(u,{'owner','admin'})
        prior=click_config(d,u.org_id)
        token=b.token.strip()
        if not token:
            if prior['mode']!=b.mode:raise HTTPException(422,'Informe o token do ambiente selecionado.')
            token=prior['token']
        if not token:raise HTTPException(422,'Informe o token da API Clicksign.')
        host='https://sandbox.clicksign.com' if b.mode=='sandbox' else 'https://app.clicksign.com'
        try:
            with httpx.Client(timeout=15,follow_redirects=False) as client:
                res=client.get(host+'/api/v3/templates',params={'page[number]':b.page,'page[size]':20},headers={'Authorization':token,'Accept':'application/vnd.api+json'})
                if res.status_code==401:raise HTTPException(422,'Token recusado. Confira se ele pertence ao ambiente escolhido.')
                if res.status_code==403:raise HTTPException(403,'A Clicksign não autorizou a consulta de modelos. Confira as permissões da conta.')
                if res.status_code==429:raise HTTPException(429,'Limite de consultas da Clicksign atingido. Tente novamente mais tarde.')
                res.raise_for_status()
                payload=res.json()
            rows=payload.get('data') if isinstance(payload,dict) else None
            if not isinstance(rows,list):raise ValueError('invalid response')
            templates=[]
            for row in rows:
                if not isinstance(row,dict):continue
                key=row.get('id','');attrs=row.get('attributes') or {}
                if not isinstance(key,str) or not re.fullmatch(r'[a-zA-Z0-9-]{8,80}',key) or not isinstance(attrs,dict):continue
                name=attrs.get('name')
                templates.append({'id':key,'name':str(name or 'Modelo sem nome')[:200]})
            links=payload.get('links') or {};info=payload.get('meta') or {}
            total=info.get('record_count') if isinstance(info,dict) else None
            more=bool(isinstance(links,dict) and links.get('next')) or (isinstance(total,int) and b.page*20<total)
            return {'templates':templates,'more':bool(more and b.page<1000)}
        except (httpx.HTTPError,ValueError):
            raise HTTPException(502,'Não foi possível consultar os modelos da Clicksign. Confira o ambiente e tente novamente.') from None

    def cs_request(cfg,method,path,payload=None):
        host='https://sandbox.clicksign.com' if cfg['mode']=='sandbox' else 'https://app.clicksign.com'
        try:
            with httpx.Client(timeout=20,follow_redirects=False) as client:
                r=client.request(method,host+'/api/v3'+path,headers={'Authorization':cfg['token'],'Content-Type':'application/vnd.api+json','Accept':'application/vnd.api+json'},json=payload)
                r.raise_for_status()
                return r.json() if r.content else {}
        except (httpx.HTTPError,ValueError):
            raise HTTPException(502,'Clicksign não confirmou a operação. Confira o painel da Clicksign antes de repetir.') from None
    def cs_payload(typ,attrs,relationships=None):
        return {'data':{'type':typ,'attributes':attrs,**({'relationships':relationships} if relationships else {})}}
    def cs_id(result):
        val=result.get('data',{}).get('id')
        if not isinstance(val,str) or not re.fullmatch(r'[A-Za-z0-9-]{8,80}',val):raise HTTPException(502,'Clicksign não devolveu um identificador válido.')
        return val
    def cs_path(job):
        if not job.envelope:raise HTTPException(409,'Envelope ainda não confirmado. Confira o painel Clicksign.')
        return '/envelopes/'+quote(job.envelope,safe='')
    @app.post('/api/sv26/admin/{rid}/clicksign-send')
    def send_clicksign(rid:str,c=Depends(ctx)):
        d,u,_=c;role(u,managers);x=staff_case(d,u,rid,True);m=meta(d,x)
        cfg=click_config(d,u.org_id)
        if not configured(cfg):raise HTTPException(409,'Configure a Clicksign e o modelo de contrato em Administrativo.')
        pr=profile(d,x);ud=units(x);approved={z.kind for z in docs(d,x) if z.status=='approved'}
        if not m.submitted or pending_groups(d,x)[1][0] or not required_intake(x)<=approved or not pr.name.strip() or not cpf_valid(pr.cpf) or not pr.rg.strip() or not valid_email(pr.email) or not ud.generator.customer_code.strip() or any(not b.customer_code.strip() and (b.number.strip() or b.holder.strip() or b.address.strip() or b.utility.strip() or b.share or 'beneficiary_'+str(i+1) in {z.kind for z in docs(d,x)}) for i,b in enumerate(ud.beneficiaries)):
            raise HTTPException(409,'Confira os dados pessoais, unidades e documentos obrigatórios antes de enviar.')
        if d.get(ClickJob,rid):raise HTTPException(409,'Já existe um envio iniciado. Use sincronizar ou confira o painel da Clicksign.')
        if x.signature=='signed':raise HTTPException(409,'Contrato já assinado.')
        rec=g['serialize'](g['get_record'](d,u.org_id,'contracts',rid))
        if not rec.get('proposalId'):raise HTTPException(422,'Contrato sem proposta vinculada.')
        prop=g['serialize'](g['get_record'](d,u.org_id,'proposals',rec['proposalId']))
        if prop.get('leadId')!=x.lead_id:raise HTTPException(409,'Vínculo comercial inconsistente.')
        org=d.get(g['Org'],u.org_id)
        fields={'nome':pr.name,'cpf':pr.cpf,'rg':pr.rg,'rg_issuer':pr.rg_issuer,'rg_issue_date':pr.rg_issue_date,'email':pr.email,'telefone':pr.phone,'endereco':ud.generator.address,'unidade_geradora':ud.generator.number,'codigo_cliente_geradora':ud.generator.customer_code,'codigos_clientes_beneficiarias':'; '.join(b.customer_code for b in ud.beneficiaries if b.customer_code.strip()),'beneficiarias':'; '.join(b.number+' / '+b.holder for b in ud.beneficiaries if b.number.strip()),'valor':('%.2f'%float(rec.get('value') or 0)).replace('.',','),'condicoes_pagamento':prop.get('paymentTerms') or '', 'potencia_kwp':str(prop.get('kwp') or ''),'empresa':org.name,'proposta':rec['proposalId']}
        job=ClickJob(id=rid,org_id=u.org_id,mode=cfg['mode'],phase='creating');d.add(job)
        try:d.commit()
        except IntegrityError:d.rollback();raise HTTPException(409,'Envio já iniciado.') from None
        try:
            job.envelope=cs_id(cs_request(cfg,'POST','/envelopes',cs_payload('envelopes',{'name':'Contrato SolarViewer '+rid,'auto_close':True})));d.commit()
            path=cs_path(job)
            job.document=cs_id(cs_request(cfg,'POST',path+'/documents',cs_payload('documents',{'filename':'Contrato.docx','template':{'key':cfg['template'],'data':fields}})));d.commit()
            for name,email in [(pr.name,pr.email),(cfg['company_name'],cfg['company_email'])]:
                signer=cs_id(cs_request(cfg,'POST',path+'/signers',cs_payload('signers',{'name':name,'email':email})))
                rel={'document':{'data':{'type':'documents','id':job.document}},'signer':{'data':{'type':'signers','id':signer}}}
                cs_request(cfg,'POST',path+'/requirements',cs_payload('requirements',{'action':'agree','role':'sign'},rel))
                cs_request(cfg,'POST',path+'/requirements',cs_payload('requirements',{'action':'provide_evidence','auth':'email'},rel))
            cs_request(cfg,'PATCH',path,{'data':{'id':job.envelope,'type':'envelopes','attributes':{'status':'running'}}})
            job.phase='active';d.commit()
            cs_request(cfg,'POST',path+'/notifications',cs_payload('notifications',{}))
            job.phase='sent'
            if job.mode=='production':x.signature='sent';x.signature_ref=job.envelope
            audit(d,u,u.org_id,'clicksign.sent',{'id':rid,'mode':job.mode});d.commit()
            return {'ok':True,'mode':job.mode}
        except HTTPException:
            if job.phase!='active':job.phase='check'
            d.commit();raise
    @app.get('/api/sv26/admin/{rid}/clicksign-status')
    def clicksign_status(rid:str,c=Depends(ctx)):
        d,u,_=c;role(u,managers);x=staff_case(d,u,rid);job=d.get(ClickJob,rid)
        return {'phase':job.phase if job else '', 'mode':job.mode if job else '', 'configured':configured(click_config(d,u.org_id))}
    @app.post('/api/sv26/admin/{rid}/clicksign-sync')
    def sync_clicksign(rid:str,c=Depends(ctx)):
        d,u,_=c;role(u,managers);x=staff_case(d,u,rid,True);job=d.get(ClickJob,rid);cfg=click_config(d,u.org_id)
        if not job or not job.document or job.phase not in ('active','sent','signed','test_signed'):raise HTTPException(409,'Nenhum envio confirmado para sincronizar.')
        if cfg['mode']!=job.mode or not configured(cfg):raise HTTPException(409,'Confira a configuração e ambiente da Clicksign.')
        result=cs_request(cfg,'GET',cs_path(job)+'/documents/'+quote(job.document,safe='')).get('data',{})
        status=result.get('attributes',{}).get('status')
        signed_url=result.get('links',{}).get('files',{}).get('signed')
        if status=='canceled':
            job.phase='canceled'
            if job.mode=='production':x.signature='cancelled'
            d.commit();return {'status':'Cancelado'}
        if status!='closed' or not signed_url:return {'status':'Aguardando documento assinado'}
        if job.mode=='sandbox':
            job.phase='test_signed';d.commit();return {'status':'Teste concluído; nenhum contrato real foi alterado'}
        old=d.get(Doc,rid+':contract')
        if not old:
            url=urlparse(signed_url);host=url.hostname or ''
            if url.scheme!='https' or url.username or url.password or url.port not in (None,443) or not (host.endswith('.amazonaws.com') or host.endswith('.clicksign.com')):raise HTTPException(502,'Endereço de download não reconhecido. Anexe o PDF manualmente.')
            try:
                with httpx.Client(timeout=20,follow_redirects=False) as client,client.stream('GET',signed_url) as response:
                    response.raise_for_status();raw=bytearray()
                    for chunk in response.iter_bytes():
                        raw.extend(chunk)
                        if len(raw)>5*1024*1024:raise HTTPException(413,'Contrato assinado acima de 5 MB; anexe manualmente.')
            except httpx.HTTPError:raise HTTPException(502,'Não foi possível baixar o PDF assinado.') from None
            if not raw.startswith(b'%PDF-'):raise HTTPException(502,'Documento assinado não retornou PDF.')
            d.add(Doc(id=rid+':contract',org_id=u.org_id,case_id=rid,kind='contract',mime='application/pdf',data=crypto().encrypt(bytes(raw)),status='pending',created=utc()))
        job.phase='signed';x.signature='signed';x.signature_ref=job.envelope
        audit(d,u,u.org_id,'clicksign.signed_sync',{'id':rid});d.commit();return {'status':'Assinado — conferir documento'}
)
        page:int=Field(default=1,ge=1,le=1000)
    @app.post('/api/sv26/clicksign-templates')
    def list_click_templates(b:ClickTemplateLookup,c=Depends(ctx)):
        d,u,_=c;role(u,{'owner','admin'})
        prior=click_config(d,u.org_id)
        token=b.token.strip()
        if not token:
            if prior['mode']!=b.mode:raise HTTPException(422,'Informe o token do ambiente selecionado.')
            token=prior['token']
        if not token:raise HTTPException(422,'Informe o token da API Clicksign.')
        host='https://sandbox.clicksign.com' if b.mode=='sandbox' else 'https://app.clicksign.com'
        try:
            with httpx.Client(timeout=15,follow_redirects=False) as client:
                res=client.get(host+'/api/v3/templates',params={'page[number]':b.page,'page[size]':20},headers={'Authorization':token,'Accept':'application/vnd.api+json'})
                if res.status_code==401:raise HTTPException(422,'Token recusado. Confira se ele pertence ao ambiente escolhido.')
                if res.status_code==403:raise HTTPException(403,'A Clicksign não autorizou a consulta de modelos. Confira as permissões da conta.')
                if res.status_code==429:raise HTTPException(429,'Limite de consultas da Clicksign atingido. Tente novamente mais tarde.')
                res.raise_for_status()
                payload=res.json()
            rows=payload.get('data') if isinstance(payload,dict) else None
            if not isinstance(rows,list):raise ValueError('invalid response')
            templates=[]
            for row in rows:
                if not isinstance(row,dict):continue
                key=row.get('id','');attrs=row.get('attributes') or {}
                if not isinstance(key,str) or not re.fullmatch(r'[a-zA-Z0-9-]{8,80}',key) or not isinstance(attrs,dict):continue
                name=attrs.get('name')
                templates.append({'id':key,'name':str(name or 'Modelo sem nome')[:200]})
            links=payload.get('links') or {};info=payload.get('meta') or {}
            total=info.get('record_count') if isinstance(info,dict) else None
            more=bool(isinstance(links,dict) and links.get('next')) or (isinstance(total,int) and b.page*20<total)
            return {'templates':templates,'more':bool(more and b.page<1000)}
        except (httpx.HTTPError,ValueError):
            raise HTTPException(502,'Não foi possível consultar os modelos da Clicksign. Confira o ambiente e tente novamente.') from None

    def cs_request(cfg,method,path,payload=None):
        host='https://sandbox.clicksign.com' if cfg['mode']=='sandbox' else 'https://app.clicksign.com'
        try:
            with httpx.Client(timeout=20,follow_redirects=False) as client:
                r=client.request(method,host+'/api/v3'+path,headers={'Authorization':cfg['token'],'Content-Type':'application/vnd.api+json','Accept':'application/vnd.api+json'},json=payload)
                r.raise_for_status()
                return r.json() if r.content else {}
        except (httpx.HTTPError,ValueError):
            raise HTTPException(502,'Clicksign não confirmou a operação. Confira o painel da Clicksign antes de repetir.') from None
    def cs_payload(typ,attrs,relationships=None):
        return {'data':{'type':typ,'attributes':attrs,**({'relationships':relationships} if relationships else {})}}
    def cs_id(result):
        val=result.get('data',{}).get('id')
        if not isinstance(val,str) or not re.fullmatch(r'[A-Za-z0-9-]{8,80}',val):raise HTTPException(502,'Clicksign não devolveu um identificador válido.')
        return val
    def cs_path(job):
        if not job.envelope:raise HTTPException(409,'Envelope ainda não confirmado. Confira o painel Clicksign.')
        return '/envelopes/'+quote(job.envelope,safe='')
    @app.post('/api/sv26/admin/{rid}/clicksign-send')
    def send_clicksign(rid:str,c=Depends(ctx)):
        d,u,_=c;role(u,managers);x=staff_case(d,u,rid,True);m=meta(d,x)
        cfg=click_config(d,u.org_id)
        if not configured(cfg):raise HTTPException(409,'Configure a Clicksign e o modelo de contrato em Administrativo.')
        pr=profile(d,x);ud=units(x);approved={z.kind for z in docs(d,x) if z.status=='approved'}
        if not m.submitted or pending_groups(d,x)[1][0] or not required_intake(x)<=approved or not pr.name.strip() or not cpf_valid(pr.cpf) or not pr.rg.strip() or not valid_email(pr.email) or not ud.generator.customer_code.strip() or any(not b.customer_code.strip() and (b.number.strip() or b.holder.strip() or b.address.strip() or b.utility.strip() or b.share or 'beneficiary_'+str(i+1) in {z.kind for z in docs(d,x)}) for i,b in enumerate(ud.beneficiaries)):
            raise HTTPException(409,'Confira os dados pessoais, unidades e documentos obrigatórios antes de enviar.')
        if d.get(ClickJob,rid):raise HTTPException(409,'Já existe um envio iniciado. Use sincronizar ou confira o painel da Clicksign.')
        if x.signature=='signed':raise HTTPException(409,'Contrato já assinado.')
        rec=g['serialize'](g['get_record'](d,u.org_id,'contracts',rid))
        if not rec.get('proposalId'):raise HTTPException(422,'Contrato sem proposta vinculada.')
        prop=g['serialize'](g['get_record'](d,u.org_id,'proposals',rec['proposalId']))
        if prop.get('leadId')!=x.lead_id:raise HTTPException(409,'Vínculo comercial inconsistente.')
        org=d.get(g['Org'],u.org_id)
        fields={'nome':pr.name,'cpf':pr.cpf,'rg':pr.rg,'rg_issuer':pr.rg_issuer,'rg_issue_date':pr.rg_issue_date,'email':pr.email,'telefone':pr.phone,'endereco':ud.generator.address,'unidade_geradora':ud.generator.number,'codigo_cliente_geradora':ud.generator.customer_code,'codigos_clientes_beneficiarias':'; '.join(b.customer_code for b in ud.beneficiaries if b.customer_code.strip()),'beneficiarias':'; '.join(b.number+' / '+b.holder for b in ud.beneficiaries if b.number.strip()),'valor':('%.2f'%float(rec.get('value') or 0)).replace('.',','),'condicoes_pagamento':prop.get('paymentTerms') or '', 'potencia_kwp':str(prop.get('kwp') or ''),'empresa':org.name,'proposta':rec['proposalId']}
        job=ClickJob(id=rid,org_id=u.org_id,mode=cfg['mode'],phase='creating');d.add(job)
        try:d.commit()
        except IntegrityError:d.rollback();raise HTTPException(409,'Envio já iniciado.') from None
        try:
            job.envelope=cs_id(cs_request(cfg,'POST','/envelopes',cs_payload('envelopes',{'name':'Contrato SolarViewer '+rid,'auto_close':True})));d.commit()
            path=cs_path(job)
            job.document=cs_id(cs_request(cfg,'POST',path+'/documents',cs_payload('documents',{'filename':'Contrato.docx','template':{'key':cfg['template'],'data':fields}})));d.commit()
            for name,email in [(pr.name,pr.email),(cfg['company_name'],cfg['company_email'])]:
                signer=cs_id(cs_request(cfg,'POST',path+'/signers',cs_payload('signers',{'name':name,'email':email})))
                rel={'document':{'data':{'type':'documents','id':job.document}},'signer':{'data':{'type':'signers','id':signer}}}
                cs_request(cfg,'POST',path+'/requirements',cs_payload('requirements',{'action':'agree','role':'sign'},rel))
                cs_request(cfg,'POST',path+'/requirements',cs_payload('requirements',{'action':'provide_evidence','auth':'email'},rel))
            cs_request(cfg,'PATCH',path,{'data':{'id':job.envelope,'type':'envelopes','attributes':{'status':'running'}}})
            job.phase='active';d.commit()
            cs_request(cfg,'POST',path+'/notifications',cs_payload('notifications',{}))
            job.phase='sent'
            if job.mode=='production':x.signature='sent';x.signature_ref=job.envelope
            audit(d,u,u.org_id,'clicksign.sent',{'id':rid,'mode':job.mode});d.commit()
            return {'ok':True,'mode':job.mode}
        except HTTPException:
            if job.phase!='active':job.phase='check'
            d.commit();raise
    @app.get('/api/sv26/admin/{rid}/clicksign-status')
    def clicksign_status(rid:str,c=Depends(ctx)):
        d,u,_=c;role(u,managers);x=staff_case(d,u,rid);job=d.get(ClickJob,rid)
        return {'phase':job.phase if job else '', 'mode':job.mode if job else '', 'configured':configured(click_config(d,u.org_id))}
    @app.post('/api/sv26/admin/{rid}/clicksign-sync')
    def sync_clicksign(rid:str,c=Depends(ctx)):
        d,u,_=c;role(u,managers);x=staff_case(d,u,rid,True);job=d.get(ClickJob,rid);cfg=click_config(d,u.org_id)
        if not job or not job.document or job.phase not in ('active','sent','signed','test_signed'):raise HTTPException(409,'Nenhum envio confirmado para sincronizar.')
        if cfg['mode']!=job.mode or not configured(cfg):raise HTTPException(409,'Confira a configuração e ambiente da Clicksign.')
        result=cs_request(cfg,'GET',cs_path(job)+'/documents/'+quote(job.document,safe='')).get('data',{})
        status=result.get('attributes',{}).get('status')
        signed_url=result.get('links',{}).get('files',{}).get('signed')
        if status=='canceled':
            job.phase='canceled'
            if job.mode=='production':x.signature='cancelled'
            d.commit();return {'status':'Cancelado'}
        if status!='closed' or not signed_url:return {'status':'Aguardando documento assinado'}
        if job.mode=='sandbox':
            job.phase='test_signed';d.commit();return {'status':'Teste concluído; nenhum contrato real foi alterado'}
        old=d.get(Doc,rid+':contract')
        if not old:
            url=urlparse(signed_url);host=url.hostname or ''
            if url.scheme!='https' or url.username or url.password or url.port not in (None,443) or not (host.endswith('.amazonaws.com') or host.endswith('.clicksign.com')):raise HTTPException(502,'Endereço de download não reconhecido. Anexe o PDF manualmente.')
            try:
                with httpx.Client(timeout=20,follow_redirects=False) as client,client.stream('GET',signed_url) as response:
                    response.raise_for_status();raw=bytearray()
                    for chunk in response.iter_bytes():
                        raw.extend(chunk)
                        if len(raw)>5*1024*1024:raise HTTPException(413,'Contrato assinado acima de 5 MB; anexe manualmente.')
            except httpx.HTTPError:raise HTTPException(502,'Não foi possível baixar o PDF assinado.') from None
            if not raw.startswith(b'%PDF-'):raise HTTPException(502,'Documento assinado não retornou PDF.')
            d.add(Doc(id=rid+':contract',org_id=u.org_id,case_id=rid,kind='contract',mime='application/pdf',data=crypto().encrypt(bytes(raw)),status='pending',created=utc()))
        job.phase='signed';x.signature='signed';x.signature_ref=job.envelope
        audit(d,u,u.org_id,'clicksign.signed_sync',{'id':rid});d.commit();return {'status':'Assinado — conferir documento'}
