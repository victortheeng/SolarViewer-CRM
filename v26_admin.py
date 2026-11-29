"""Private project documentation: company-scoped staff access and expiring upload links."""
import hashlib, json, secrets, io, warnings, re, subprocess, sys, tempfile, unicodedata
from pathlib import Path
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
class Profile(BaseModel):
    name:str=Field(default='',max_length=160)
    email:str=Field(default='',max_length=160)
    cpf:str=Field(default='',max_length=24)
    rg:str=Field(default='',max_length=40)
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
        return list(d.scalars(select(Doc).where(Doc.org_id==x.org_id,Doc.case_id==x.id).order_by(Doc.created)))
    def checklist(x):
        u=units(x)
        return {'rg_front':'RG — frente','rg_back':'RG — verso','generator':'Conta de energia geradora','meter':'Foto do relógio de energia','roof':'Foto do telhado',**{'beneficiary_'+str(i+1):'Conta da beneficiária '+str(i+1) for i in range(len(u.beneficiaries))},'contract':'Contrato assinado','material_invoice':'Nota fiscal dos materiais','customer_invoice':'Nota fiscal do cliente'}
    def required_intake(x):
        return set(checklist(x))-{'contract','material_invoice','customer_invoice'}
    def valid_email(value):
        return bool(re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+',value.strip()))
    def cpf_valid(value):
        n=re.sub(r'\D','',value)
        if len(n)!=11 or len(set(n))==1:return False
        for i in (9,10):
            if int(n[i])!=(sum(int(n[k])*(i+1-k) for k in range(i))*10%11)%10:return False
        return True
    def pending(d,x,rows=None):
        rows=docs(d,x) if rows is None else rows
        names=checklist(x);state={z.kind:z.status for z in rows};m=meta(d,x);pr=profile(d,x);u=units(x)
        intake=[names[k] for k in names if k in required_intake(x) and state.get(k) in (None,'rejected')]
        if not valid_email(pr.email):intake.append('E-mail do cliente')
        admin=[names[k]+' — '+('anexar' if k not in state else 'conferir ou substituir') for k in names if state.get(k)!='approved']
        if not pr.name.strip() or not cpf_valid(pr.cpf) or not pr.rg.strip() or not valid_email(pr.email):admin.append('Conferir dados pessoais (nome, CPF, RG e e-mail)')
        if not u.generator.number.strip() or any(not b.number.strip() for b in u.beneficiaries):admin.append('Completar unidades consumidoras')
        if x.signature!='signed':admin.append('Assinatura do contrato')
        if not m.called:admin.append('Confirmar contato com o cliente')
        return intake,admin
    def detail(d,x):
        rows=docs(d,x);names=checklist(x);m=meta(d,x);intake,todo=pending(d,x,rows);pr=profile(d,x)
        legacy={'identity':'Documento de identificação anterior','address':'Comprovante de endereço anterior','power':'Procuração'}
        for z in rows:
            if z.kind not in names:names[z.kind]=legacy.get(z.kind,'Documento anterior')
        contract=g['serialize'](g['get_record'](d,x.org_id,'contracts',x.id))
        return {'id':x.id,'name':contract.get('name','Contrato'),'value':contract.get('value',0),'proposalId':contract.get('proposalId',''),'profile':pr.model_dump(),'units':units(x).model_dump(),'signature':x.signature,'signatureRef':x.signature_ref,'released':bool(x.released),'submitted':bool(m.submitted),'called':bool(m.called),'intakeMissing':intake,'pending':todo,'checklist':[{'kind':k,'name':n,'status':next((z.status for z in rows if z.kind==k),'missing'),'required':k in checklist(x)} for k,n in names.items()]}
    def summaries(d,oid):
        out=[]
        for contract in d.scalars(select(R).where(R.org_id==oid,R.kind=='contracts').order_by(R.updated.desc()).limit(1500)):
            body=json.loads(contract.body);lid=body.get('leadId')
            if not lid:continue
            x=d.get(Case,contract.id)
            if not x:continue
            m=meta(d,x);intake,todo=pending(d,x)
            out.append({'id':x.id,'leadId':lid,'name':body.get('name','Contrato'),'value':body.get('value',0),'signature':x.signature,'released':bool(x.released),'submitted':bool(m.submitted),'intakeMissing':intake,'pending':todo,'proposalId':body.get('proposalId','')})
        return out
    def pipeline_flags(d,oid):
        out={}
        for x in summaries(d,oid):
            if not x['submitted'] and not x['released']:out[x['leadId']]=True
        return out
    g['sv272_pipeline_flags']=pipeline_flags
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
            result['profile']={k:result['profile'][k] for k in ('name','email','phone')}
            result['checklist']=[z for z in result['checklist'] if z['kind'] in required_intake(x)]
        d.commit();return result
    @app.put('/api/sv26/admin/{rid}/profile')
    def save_profile(rid:str,b:Profile,c=Depends(ctx)):
        d,u,_=c;x=staff_case(d,u,rid,True);m=meta(d,x)
        if b.email and not valid_email(b.email):raise HTTPException(422,'E-mail inválido.')
        if u.role=='seller':
            old=profile(d,x);old.email=b.email;pr=old
        else:pr=b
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
        if u.role=='seller' and kind not in required_intake(x):raise HTTPException(403,'Documento administrativo.')
        if kind not in checklist(x):raise HTTPException(422,'Documento não solicitado.')
        result=await store(d,x,kind,file);audit(d,u,u.org_id,'admin.upload',{'id':rid,'kind':kind});d.commit();return result
    @app.get('/api/sv26/admin/{rid}/docs/{kind}')
    def download(rid:str,kind:str,view:bool=False,c=Depends(ctx)):
        d,u,_=c;x=staff_case(d,u,rid);z=d.get(Doc,x.id+':'+kind)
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
        d,u,_=c;x=staff_case(d,u,rid,True);z=d.get(Doc,x.id+':'+kind)
        if not z or z.org_id!=u.org_id:raise HTTPException(404,'Arquivo não encontrado.')
        d.delete(z);meta(d,x).called=None;audit(d,u,u.org_id,'admin.remove',{'id':rid,'kind':kind});d.commit();return detail(d,x)
    @app.put('/api/sv26/admin/{rid}/signature')
    def signature(rid:str,b:Signature,c=Depends(ctx)):
        d,u,_=c;role(u,managers);x=staff_case(d,u,rid,True);x.signature=b.status;x.signature_ref=b.reference;meta(d,x).called=None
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
        x.released=utc();x.token_hash=None;x.expires=None
        contract=g['get_record'](d,u.org_id,'contracts',rid);data=json.loads(contract.body);data['status']='Assinado';contract.body=json.dumps(data,ensure_ascii=False);contract.updated=utc()
        audit(d,u,u.org_id,'admin.release',{'id':rid});d.commit();return {'ok':True}
    @app.post('/api/sv26/admin/{rid}/reopen')
    def reopen(rid:str,c=Depends(ctx)):
        d,u,_=c;role(u,{'owner','admin','manager'});x=staff_case(d,u,rid);x.released=None;meta(d,x).called=None
        audit(d,u,u.org_id,'admin.reopen',{'id':rid});d.commit();return {'ok':True}
