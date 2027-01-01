"""Private project documentation: company-scoped staff access and expiring upload links."""
import hashlib, json, secrets, io, warnings, re, subprocess, sys, tempfile, unicodedata, base64, logging
import httpx
from contract_docx_v287 import TemplateError, template_keys, make_pdf
from contract_pdf_v290 import pdf_template_keys, fill_pdf
from urllib.parse import urlparse, quote
from pathlib import Path
from datetime import timedelta, date
from fastapi import Depends, HTTPException, Request, UploadFile, File, Form
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy import Column, String, DateTime, Text, LargeBinary, select, func, update, delete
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
class CustomerAddress(BaseModel):
    address:str=Field(default='',max_length=300)
    cep:str=Field(default='',max_length=12)
    city:str=Field(default='',max_length=120)
    state:str=Field(default='',max_length=2)
UFS=set('AC AL AP AM BA CE DF ES GO MA MT MS MG PA PB PR PE PI RJ RN RS RO RR SC SP SE TO'.split())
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
    class FlowJob(Base):
        __tablename__='sv282_clickflow_jobs'
        id=Column(String,primary_key=True);org_id=Column(String,index=True,nullable=False)
        flow=Column(String,nullable=False);execution=Column(String,nullable=True);phase=Column(String,nullable=False,default='creating')
    class ContractTemplate(Base):
        __tablename__='sv287_contract_templates'
        org_id=Column(String,primary_key=True);name=Column(String,nullable=False);data=Column(LargeBinary,nullable=False);variables=Column(Text,nullable=False)
    class PowerTemplate(Base):
        __tablename__='sv433_power_templates'
        org_id=Column(String,primary_key=True)
        name=Column(String,nullable=False);data=Column(LargeBinary,nullable=False);variables=Column(Text,nullable=False)
    class PowerAttorney(Base):
        __tablename__='sv434_power_attorneys'
        id=Column(String,primary_key=True);org_id=Column(String,nullable=False);body=Column(LargeBinary,nullable=False)
    class PowerDocument(Base):
        __tablename__='sv433_power_documents'
        id=Column(String,primary_key=True);org_id=Column(String,nullable=False,index=True);lead_id=Column(String,nullable=True,index=True)
        body=Column(LargeBinary,nullable=False);pdf=Column(LargeBinary,nullable=False);signed_pdf=Column(LargeBinary,nullable=True)
        status=Column(String,nullable=False,index=True,default='draft');envelope=Column(String,nullable=True);document=Column(String,nullable=True)
        created=Column(DateTime,nullable=False);updated=Column(DateTime,nullable=False)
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
    def ops_released(d,oid,rid):
        x=d.get(Case,rid)
        return bool(x and x.org_id==oid and x.released)
    g['sv_ops_admin_released']=ops_released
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
        contract=d.get(R,x.id)
        pid=json.loads(contract.body).get('proposalId') if contract and contract.org_id==x.org_id else None
        name=lead.get('name') or ''
        prior=g.get('sv432_contract_prefill',lambda *args:{})(d,x.org_id,pid,name) if pid else {}
        return Profile(name=name,email=lead.get('email') or '',phone=lead.get('phone') or '',cpf=prior.get('cpf',''))
    def customer_address(d,x,ud=None):
        # Endereço que vai para o contrato: conta de energia, depois cadastro do cliente.
        lead=d.get(R,x.lead_id);ld=json.loads(lead.body) if lead and lead.org_id==x.org_id else {}
        text=lambda k:str(ld.get(k) or '').strip()
        street=', '.join(v for v in (text('street'),text('addressNumber'),text('addressComplement'),text('district')) if v) if text('street') else ''
        return {'address':(ud or units(x)).generator.address.strip() or text('address') or street,'cep':text('cep'),'city':text('city'),'state':text('state').upper()}
    def address_missing(d,x,ud):
        # Contrato já enviado ou assinado não volta de etapa por causa do endereço.
        if x.signature=='signed' or x.released:return []
        job=d.get(ClickJob,x.id)
        if job and job.mode!='sandbox' and job.phase in ('active','sent','signed'):return []
        a=customer_address(d,x,ud)
        return [label for ok,label in [(a['address'],'Endereço do cliente'),(len(re.sub(r'\D','',a['cep']))==8,'CEP do cliente'),(a['city'] and a['state'] in UFS,'Cidade e estado do cliente')] if not ok]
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
        first.extend(address_missing(d,x,u))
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
        return {'id':x.id,'name':contract.get('name','Contrato'),'value':contract.get('value',0),'proposalId':contract.get('proposalId',''),'profile':pr.model_dump(),'units':units(x).model_dump(),'address':customer_address(d,x),'signature':x.signature,'signatureRef':x.signature_ref,'released':bool(x.released),'legacyCompleted':bool(x.released and not m.called),'submitted':bool(m.submitted),'called':bool(m.called),'intakeMissing':intake,'pending':todo,'step':current_step(d,x,groups),'stepPending':groups,'checklist':[{'kind':k,'name':n,'status':next((z.status for z in rows if z.kind==k),'missing'),'required':k in required_admin(x)} for k,n in names.items()]}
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
        out={};visible=g['sv351_visible_lead_ids'](d,oid)
        for x in d.scalars(select(Case).outerjoin(Workflow,Workflow.id==Case.id).where(Case.org_id==oid,Case.lead_id.in_(visible),Case.released.is_(None),Workflow.submitted.is_(None))):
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
        # The company owner oversees both queues. Other users receive only
        # their own commercial intake or the documentation department queue.
        for contract,x,m in d.execute(select(R,Case,Workflow).join(Case,Case.id==R.id).outerjoin(Workflow,Workflow.id==Case.id).where(R.org_id==u.org_id,R.kind=='contracts',Case.org_id==u.org_id,Case.released.is_(None)).order_by(R.updated.desc())):
            submitted=bool(m and m.submitted)
            if u.role=='owner':
                pass
            elif u.role=='administrative':
                if not submitted:continue
            else:
                if submitted:continue
                lead=d.scalar(select(R).where(R.org_id==u.org_id,R.kind=='leads',R.id==x.lead_id))
                if not lead:continue
                ld=json.loads(lead.body)
                if ld.get('ownerUserId'):
                    if ld['ownerUserId']!=u.id:continue
                else:
                    if ld.get('owner')!=u.name:continue
                    if d.scalar(select(g['User'].id).where(g['User'].org_id==u.org_id,g['User'].name==u.name,g['User'].id!=u.id).limit(1)):continue
            intake,groups=pending_groups(d,x)
            body=json.loads(contract.body);name=body.get('name','Contrato')
            if not submitted:out.append({'id':'intake-'+x.id,'route':'pipeline','name':name,'message':'Enviar documentação da venda'+(': '+', '.join(intake) if intake else '')})
            else:
                todo=[t for group in groups for t in group]
                if todo:out.append({'id':'admin-'+x.id,'route':'adminops','name':name,'message':'; '.join(todo)})
        d.commit();return out
    g['sv354_admin_notices']=notifications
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
    @app.put('/api/sv26/admin/{rid}/address')
    def save_address(rid:str,b:CustomerAddress,c=Depends(ctx)):
        d,u,_=c;role(u,managers);x=staff_case(d,u,rid,True)
        new={k:' '.join(v.split()) for k,v in b.model_dump().items()};new['state']=new['state'].upper()
        digits=re.sub(r'\D','',new['cep'])
        if new['cep'] and len(digits)!=8:raise HTTPException(422,'Informe um CEP com 8 dígitos.')
        if digits:new['cep']=digits[:5]+'-'+digits[5:]
        if new['state'] and new['state'] not in UFS:raise HTTPException(422,'Informe a sigla do estado, por exemplo PE.')
        ud=units(x)
        if customer_address(d,x,ud)!=new:
            lead=g['get_record'](d,u.org_id,'leads',x.lead_id)
            lead.body=json.dumps({**json.loads(lead.body),**new},ensure_ascii=False);lead.updated=utc()
            if ud.generator.address.strip():
                ud.generator.address=new['address'];x.units=crypto().encrypt(ud.model_dump_json().encode())
            meta(d,x).called=None
        audit(d,u,u.org_id,'admin.address',{'id':rid});d.commit();return {'ok':True}
    @app.put('/api/sv26/admin/{rid}/units')
    def save_units(rid:str,b:Units,c=Depends(ctx)):
        d,u,_=c;x=staff_case(d,u,rid,True)
        if sum(y.share for y in b.beneficiaries)>100.00001:raise HTTPException(422,'Rateio total acima de 100%.')
        old=units(x)
        if len(b.beneficiaries)<len(old.beneficiaries) and any(z.kind.startswith('beneficiary_') and int(z.kind.split('_')[-1])>len(b.beneficiaries) for z in docs(d,x)):
            raise HTTPException(409,'Exclua primeiro os anexos das últimas beneficiárias removidas.')
        if len(b.beneficiaries)<len(old.beneficiaries) and b.beneficiaries!=old.beneficiaries[:len(b.beneficiaries)]:raise HTTPException(409,'Remova beneficiárias a partir da última para preservar os anexos.')
        if old!=b:
            # Approval belongs to the stored document, not to editable unit metadata.
            # Only an explicit review, removal or actual replacement changes it.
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
        if z.status!=b.status:
            z.status=b.status;meta(d,x).called=None
            audit(d,u,u.org_id,'admin.review',{'id':rid,'kind':kind,'status':b.status})
        d.commit();return detail(d,x)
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
            if d.get(FlowJob,rid) or (job and job.mode=='production'):raise HTTPException(409,'Use Registrar assinatura para consultar a assinatura real pela Clicksign.')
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

    click_fields=set(["nome","cpf","rg","rg_issuer","rg_issue_date","email","telefone","endereco","cidade","estado","cep","unidade_geradora","codigo_cliente_geradora","codigos_clientes_beneficiarias","beneficiarias","valor","condicoes_pagamento","potencia_kwp","quantidade_placas","modelo_placa","inversor","empresa","proposta","representante_nome","representante_email","representante_whatsapp","concessionaria","data_contrato","modulos_solar","forma_pagamento","detalhe_pagamento","local_data_assinatura","contratante_bloco","equipamentos_bloco","pagamento_bloco","resumo_cliente","resumo_endereco","resumo_equipamentos","resumo_pagamento","assinatura_cliente_bloco"])
    def parse_click_map(raw):
        result={}
        for i,line in enumerate((raw or '').splitlines(),1):
            if not line.strip():continue
            if '=' not in line:raise HTTPException(422,'Vínculo de variável inválido na linha '+str(i)+'. Use variável do modelo=campo CRM.')
            target,source=(v.strip() for v in line.split('=',1))
            if not target or len(target)>120 or any(c in target for c in '{}\r\n') or source not in click_fields or target in result:raise HTTPException(422,'Vínculo de variável inválido na linha '+str(i)+'. Confira os nomes e campos do CRM.')
            result[target]=source
        return result
    def clicksign_person_name(value,label):
        name=' '.join(unicodedata.normalize('NFC',str(value or '')).split())
        if len(name.split())<2 or any(c.isnumeric() for c in name) or any(not any(c.isalpha() for c in part) for part in name.split()):
            raise HTTPException(422,'Nome do '+label+' inválido para assinatura. Informe nome e sobrenome reais, sem números.')
        return name
    def clicksign_company_phone(value):
        phone=re.sub(r'[^0-9]','',str(value or ''))
        if len(phone) in (12,13) and phone.startswith('55'):phone=phone[2:]
        if not re.fullmatch(r'[1-9]\d9\d{8}',phone):raise HTTPException(422,'Informe o WhatsApp da empresa com DDD e 9 dígitos em Configurar Clicksign.')
        return phone
    class ClickConfig(BaseModel):
        token:str=Field(default='',max_length=2000)
        template:str=Field(default='',max_length=80)
        field_map:str=Field(default='',max_length=8000)
        company_name:str=Field(min_length=2,max_length=160)
        company_email:str=Field(min_length=5,max_length=160)
        company_phone:str=Field(default='',max_length=40)
        company_legal_name:str=Field(default='',max_length=160)
        mode:str=Field(default='production',pattern='^production$')
    def click_config(d,oid):
        cfg={k:g['read_secret'](d,oid,'clicksign_'+k) for k in ('token','template','company_name','company_email','company_phone','company_legal_name','mode','flow','field_map')}
        cfg['local_template']=bool(d.get(ContractTemplate,oid))
        if not cfg.get('company_legal_name'):
            org=d.get(g['Org'],oid)
            cfg['company_legal_name']=org.name if org else ''
        return cfg
    def configured(cfg):
        return bool(cfg.get('token') and (cfg.get('local_template') or cfg.get('template')) and cfg.get('company_name') and cfg.get('company_email') and cfg['mode']=='production')
    @app.get('/api/sv26/clicksign-config')
    def get_click_config(c=Depends(ctx)):
        d,u,_=c;role(u,managers);cfg=click_config(d,u.org_id)
        model=d.get(ContractTemplate,u.org_id)
        return {**{k:v for k,v in cfg.items() if k!='token'},'configured':configured(cfg),'tokenSaved':bool(cfg['token']),'localTemplate':{'name':model.name,'variables':json.loads(model.variables)} if model else None}
    @app.put('/api/sv26/clicksign-config')
    def set_click_config(b:ClickConfig,c=Depends(ctx)):
        d,u,_=c;role(u,{'owner','admin'})
        if not valid_email(b.company_email):raise HTTPException(422,'E-mail do representante inválido.')
        if not d.get(ContractTemplate,u.org_id) and not re.fullmatch(r'[a-zA-Z0-9-]{8,80}',b.template):raise HTTPException(422,'Importe o modelo PDF preenchível ou selecione um modelo da Clicksign.')
        prior=click_config(d,u.org_id)
        if not b.token.strip() and prior['mode']!=b.mode:raise HTTPException(422,'Informe o token do ambiente selecionado.')
        vals=b.model_dump();vals['token']=b.token.strip() or prior['token']
        vals['company_name']=clicksign_person_name(b.company_name,'representante da empresa')
        vals['company_phone']=''
        vals['company_legal_name']=' '.join(b.company_legal_name.split()) or prior.get('company_legal_name','')
        if not vals['company_legal_name']:raise HTTPException(422,'Informe a razão social da empresa.')
        if not vals['token']:raise HTTPException(422,'Informe o token Clicksign.')
        parse_click_map(b.field_map)
        if d.get(ContractTemplate,u.org_id):cs_request(vals,'GET','/envelopes?page%5Bsize%5D=1')
        else:cs_request(vals,'GET','/templates/'+quote(b.template,safe=''))
        Secret=g['SecretSetting']
        for k,val in vals.items():
            key='clicksign_'+k;row=d.scalar(select(Secret).where(Secret.org_id==u.org_id,Secret.key==key));enc=crypto().encrypt(val.encode()).decode()
            if row:row.encrypted_value=enc
            else:d.add(Secret(org_id=u.org_id,key=key,encrypted_value=enc))
        audit(d,u,u.org_id,'clicksign.configure',{});d.commit();return {'ok':True}
    @app.post('/api/sv26/contract-template')
    async def upload_contract_template(file:UploadFile=File(...),c=Depends(ctx)):
        d,u,_=c;role(u,{'owner','admin'})
        name=(file.filename or '').replace('\\','/').split('/')[-1][:180]
        if not name.lower().endswith(('.pdf','.docx')):raise HTTPException(422,'Selecione um PDF preenchível ou um Word com variáveis.')
        raw=await file.read(5*1024*1024+1)
        try:keys=pdf_template_keys(raw) if name.lower().endswith('.pdf') else template_keys(raw)
        except TemplateError as e:raise HTTPException(422,str(e)) from None
        row=d.get(ContractTemplate,u.org_id)
        if row:row.name=name;row.data=crypto().encrypt(raw);row.variables=json.dumps(keys,ensure_ascii=False)
        else:d.add(ContractTemplate(org_id=u.org_id,name=name,data=crypto().encrypt(raw),variables=json.dumps(keys,ensure_ascii=False)))
        audit(d,u,u.org_id,'contract.template_imported',{'variables':len(keys)});d.commit()
        return {'name':name,'variables':keys}
    @app.get('/api/sv26/contract-template')
    def download_contract_template(c=Depends(ctx)):
        d,u,_=c;role(u,{'owner','admin'});row=d.get(ContractTemplate,u.org_id)
        if not row:raise HTTPException(404,'Nenhum modelo importado.')
        is_pdf=row.name.lower().endswith('.pdf')
        return Response(crypto().decrypt(row.data),media_type='application/pdf' if is_pdf else 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',headers={'Content-Disposition':'attachment; filename="modelo-contrato.'+('pdf' if is_pdf else 'docx')+'"','Cache-Control':'no-store'})
    class ClickTemplateLookup(BaseModel):
        token:str=Field(default='',max_length=2000)
        mode:str=Field(default='production',pattern='^production$')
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

    def flow_request(token,method,path,payload=None,runner=False):
        host='https://clickflow-runner.clicksign.com' if runner else 'https://clickflow.clicksign.com'
        try:
            with httpx.Client(timeout=httpx.Timeout(15.0,connect=5.0),follow_redirects=False) as client:
                res=client.request(method,host+'/api/v1'+path,headers={'Authorization':token,'Accept':'application/json'},json=payload)
                if not res.is_success:
                    logging.getLogger('uvicorn.error').warning('ClickFlow: %s %s HTTP %s',method,re.sub(r'/[A-Za-z0-9-]{16,}', '/[id]',path),res.status_code)
                    messages={400:'Dados ou configuração do fluxo recusados. Confira os campos do fluxo.',401:'Token de produção recusado.',403:'A conta não tem acesso ao ClickFlow de produção.',404:'Fluxo não encontrado na conta de produção.',422:'Dados ou configuração do fluxo inválidos.',429:'Limite de consultas atingido.'}
                    raise HTTPException(422 if res.status_code in (400,401,403,404,422,429) else 502,'ClickFlow HTTP '+str(res.status_code)+': '+messages.get(res.status_code,'Serviço não confirmou a operação. Confira o painel antes de repetir.'))
                return res.json()
        except httpx.TimeoutException:
            raise HTTPException(504,'ClickFlow não respondeu no prazo. Confira o painel antes de tentar novamente.') from None
        except (httpx.HTTPError,ValueError):
            raise HTTPException(502,'Não foi possível obter uma resposta válida da ClickFlow.') from None
    def flow_obj(payload,key):
        if isinstance(payload,dict):
            value=payload.get(key,payload.get('data',payload))
            if isinstance(value,dict):return value
        raise HTTPException(502,'Resposta da ClickFlow não reconhecida.')
    def flow_definition(token,key):
        obj=flow_obj(flow_request(token,'GET','/flows/'+quote(key,safe='')),'flow')
        if obj.get('status')!='published':raise HTTPException(422,'Publique o fluxo na Clicksign de produção antes de enviar.')
        steps=obj.get('steps')
        if not isinstance(steps,list) or not any(isinstance(s,dict) and s.get('type') in ('signature','embedded_signature') for s in steps):raise HTTPException(422,'O fluxo deve possuir uma etapa de assinatura.')
        return obj
    @app.post('/api/sv26/clicksign-flows')
    def list_click_flows(b:ClickTemplateLookup,c=Depends(ctx)):
        d,u,_=c;role(u,{'owner','admin'})
        prior=click_config(d,u.org_id)
        token=b.token.strip() or (prior['token'] if prior['mode']=='production' else '')
        if not token:raise HTTPException(422,'Informe o token de produção.')
        payload=flow_request(token,'GET','/flows')
        rows=payload if isinstance(payload,list) else payload.get('flows',payload.get('data')) if isinstance(payload,dict) else None
        if not isinstance(rows,list):raise HTTPException(502,'Lista de fluxos retornou em formato não reconhecido.')
        result=[]
        for row in rows:
            if not isinstance(row,dict) or row.get('status')!='published':continue
            key=row.get('id') or row.get('flow_id')
            if isinstance(key,str) and re.fullmatch(r'[A-Za-z0-9-]{8,100}',key):result.append({'id':key,'name':str(row.get('name') or 'Fluxo sem nome')[:200]})
        return {'templates':result,'more':False}
    class FlowSend(BaseModel):
        prior_checked:bool=False
    def cs_request(cfg,method,path,payload=None,allow_missing=False):
        host='https://app.clicksign.com'
        stage='consulta da conta'
        if '/documents' in path:stage='documento'
        elif '/signers' in path:stage='signatário'
        elif '/requirements' in path:stage='requisitos de assinatura'
        elif '/notifications' in path:stage='notificação WhatsApp/e-mail'
        elif method=='PATCH':stage='ativação do envelope'
        elif method=='POST':stage='criação do envelope'
        try:
            with httpx.Client(timeout=httpx.Timeout(12.0,connect=5.0),follow_redirects=False) as client:
                r=client.request(method,host+'/api/v3'+path,headers={'Authorization':cfg['token'],'Content-Type':'application/vnd.api+json','Accept':'application/vnd.api+json'},json=payload)
                if allow_missing and r.status_code==404:return None
                if not r.is_success:
                    code=r.status_code
                    logging.getLogger('uvicorn.error').warning('Clicksign etapa %s HTTP %s',stage,code)
                    reason={400:'Requisição inválida.',401:'Token recusado.',403:'Funcionalidade não liberada nesta conta.',404:'Recurso não encontrado.',422:'Dados ou configuração recusados pela Clicksign.',429:'Limite de chamadas atingido.'}.get(code,'Serviço não confirmou a operação.')
                    # Show only known schema field pointers; avoid exposing personal information.
                    fields=[]
                    try:
                        for item in r.json().get('errors',[]):
                            pointer=(item.get('source') or {}).get('pointer','')
                            if re.fullmatch(r'/data/attributes/[a-z_]+(?:/[a-z_]+)?',pointer):fields.append(pointer)
                    except (ValueError,AttributeError,TypeError):pass
                    raise HTTPException(422 if code in (400,401,403,404,422,429) else 502,'Clicksign '+stage+' (HTTP '+str(code)+'): '+reason+(' Campos: '+', '.join(fields[:4]) if fields else ''))
                return r.json() if r.content else {}
        except httpx.TimeoutException:
            raise HTTPException(504,'Clicksign não respondeu na etapa '+stage+'. Confira o painel antes de repetir.') from None
        except (httpx.HTTPError,ValueError):
            raise HTTPException(502,'Falha de comunicação na etapa '+stage+'. Confira o painel antes de repetir.') from None
    def cs_payload(typ,attrs,relationships=None):
        return {'data':{'type':typ,'attributes':attrs,**({'relationships':relationships} if relationships else {})}}
    def cs_id(result):
        val=result.get('data',{}).get('id')
        if not isinstance(val,str) or not re.fullmatch(r'[A-Za-z0-9-]{8,80}',val):raise HTTPException(502,'Clicksign não devolveu um identificador válido.')
        return val
    def cs_path(job):
        if not job.envelope:raise HTTPException(409,'Envelope ainda não confirmado. Confira o painel Clicksign.')
        return '/envelopes/'+quote(job.envelope,safe='')
    def contract_fields(d,x,cfg,pr,ud,rid):
        rec=g['serialize'](g['get_record'](d,x.org_id,'contracts',rid))
        if not rec.get('proposalId'):raise HTTPException(422,'Contrato sem proposta vinculada.')
        prop=g['serialize'](g['get_record'](d,x.org_id,'proposals',rec['proposalId']))
        if prop.get('leadId')!=x.lead_id:raise HTTPException(409,'Vínculo comercial inconsistente.')
        org=d.get(g['Org'],x.org_id)
        lead=g['serialize'](g['get_record'](d,x.org_id,'leads',x.lead_id))
        fields={'nome':pr.name,'cpf':pr.cpf,'rg':pr.rg,'rg_issuer':pr.rg_issuer,'rg_issue_date':pr.rg_issue_date,'email':pr.email,'telefone':pr.phone,'endereco':customer_address(d,x,ud)['address'],'unidade_geradora':ud.generator.number,'codigo_cliente_geradora':ud.generator.customer_code,'codigos_clientes_beneficiarias':'; '.join(b.customer_code for b in ud.beneficiaries if b.customer_code.strip()),'beneficiarias':'; '.join(b.number+' / '+b.holder for b in ud.beneficiaries if b.number.strip()),'valor':('%.2f'%float(rec.get('value') or 0)).replace('.',','),'condicoes_pagamento':prop.get('paymentTerms') or '', 'potencia_kwp':str(prop.get('kwp') or ''),'empresa':cfg.get('company_legal_name') or org.name,'proposta':rec['proposalId'],'representante_nome':cfg['company_name'],'representante_email':cfg['company_email'],'representante_whatsapp':cfg.get('company_phone') or '','cidade':lead.get('city') or '', 'estado':lead.get('state') or '', 'cep':lead.get('cep') or '', 'quantidade_placas':str(prop.get('panels') or ''),'modelo_placa':prop.get('moduleModel') or '', 'inversor':prop.get('inverter') or '', 'concessionaria':ud.generator.utility or prop.get('utility') or '', 'data_contrato':utc().strftime('%d/%m/%Y')}
        terms=fields['condicoes_pagamento']
        normalized=unicodedata.normalize('NFKD',str(terms)).encode('ascii','ignore').decode().lower()
        payment={'cash':'À vista','finance':'Financiamento bancário','financing':'Financiamento bancário','card':'Cartão de crédito'}.get(prop.get('pricingMode'),'')
        if not payment:
            if 'financi' in normalized or 'banco' in normalized or 'price' in normalized:payment='Financiamento bancário'
            elif 'cartao' in normalized:payment='Cartão de crédito'
            elif 'a vista' in normalized:payment='À vista'
        fields.update({'modulos_solar':(' '.join([fields['quantidade_placas'],'módulos —',fields['modelo_placa']]) if fields['quantidade_placas'] and fields['modelo_placa'] else ''),'forma_pagamento':payment,'detalhe_pagamento':terms,'local_data_assinatura':(fields['cidade']+' - '+fields['estado']+', '+fields['data_contrato']) if fields['cidade'] and fields['estado'] else ''})
        # Composite fields preserve the clauses around the dynamic data in the fillable PDF.
        def complete(deps,text):
            return text if all(str(fields.get(k) or '').strip() for k in deps) else ''
        f=fields
        customer_deps=('nome','cpf')
        equipment_deps=('modulos_solar','inversor','potencia_kwp')
        payment_deps=('valor','forma_pagamento','detalhe_pagamento')
        eq='Equipamentos: '+f['modulos_solar']+' e '+f['inversor']+'. Potência instalada dos módulos: '+f['potencia_kwp']+' kWp.'
        pay='O valor total do projeto é de R$ '+f['valor']+'. Forma de pagamento: '+f['forma_pagamento']+'.\n'+f['detalhe_pagamento']
        fields.update({
            'contratante_bloco':complete(customer_deps+('endereco','cep','email','telefone'),'CONTRATANTE: '+f['nome']+', CPF '+f['cpf']+'. Endereço de instalação: '+f['endereco']+', CEP: '+f['cep']+'. E-mail: '+f['email']+' | Telefone: '+f['telefone']),
            'equipamentos_bloco':complete(equipment_deps,eq+' Incluem-se estruturas, cabos e proteções do projeto. Equipamentos poderão ser substituídos por equivalentes ou superiores, mediante comunicação prévia.'),
            'pagamento_bloco':complete(payment_deps,'O valor total do projeto é de R$ '+f['valor']+', abrangendo os equipamentos e os serviços contratados. O pagamento será realizado na modalidade '+f['forma_pagamento']+', conforme abaixo.\n'+f['detalhe_pagamento']),
            'resumo_cliente':complete(customer_deps,f['nome']+' - CPF '+f['cpf']),
            'resumo_endereco':complete(('endereco','cep'),f['endereco']+', CEP: '+f['cep']),
            'resumo_equipamentos':complete(equipment_deps,'Fornecimento, instalação e homologação de sistema fotovoltaico. '+eq),
            'resumo_pagamento':complete(payment_deps,pay),
            'assinatura_cliente_bloco':complete(customer_deps,f['nome']+'\nContratante | CPF: '+f['cpf'])
        })
        mapping=parse_click_map(cfg.get('field_map'))
        values={**fields,**{target:fields[source] for target,source in mapping.items()}}
        missing=[target for target,source in mapping.items() if not str(fields[source] or '').strip() and source not in ('beneficiarias','codigos_clientes_beneficiarias')]
        return values,missing
    def local_contract_values(d,oid,cfg,fields):
        model=d.get(ContractTemplate,oid)
        if not model:return None,fields,[]
        aliases={'nome_do_cliente':'nome','cliente':'nome','cpf_do_cliente':'cpf','endereco_do_cliente':'endereco','email_do_cliente':'email','telefone_do_cliente':'telefone','modulos_solar':'modulos_solar','modulos_solares':'modulos_solar','inverso_solar':'inversor','inversor_solar':'inversor','potencia':'potencia_kwp','valor_do_projeto':'valor','forma_de_pagamento':'forma_pagamento','detalhe_do_pagamento':'detalhe_pagamento','local_e_data_da_ass':'local_data_assinatura','local_e_data_da_assinatura':'local_data_assinatura'}
        mapping=parse_click_map(cfg.get('field_map'));values={};missing=[]
        for key in json.loads(model.variables):
            norm=re.sub(r'[^a-z0-9]+','_',unicodedata.normalize('NFKD',key).encode('ascii','ignore').decode().lower()).strip('_')
            src=mapping.get(key) or aliases.get(norm,norm)
            if src not in click_fields or src not in fields:missing.append(key);continue
            value=fields[src]
            if not str(value or '').strip() and src not in ('beneficiarias','codigos_clientes_beneficiarias'):missing.append(key);continue
            values[key]=str(value or '')
        return model,values,missing
    def contract_pdf(model,values):
        try:
            raw=crypto().decrypt(model.data)
            return fill_pdf(raw,values) if model.name.lower().endswith('.pdf') else make_pdf(raw,values)
        except TemplateError as e:raise HTTPException(422,str(e)) from None
    @app.get('/api/sv26/admin/{rid}/contract-preview.pdf')
    def preview_contract_pdf(rid:str,c=Depends(ctx)):
        d,u,_=c;role(u,managers);x=staff_case(d,u,rid);cfg=click_config(d,u.org_id)
        fields,_=contract_fields(d,x,cfg,profile(d,x),units(x),rid)
        model,values,missing=local_contract_values(d,u.org_id,cfg,fields)
        if not model:raise HTTPException(409,'Importe o modelo PDF preenchível primeiro.')
        if missing:raise HTTPException(422,'Confira os campos: '+', '.join(missing[:10]))
        return Response(contract_pdf(model,values),media_type='application/pdf',headers={'Content-Disposition':'inline; filename="contrato-previa.pdf"','Cache-Control':'no-store','X-Content-Type-Options':'nosniff'})
    @app.get('/api/sv26/admin/{rid}/clicksign-preview')
    def clicksign_preview(rid:str,c=Depends(ctx)):
        d,u,_=c;role(u,managers);x=staff_case(d,u,rid);cfg=click_config(d,u.org_id)
        if not configured(cfg):raise HTTPException(409,'Configure o modelo fixo na Clicksign antes de conferir.')
        fields,missing=contract_fields(d,x,cfg,profile(d,x),units(x),rid)
        model,local_values,local_missing=local_contract_values(d,u.org_id,cfg,fields)
        if model:return {'fields':local_values,'missing':local_missing,'mapped':True,'local':True}
        mapping=parse_click_map(cfg.get('field_map'))
        visible={k:fields[k] for k in mapping} if mapping else fields
        return {'fields':visible,'missing':missing,'mapped':bool(mapping),'local':False}
    @app.post('/api/sv26/admin/{rid}/clicksign-send')
    def send_clicksign(rid:str,b:FlowSend,c=Depends(ctx)):
        d,u,_=c;role(u,managers);x=staff_case(d,u,rid,True);m=meta(d,x)
        cfg=click_config(d,u.org_id)
        if not configured(cfg):raise HTTPException(409,'Configure o token e o modelo de contrato em Administrativo.')
        pr=profile(d,x);ud=units(x);approved={z.kind for z in docs(d,x) if z.status=='approved'}
        if not m.submitted or pending_groups(d,x)[1][0] or not required_intake(x)<=approved or not pr.name.strip() or not cpf_valid(pr.cpf) or not pr.rg.strip() or not valid_email(pr.email) or not ud.generator.customer_code.strip() or any(not b.customer_code.strip() and (b.number.strip() or b.holder.strip() or b.address.strip() or b.utility.strip() or b.share or 'beneficiary_'+str(i+1) in {z.kind for z in docs(d,x)}) for i,b in enumerate(ud.beneficiaries)):
            raise HTTPException(409,'Confira os dados pessoais, unidades e documentos obrigatórios antes de enviar.')
        prior_job=d.get(ClickJob,rid)
        if d.get(FlowJob,rid):raise HTTPException(409,'Existe uma tentativa ClickFlow. Confira e regularize no painel antes de outro envio.')
        if prior_job and prior_job.mode!='sandbox' and (prior_job.phase!='check' or not b.prior_checked):
            raise HTTPException(409,'Já existe uma tentativa de envio. Confira o status antes de repetir.')
        if x.signature=='signed':raise HTTPException(409,'Contrato já assinado.')
        customer_name=clicksign_person_name(pr.name,'cliente')
        representative_name=clicksign_person_name(cfg['company_name'],'representante da empresa')
        # API v3 expects the Brazilian CPF as a string in its canonical masked format.
        cpf_digits=re.sub(r'[^0-9]','',pr.cpf or '')
        if not cpf_valid(cpf_digits):raise HTTPException(422,'Confira o CPF válido do cliente antes de enviar.')
        cpf_clicksign=f'{cpf_digits[:3]}.{cpf_digits[3:6]}.{cpf_digits[6:9]}-{cpf_digits[9:]}'
        phone=re.sub(r'\D','',pr.phone or '')
        if len(phone) in (12,13) and phone.startswith('55'):phone=phone[2:]
        if not re.fullmatch(r'[1-9]\d9\d{8}',phone):raise HTTPException(422,'Informe o telefone/WhatsApp do cliente com DDD nos dados cadastrais antes de enviar.')
        fields,missing=contract_fields(d,x,cfg,pr,ud,rid)
        model,local_values,local_missing=local_contract_values(d,u.org_id,cfg,fields)
        if model:
            if local_missing:raise HTTPException(422,'Confira as variáveis obrigatórias: '+', '.join(local_missing[:10]))
            pdf=contract_pdf(model,local_values)
            doc_attrs={'filename':'Contrato.pdf','content_base64':'data:application/pdf;base64,'+base64.b64encode(pdf).decode('ascii')}
        else:
            if missing:raise HTTPException(422,'Preencha os dados obrigatórios do contrato: '+', '.join(missing[:10]))
            doc_attrs={'filename':'Contrato.docx','template':{'key':cfg['template'],'data':fields}}
            cs_request(cfg,'GET','/templates/'+quote(cfg['template'],safe=''))
        previous_id=prior_job.envelope if prior_job else None
        previous_mode=prior_job.mode if prior_job else None
        if prior_job:
            from sqlalchemy import update
            changed=d.execute(update(ClickJob).where(ClickJob.id==rid,ClickJob.org_id==u.org_id,ClickJob.mode==previous_mode,ClickJob.phase==prior_job.phase).values(phase='creating'))
            if changed.rowcount!=1:d.rollback();raise HTTPException(409,'Envio já iniciado.')
            job=prior_job
        else:
            job=ClickJob(id=rid,org_id=u.org_id,mode='production',phase='creating');d.add(job)
        try:d.commit()
        except IntegrityError:d.rollback();raise HTTPException(409,'Envio já iniciado.') from None
        try:
            if prior_job and previous_mode=='production':
                # Only remove the failed draft belonging to this case, never a live or signed envelope.
                if previous_id:
                    old_path='/envelopes/'+quote(previous_id,safe='')
                    old=cs_request(cfg,'GET',old_path,allow_missing=True)
                    if old is not None:
                        attrs=old.get('data',{}).get('attributes',{})
                        state=attrs.get('status')
                        if state=='draft' and attrs.get('name')=='Contrato SolarViewer '+rid:
                            cs_request(cfg,'DELETE',old_path,allow_missing=True)
                            audit(d,u,u.org_id,'clicksign.failed_draft_removed',{'id':rid,'envelope':previous_id})
                        elif state!='canceled':
                            raise HTTPException(409,'O envelope anterior não é um rascunho descartável deste CRM. Nenhum contrato novo foi criado.')
                else:
                    # A timeout creating the original envelope can leave no local ID: search the exact CRM name.
                    listing=cs_request(cfg,'GET','/envelopes?filter%5Bname%5D='+quote('Contrato SolarViewer '+rid,safe=''))
                    rows=listing.get('data')
                    if not isinstance(rows,list):raise HTTPException(502,'Não foi possível verificar a tentativa anterior.')
                    if any(row.get('attributes',{}).get('name')=='Contrato SolarViewer '+rid and row.get('attributes',{}).get('status')!='canceled' for row in rows if isinstance(row,dict)) or (listing.get('links') or {}).get('next'):
                        raise HTTPException(409,'Existe um envelope anterior sem referência local confirmada. Confira na Clicksign antes de repetir.')
            job.mode='production';job.envelope=None;job.document=None
            audit(d,u,u.org_id,'clicksign.attempt_started',{'id':rid,'previous_envelope':previous_id or ''});d.commit()
        except HTTPException:
            job.phase='check';d.commit();raise
        try:
            job.envelope=cs_id(cs_request(cfg,'POST','/envelopes',cs_payload('envelopes',{'name':'Contrato SolarViewer '+rid,'auto_close':True})));d.commit()
            path=cs_path(job)
            job.document=cs_id(cs_request(cfg,'POST',path+'/documents',cs_payload('documents',doc_attrs)));d.commit()
            for attrs,auth,party in [({'name':customer_name,'email':pr.email,'phone_number':phone,'has_documentation':True,'documentation':cpf_clicksign,'communicate_events':{'signature_request':'whatsapp','signature_reminder':'none','document_signed':'whatsapp'}},'whatsapp','cliente'),({'name':representative_name,'email':cfg['company_email']},'email','representante da empresa')]:
                try:signer=cs_id(cs_request(cfg,'POST',path+'/signers',cs_payload('signers',attrs)))
                except HTTPException as e:raise HTTPException(e.status_code,'Falha no signatário ('+party+'): '+str(e.detail)) from None
                rel={'document':{'data':{'type':'documents','id':job.document}},'signer':{'data':{'type':'signers','id':signer}}}
                cs_request(cfg,'POST',path+'/requirements',cs_payload('requirements',{'action':'agree','role':'legal_representative' if party=='representante da empresa' else 'sign'},rel))
                cs_request(cfg,'POST',path+'/requirements',cs_payload('requirements',{'action':'provide_evidence','auth':auth},rel))
            cs_request(cfg,'PATCH',path,{'data':{'id':job.envelope,'type':'envelopes','attributes':{'status':'running'}}})
            job.phase='active';x.signature='sent';x.signature_ref=job.envelope;d.commit()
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
        flow=d.get(FlowJob,rid);live_job=job if job and job.mode=='production' else None
        old_check=bool(not flow and live_job and live_job.phase=='check')
        return {'phase':flow.phase if flow else (live_job.phase if live_job and not old_check else ''), 'mode':'production', 'configured':configured(click_config(d,u.org_id)), 'legacyTest':bool(job and job.mode=='sandbox'), 'priorCheck':old_check, 'flowJob':bool(flow),'hasTemplate':bool(click_config(d,u.org_id).get('template') or d.get(ContractTemplate,u.org_id)), 'companyPhoneConfigured':bool(click_config(d,u.org_id).get('company_phone'))}
    @app.post('/api/sv26/admin/{rid}/clicksign-sync')
    def sync_clicksign(rid:str,c=Depends(ctx)):
        d,u,_=c;role(u,managers);x=staff_case(d,u,rid,True);job=d.get(ClickJob,rid);cfg=click_config(d,u.org_id)
        flow=d.get(FlowJob,rid)
        if flow:
            if not flow.execution:raise HTTPException(409,'Confira a tentativa no painel Clicksign; não houve confirmação do identificador da execução.')
            result=flow_obj(flow_request(cfg['token'],'GET','/executions/'+quote(flow.execution,safe=''),runner=True),'execution')
            if result.get('status') in ('failed','canceled'):
                flow.phase='failed';d.commit();return {'status':'Fluxo interrompido na Clicksign. Confira o painel.'}
            if result.get('status')!='completed':return {'status':'Aguardando conclusão do fluxo e assinaturas.'}
            doc=d.get(Doc,rid+':contract')
            if not doc or doc.status!='approved':return {'status':'Fluxo concluído. Baixe o contrato assinado na Clicksign, anexe e aprove o PDF aqui; depois registre a assinatura.'}
            flow.phase='signed';x.signature='signed';x.signature_ref=flow.execution;meta(d,x).called=None
            audit(d,u,u.org_id,'clickflow.signed_registered',{'id':rid});d.commit();return {'status':'Assinatura registrada e contrato arquivado.','imported':True,'detail':detail(d,x)}
        if not job or not job.document or job.phase not in ('active','sent','signed','test_signed'):raise HTTPException(409,'Nenhum envio confirmado para sincronizar.')
        if cfg['mode']!=job.mode or not cfg.get('token'):raise HTTPException(409,'Confira a configuração e ambiente da Clicksign.')
        result=cs_request(cfg,'GET',cs_path(job)+'/documents/'+quote(job.document,safe='')).get('data',{})
        status=result.get('attributes',{}).get('status')
        signed_url=result.get('links',{}).get('files',{}).get('signed')
        if status=='canceled':
            job.phase='canceled'
            if job.mode=='production':x.signature='cancelled'
            d.commit();return {'status':'Cancelado'}
        if status!='closed':return {'status':'Aguardando assinaturas na Clicksign. Nenhum documento foi alterado.','imported':False}
        if not signed_url:return {'status':'Contrato finalizado. A Clicksign ainda está preparando o PDF; clique em Atualizar novamente.','imported':False}
        if job.mode=='sandbox':
            job.phase='test_signed';d.commit();return {'status':'Teste concluído; nenhum contrato real foi alterado'}
        old=d.get(Doc,rid+':contract')
        if old and job.phase=='signed' and old.status!='rejected':
            return {'status':'Contrato assinado já anexado.','imported':True,'detail':detail(d,x)}
        if job.phase!='signed' or not old or old.status=='rejected':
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
                # Re-registering exactly the same signed PDF must not revoke approval.
                if old.mime!='application/pdf' or crypto().decrypt(old.data)!=bytes(raw):
                    old.data=crypto().encrypt(bytes(raw));old.mime='application/pdf';old.status='pending';old.created=utc()
                    meta(d,x).called=None
            else:
                d.add(Doc(id=rid+':contract',org_id=u.org_id,case_id=rid,kind='contract',mime='application/pdf',data=crypto().encrypt(bytes(raw)),status='pending',created=utc()))
                meta(d,x).called=None
        job.phase='signed';x.signature='signed';x.signature_ref=job.envelope
        audit(d,u,u.org_id,'clicksign.signed_sync',{'id':rid});d.commit();return {'status':'Contrato assinado disponível nos anexos.','imported':True,'detail':detail(d,x)}


    # Procurações have their own documents and signing jobs; they never change contracts.
    power_fields={'nome','cpf','rg','rg_issuer','rg_issue_date','email','telefone','endereco','cidade','estado','cep','empresa','cnpj','procurador','cpf_procurador','rg_procurador','endereco_procurador','concessionaria','codigo_cliente','unidade_consumidora','data','apelido_unidade','numero_instalacao','documento_procurador'}
    class PowerInput(BaseModel):
        modelMode:str=Field(default='standard',pattern='^(standard|custom)$')
        leadId:str=Field(default='',max_length=100)
        fields:dict[str,str]=Field(default_factory=dict,max_length=30)
    class AttorneyInput(BaseModel):
        name:str=Field(min_length=2,max_length=160)
        document:str=Field(min_length=11,max_length=24)
        address:str=Field(default='',max_length=500)
    def power_role(u):role(u,managers)
    def attorneys(d,oid):
        return [{'id':r.id,**json.loads(crypto().decrypt(r.body))} for r in d.scalars(select(PowerAttorney).where(PowerAttorney.org_id==oid).limit(200))]
    @app.post('/api/sv26/power-attorneys',status_code=201)
    def create_attorney(b:AttorneyInput,c=Depends(ctx)):
        d,u,_=c;power_role(u)
        vals={k:v.strip() for k,v in b.model_dump().items()}
        if len(re.sub(r'\D','',vals['document'])) not in (11,14):raise HTTPException(422,'Informe CPF ou CNPJ do procurador.')
        if not vals['name']:raise HTTPException(422,'Informe o nome do procurador.')
        x=PowerAttorney(id=secrets.token_hex(16),org_id=u.org_id,body=crypto().encrypt(json.dumps(vals,ensure_ascii=False).encode()))
        d.add(x);audit(d,u,u.org_id,'power.attorney_created',{'id':x.id});d.commit();return {'id':x.id,**vals}
    def power_title(d,oid):
        return g['read_secret'](d,oid,'power_standard_title') or 'PROCURAÇÃO PARTICULAR'

    def power_model(d,oid):
        model=d.get(PowerTemplate,oid)
        return {'name':model.name,'variables':json.loads(model.variables)} if model else None
    def power_lead_scope(d,u):
        return g['sv351_visible_lead_ids'](d,u.org_id) if u.role!='administrative' else None

    def power_lead(d,u,lid):
        if not lid:return
        visible=power_lead_scope(d,u)
        if visible is not None and lid not in visible:
            raise HTTPException(404,'Lead não encontrado.')
        g['get_record'](d,u.org_id,'leads',lid)

    def power_find(d,u,rid,lock=False):
        stmt=select(PowerDocument).where(PowerDocument.org_id==u.org_id,PowerDocument.id==rid)
        if lock:stmt=stmt.with_for_update()
        row=d.scalar(stmt)
        if not row:raise HTTPException(404,'Procuração não encontrada.')
        power_lead(d,u,row.lead_id)
        return row
    def power_values(row):return json.loads(crypto().decrypt(row.body))
    def power_view(row,detail=False):
        fields=power_values(row)
        out={'id':row.id,'leadId':row.lead_id,'name':fields.get('nome',''),'status':row.status,'created':row.created.isoformat()+'Z','updated':row.updated.isoformat()+'Z','signed':bool(row.signed_pdf)}
        if detail:out['fields']={k:v for k,v in fields.items() if k!='_modelMode'};out['modelMode']=fields.get('_modelMode','custom')
        return out
    @app.get('/api/sv26/powers')
    def list_powers(q:str='',c=Depends(ctx)):
        d,u,_=c;power_role(u)
        visible=power_lead_scope(d,u)
        rows=d.scalars(select(PowerDocument).where(PowerDocument.org_id==u.org_id).order_by(PowerDocument.updated.desc()).limit(1000))
        needle=q.strip().casefold()[:100];digits=re.sub(r'\D','',needle)
        items=[]
        for x in rows:
            if visible is not None and x.lead_id and x.lead_id not in visible:continue
            if needle:
                fields=power_values(x)
                if needle not in (fields.get('nome','')+' '+x.id).casefold() and not (len(digits)>=4 and digits in re.sub(r'\D','',fields.get('cpf',''))):continue
            items.append(power_view(x))
        return {'items':items,'template':power_model(d,u.org_id),'standardTitle':power_title(d,u.org_id),'signatureConfigured':bool(click_config(d,u.org_id).get('token')),'companyName':click_config(d,u.org_id).get('company_legal_name',''),'attorneys':attorneys(d,u.org_id)}
    @app.get('/api/sv26/power-leads')
    def power_leads(q:str='',c=Depends(ctx)):
        d,u,_=c;power_role(u);needle=q.strip().casefold()[:100]
        if len(needle)<2:return []
        out=[];visible=power_lead_scope(d,u)
        for r in d.scalars(select(R).where(R.org_id==u.org_id,R.kind=='leads').order_by(R.updated.desc()).execution_options(yield_per=250)):
            if visible is not None and r.id not in visible:continue
            x=g['serialize'](r)
            if needle not in (str(x.get('name',''))+' '+r.id).casefold():continue
            out.append({'id':r.id,'nome':str(x.get('name') or ''),'email':str(x.get('email') or ''),'telefone':str(x.get('phone') or ''),'endereco':str(x.get('address') or ''),'cidade':str(x.get('city') or ''),'estado':str(x.get('state') or ''),'cep':str(x.get('cep') or ''),'cpf':str(x.get('cpf') or x.get('document') or ''),'codigo_cliente':str(x.get('customerCode') or ''),'unidade_consumidora':str(x.get('unitNumber') or '')})
            if len(out)>=50:break
        return out
    @app.post('/api/sv26/power-template')
    async def upload_power_template(
        file:UploadFile|None=File(None),standardTitle:str|None=Form(None,max_length=100),
        removeTemplate:bool=Form(False),c=Depends(ctx)
    ):
        d,u,_=c;role(u,{'owner','admin'})
        if file and removeTemplate:raise HTTPException(422,'Escolha importar ou remover o modelo.')
        if file:
            name=(file.filename or '').replace(chr(92),'/').split('/')[-1][:180]
            if not name.lower().endswith(('.pdf','.docx')):raise HTTPException(422,'Selecione PDF preenchível ou DOCX com variáveis.')
            raw=await file.read(5*1024*1024+1)
            if len(raw)>5*1024*1024:raise HTTPException(413,'Modelo acima de 5 MB.')
            try:keys=pdf_template_keys(raw) if name.lower().endswith('.pdf') else template_keys(raw)
            except TemplateError as e:raise HTTPException(422,str(e)) from None
            if not keys or set(keys)-power_fields:raise HTTPException(422,'Variáveis desconhecidas: '+', '.join(sorted(set(keys)-power_fields)[:10]))
            d.merge(PowerTemplate(org_id=u.org_id,name=name,data=crypto().encrypt(raw),variables=json.dumps(keys,ensure_ascii=False)))
        elif removeTemplate:
            d.execute(delete(PowerTemplate).where(PowerTemplate.org_id==u.org_id))
        if standardTitle is not None:
            Secret=g['SecretSetting']
            key='power_standard_title'
            title=' '.join(standardTitle.split())
            row=d.scalar(select(Secret).where(Secret.org_id==u.org_id,Secret.key==key))
            encrypted=crypto().encrypt(title.encode()).decode()
            if row:row.encrypted_value=encrypted
            else:d.add(Secret(org_id=u.org_id,key=key,encrypted_value=encrypted))
        audit(d,u,u.org_id,'power.template',{});d.commit()
        return {**(power_model(d,u.org_id) or {}),'standardTitle':power_title(d,u.org_id)}
    def power_draft(d,u,b):
        power_lead(d,u,b.leadId)
        if set(b.fields)-power_fields or any(len(v)>500 for v in b.fields.values()):
            raise HTTPException(422,'Confira os campos da procuração.')
        return {**{k:v.strip() for k,v in b.fields.items()},'_modelMode':b.modelMode}

    def power_prepare(d,u,fields,sign=False):
        vals=fields.copy()
        mode=vals.get('_modelMode','custom')
        model=d.get(PowerTemplate,u.org_id) if mode=='custom' else None
        if mode=='custom' and not model:
            raise HTTPException(409,'Importe um modelo nas configurações ou utilize o padrão.')
        vals['nome']=clicksign_person_name(vals.get('nome'),'cliente')
        if not cpf_valid(vals.get('cpf','')):raise HTTPException(422,'CPF do cliente inválido.')
        if sign:
            if not valid_email(vals.get('email','')):raise HTTPException(422,'E-mail do cliente inválido.')
            try:vals['telefone']=clicksign_company_phone(vals.get('telefone'))
            except HTTPException:raise HTTPException(422,'Informe o WhatsApp do cliente com DDD e 9 dígitos.') from None
        vals['data']=vals.get('data') or utc().strftime('%d/%m/%Y')
        vals['empresa']=vals.get('empresa') or (click_config(d,u.org_id).get('company_legal_name') or '')
        if mode=='standard':
            from xml.sax.saxutils import escape
            from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer
            from reportlab.lib.styles import getSampleStyleSheet
            from reportlab.lib.pagesizes import A4
            keys=['endereco','cidade','estado','procurador','documento_procurador']
            missing=[k for k in keys if not vals.get(k)]
            if missing:raise HTTPException(422,'Preencha: '+', '.join(missing))
            buf=io.BytesIO();styles=getSampleStyleSheet()
            val=lambda k:escape(vals.get(k,''))
            unit=' | '.join(label+': '+val(key) for key,label in (
                ('concessionaria','Concessionária'),('codigo_cliente','Código do cliente'),
                ('unidade_consumidora','Unidade consumidora'),('numero_instalacao','Instalação')
            ) if vals.get(key))
            story=[Paragraph(escape(power_title(d,u.org_id)),styles['Title']),Spacer(1,18),
                Paragraph('<b>OUTORGANTE:</b> '+val('nome')+', CPF '+val('cpf')+', residente em '+val('endereco')+', '+val('cidade')+'/'+val('estado')+'.',styles['BodyText']),Spacer(1,12),
                Paragraph('<b>OUTORGADO:</b> '+val('procurador')+', CPF/CNPJ '+val('documento_procurador')+(', endereço '+val('endereco_procurador') if vals.get('endereco_procurador') else '')+'.',styles['BodyText']),Spacer(1,12),
                Paragraph('<b>PODERES:</b> Representar o outorgante perante a distribuidora de energia elétrica exclusivamente para solicitar informações, protocolar documentos e acompanhar a solicitação de conexão de micro ou minigeração distribuída para a unidade do endereço informado. Não autoriza movimentação financeira, contratação de dívidas, alteração de titularidade ou substabelecimento.',styles['BodyText']),Spacer(1,12),
                *([Paragraph(unit,styles['BodyText']),Spacer(1,20)] if unit else []),
                Paragraph(val('cidade')+'/'+val('estado')+', '+val('data')+'.',styles['BodyText']),Spacer(1,40),Paragraph('______________________________________',styles['Normal']),Paragraph(val('nome')+' — Outorgante',styles['Normal'])]
            SimpleDocTemplate(buf,pagesize=A4,title='Procuração particular').build(story)
            return vals,buf.getvalue()
        keys=json.loads(model.variables);missing=[k for k in keys if not vals.get(k)]
        if missing:raise HTTPException(422,'Preencha: '+', '.join(missing))
        try:pdf=contract_pdf(model,{k:vals[k] for k in keys})
        except HTTPException:raise
        return vals,pdf
    @app.post('/api/sv26/powers',status_code=201)
    def create_power(b:PowerInput,c=Depends(ctx)):
        d,u,_=c;power_role(u);vals=power_draft(d,u,b);now=utc()
        x=PowerDocument(id=secrets.token_hex(16),org_id=u.org_id,lead_id=b.leadId or None,body=crypto().encrypt(json.dumps(vals,ensure_ascii=False).encode()),pdf=crypto().encrypt(b''),status='draft',created=now,updated=now)
        d.add(x);audit(d,u,u.org_id,'power.created',{'id':x.id});d.commit();return power_view(x,True)
    @app.get('/api/sv26/powers/{rid}')
    def get_power(rid:str,c=Depends(ctx)):
        d,u,_=c;power_role(u);return power_view(power_find(d,u,rid),True)
    @app.put('/api/sv26/powers/{rid}')
    def edit_power(rid:str,b:PowerInput,c=Depends(ctx)):
        d,u,_=c;power_role(u);x=power_find(d,u,rid,True)
        if x.status!='draft':raise HTTPException(409,'Procuração enviada não pode ser alterada.')
        vals=power_draft(d,u,b)
        changed=d.execute(update(PowerDocument).where(
            PowerDocument.id==rid,PowerDocument.org_id==u.org_id,PowerDocument.status=='draft',
            PowerDocument.body==x.body
        ).values(lead_id=b.leadId or None,body=crypto().encrypt(json.dumps(vals,ensure_ascii=False).encode()),
                 pdf=crypto().encrypt(b''),updated=utc()))
        if changed.rowcount!=1:raise HTTPException(409,'Rascunho alterado. Reabra a procuração.')
        audit(d,u,u.org_id,'power.edited',{'id':rid});d.commit();return power_view(x,True)
    @app.delete('/api/sv26/powers/{rid}')
    def delete_power(rid:str,c=Depends(ctx)):
        d,u,_=c;power_role(u);x=power_find(d,u,rid,True)
        if x.status!='draft':raise HTTPException(409,'Somente rascunhos podem ser excluídos.')
        removed=d.execute(delete(PowerDocument).where(
            PowerDocument.id==rid,PowerDocument.org_id==u.org_id,PowerDocument.status=='draft',
            PowerDocument.body==x.body
        ))
        if removed.rowcount!=1:raise HTTPException(409,'Rascunho alterado. Reabra a procuração.')
        audit(d,u,u.org_id,'power.deleted',{'id':rid});d.commit();return {'ok':True}
    @app.get('/api/sv26/powers/{rid}/pdf')
    def power_pdf(rid:str,signed:bool=False,c=Depends(ctx)):
        d,u,_=c;power_role(u);x=power_find(d,u,rid);raw=x.signed_pdf if signed else x.pdf
        if not raw:raise HTTPException(404,'PDF assinado ainda indisponível.')
        pdf=crypto().decrypt(raw)
        if not signed and x.status=='draft' and not pdf:
            _,pdf=power_prepare(d,u,power_values(x))
        return Response(pdf,media_type='application/pdf',headers={'Content-Disposition':'inline; filename="procuracao'+('-assinada' if signed else '')+'.pdf"','Cache-Control':'no-store','X-Content-Type-Options':'nosniff'})
    @app.post('/api/sv26/powers/{rid}/send')
    def send_power(rid:str,c=Depends(ctx)):
        d,u,_=c;power_role(u);x=power_find(d,u,rid,True);cfg=click_config(d,u.org_id)
        if not cfg.get('token') or cfg.get('mode')!='production':raise HTTPException(409,'Configure a Clicksign antes do envio.')
        if x.status!='draft':raise HTTPException(409,'Já existe uma tentativa de assinatura. Confira o estado antes de qualquer novo envio.')
        saved=power_values(x)
        pdf=crypto().decrypt(x.pdf)
        if pdf:
            # Preserve PDFs rendered and stored by earlier releases.
            vals=saved
        else:
            vals,pdf=power_prepare(d,u,saved,sign=True)
        digits=re.sub(r'\D','',vals['cpf']);masked=digits[:3]+'.'+digits[3:6]+'.'+digits[6:9]+'-'+digits[9:]
        # Atomic state change also protects SQLite and concurrent browser clicks.
        changed=d.execute(update(PowerDocument).where(
            PowerDocument.id==rid,PowerDocument.org_id==u.org_id,PowerDocument.status=='draft',
            PowerDocument.body==x.body
        ).values(status='creating',pdf=crypto().encrypt(pdf),updated=utc()))
        if changed.rowcount!=1:raise HTTPException(409,'Procuração alterada ou envio já iniciado.')
        audit(d,u,u.org_id,'power.send_started',{'id':rid});d.commit()
        try:
            x.envelope=cs_id(cs_request(cfg,'POST','/envelopes',cs_payload('envelopes',{'name':'Procuração SolarViewer '+rid,'auto_close':True})));d.commit()
            path=cs_path(x)
            x.document=cs_id(cs_request(cfg,'POST',path+'/documents',cs_payload('documents',{'filename':'Procuracao.pdf','content_base64':'data:application/pdf;base64,'+base64.b64encode(pdf).decode('ascii')})));d.commit()
            signer=cs_id(cs_request(cfg,'POST',path+'/signers',cs_payload('signers',{'name':vals['nome'],'email':vals['email'],'phone_number':vals['telefone'],'has_documentation':True,'documentation':masked,'communicate_events':{'signature_request':'whatsapp','signature_reminder':'none','document_signed':'whatsapp'}})))
            rel={'document':{'data':{'type':'documents','id':x.document}},'signer':{'data':{'type':'signers','id':signer}}}
            cs_request(cfg,'POST',path+'/requirements',cs_payload('requirements',{'action':'agree','role':'sign'},rel))
            cs_request(cfg,'POST',path+'/requirements',cs_payload('requirements',{'action':'provide_evidence','auth':'whatsapp'},rel))
            cs_request(cfg,'PATCH',path,{'data':{'id':x.envelope,'type':'envelopes','attributes':{'status':'running'}}})
            x.status='sent';x.updated=utc();d.commit()
            cs_request(cfg,'POST',path+'/notifications',cs_payload('notifications',{}))
            audit(d,u,u.org_id,'power.sent',{'id':rid});d.commit();return power_view(x)
        except HTTPException:
            if x.status!='sent':x.status='check'
            x.updated=utc();d.commit();raise
    def sync_power(d,x,u=None):
        if x.status=='signed' or x.status=='canceled':return power_view(x)
        if not x.document or not x.envelope or x.status not in ('sent','check'):raise HTTPException(409,'Nenhum envio confirmado. Confira a tentativa na Clicksign.')
        cfg=click_config(d,x.org_id)
        if not cfg.get('token') or cfg.get('mode')!='production':raise HTTPException(409,'Confira a conexão Clicksign.')
        result=cs_request(cfg,'GET',cs_path(x)+'/documents/'+quote(x.document,safe='')).get('data',{})
        status=result.get('attributes',{}).get('status')
        if status=='canceled':x.status='canceled';x.updated=utc();d.commit();return power_view(x)
        if status!='closed':return power_view(x)
        signed_url=result.get('links',{}).get('files',{}).get('signed')
        if not signed_url:return power_view(x)
        url=urlparse(signed_url);host=url.hostname or ''
        if url.scheme!='https' or url.username or url.password or url.port not in (None,443) or not (host.endswith('.amazonaws.com') or host.endswith('.clicksign.com')):raise HTTPException(502,'Endereço de download não reconhecido.')
        try:
            with httpx.Client(timeout=20,follow_redirects=False) as client,client.stream('GET',signed_url) as response:
                response.raise_for_status();raw=bytearray()
                for chunk in response.iter_bytes():
                    raw.extend(chunk)
                    if len(raw)>5*1024*1024:raise HTTPException(413,'PDF assinado acima de 5 MB.')
        except httpx.HTTPError:raise HTTPException(502,'Não foi possível baixar o PDF assinado.') from None
        if not raw.startswith(b'%PDF-'):raise HTTPException(502,'Documento assinado inválido.')
        x.signed_pdf=crypto().encrypt(bytes(raw));x.status='signed';x.updated=utc();audit(d,u,x.org_id,'power.signed',{'id':x.id});d.commit();return power_view(x)
    @app.post('/api/sv26/powers/{rid}/sync')
    def sync_power_route(rid:str,c=Depends(ctx)):
        d,u,_=c;power_role(u);return sync_power(d,power_find(d,u,rid,True),u)
    # Periodic server-side retrieval of only previously authorized, sent envelopes.
    # Use per-row database locks and bounded batches; do not initiate new signatures.
    import os,threading
    power_stop=threading.Event()
    @app.on_event('startup')
    def start_power_sync():
        if os.getenv('SV_POWER_SYNC_ENABLED','1')!='1':return
        power_stop.clear()
        def loop():
            while not power_stop.wait(60):
                try:
                    with g['SessionLocal']() as d:
                        ids=list(d.scalars(select(PowerDocument.id).where(PowerDocument.status=='sent').order_by(PowerDocument.updated).limit(30)))
                    for rid in ids:
                        if power_stop.is_set():break
                        with g['SessionLocal']() as d:
                            try:
                                x=d.scalar(select(PowerDocument).where(PowerDocument.id==rid,PowerDocument.status=='sent').with_for_update(skip_locked=True))
                                if x:
                                    sync_power(d,x)
                                    if x.status=='sent':x.updated=utc();d.commit()
                            except Exception:
                                d.rollback()
                                logging.getLogger('uvicorn.error').warning('Procuração: sincronização pendente; será retomada.')
                except Exception:logging.getLogger('uvicorn.error').warning('Procurações: verificação automática indisponível.')
        threading.Thread(target=loop,daemon=True,name='sv-power-sign-sync').start()
    @app.on_event('shutdown')
    def stop_power_sync():power_stop.set()
