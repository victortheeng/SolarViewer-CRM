"""Solar financing intake: applicant data encrypted; no automatic bank query or credit decision."""
import io,json,re,uuid
from datetime import date
from decimal import Decimal
from xml.sax.saxutils import escape
from fastapi import Depends,HTTPException,UploadFile,File
from fastapi.responses import Response
from pydantic import BaseModel,Field
from sqlalchemy import Column,String,Text,LargeBinary,select,text
from sqlalchemy.exc import IntegrityError,OperationalError
from commercial_finance import cents,financing_offer

class Applicant(BaseModel):
    cpf:str=Field(min_length=11,max_length=18)
    birthDate:date

class Intake(BaseModel):
    applicants:list[Applicant]=Field(min_length=1,max_length=10)

BANKS=('Banco BV','Santander','Solfácil','Sicredi','Sol Agora')
TERMS=(12,24,36,48,60,72,84,96)
class Term(BaseModel):
    installments:int
    installmentValue:float=Field(gt=0,le=1e9)
class Offer(BaseModel):
    bank:str=Field(max_length=100)
    approvedIndex:int=Field(ge=0,le=9)
    amount:float=Field(gt=0,le=1e9)
    entry:float=Field(default=0,ge=0,le=1e9)
    entryDiscount:float=Field(default=0,ge=0,le=1e9)
    graceDays:int
    terms:list[Term]=Field(min_length=1,max_length=8)
class Choice(BaseModel):
    bank:str
    installments:int
class Review(BaseModel):
    offers:list[Offer]|None=Field(default=None,max_length=5)
    status:str=Field(pattern="^(Em análise|Aprovado|Recusado)$")
    approvedIndex:int|None=Field(default=None,ge=0,le=9)
    approvedName:str=Field(default='',max_length=160)
    entryDiscount:float=Field(default=0,ge=0,le=1e9)
    bank:str=Field(default="",max_length=100)
    amount:float|None=Field(default=None,gt=0,le=1e9)
    installments:int|None=Field(default=None,ge=12,le=84)
    installmentValue:float|None=Field(default=None,gt=0,le=1e9)
    graceDays:int=Field(default=0,ge=0,le=365)
    notes:str=Field(default="",max_length=1500)

class FollowUp(BaseModel):
    reportTitle:str=Field(default='Relatório de financiamento solar',max_length=100)
    yellow:int=Field(default=2,ge=1,le=90)
    red:int=Field(default=5,ge=2,le=180)
    greenColor:str=Field(default='#42ba8c',pattern=r'^#[0-9a-fA-F]{6}$')
    yellowColor:str=Field(default='#eab54d',pattern=r'^#[0-9a-fA-F]{6}$')
    redColor:str=Field(default='#ef6464',pattern=r'^#[0-9a-fA-F]{6}$')

def cpf_digits(value):
    if not re.fullmatch(r'[0-9.\- ]+',value):raise HTTPException(422,"CPF inválido.")
    v=re.sub(r'\D','',value)
    if len(v)!=11 or len(set(v))==1:raise HTTPException(422,"CPF inválido.")
    for n in (9,10):
        digit=(sum(int(v[i])*(n+1-i) for i in range(n))*10)%11
        if int(v[n])!=(0 if digit==10 else digit):raise HTTPException(422,"CPF inválido.")
    return v

def install(app,g):
    Base,R,U=g['Base'],g['Record'],g['User'];ctx=g['context'];role=g['req_role']
    commercial={'owner','admin','manager','seller'}
    reviewers={'owner','admin','administrative'}
    class Case(Base):
        __tablename__='sv431_solar_financing'
        id=Column(String,primary_key=True) # proposal ID, one consolidated credit case per quote
        org_id=Column(String,nullable=False,index=True)
        body=Column(Text,nullable=False)
        applicants=Column(Text,nullable=False)
    class Settings(Base):
        __tablename__='sv433_financing_settings'
        org_id=Column(String,primary_key=True)
        body=Column(Text,nullable=False)
    class Template(Base):
        __tablename__='sv433_financing_template'
        org_id=Column(String,primary_key=True)
        name=Column(String,nullable=False)
        data=Column(LargeBinary,nullable=False)
        variables=Column(Text,nullable=False)
    Base.metadata.create_all(g['engine'])
    def active_case(d,oid,pid):
        row=d.get(Case,pid)
        return bool(row and row.org_id==oid and json.loads(row.body).get('status') in ('Em análise','Aprovado'))
    g['sv449_active_solar_case']=active_case
    def cipher():
        f=g.get('FERNET')
        if not f:raise HTTPException(503,'Configure a criptografia do CRM para armazenar CPFs.')
        return f
    def check_case(d,u,pid,write=False):
        stmt=select(Case).where(Case.id==pid,Case.org_id==u.org_id)
        if write:stmt=stmt.with_for_update()
        row=d.scalar(stmt)
        if not row:raise HTTPException(404,'Solicitação não encontrada.')
        # Administrative staff have explicit access to submitted applications,
        # not general access to proposals. Every commercial role uses the
        # existing author/team scope, including the manager.
        if u.role!='administrative':g['get_record'](d,u.org_id,'proposals',pid)
        return row
    def people(row):
        try:return json.loads(cipher().decrypt(row.applicants.encode()).decode())
        except HTTPException:raise
        except Exception:raise HTTPException(503,'Dados protegidos indisponíveis.') from None
    def view(row,u,detail=False,d=None):
        x=json.loads(row.body);out={**x,'id':row.id};out.pop('previousReviews',None)
        if d is not None:
            snap=g['v17_snapshot'](d,u.org_id,row.id) or {}
            out.update(kwp=snap.get('kwp',0),panels=snap.get('panels',0))
        out['offers']=offers_for(x);out['multiBank']='offers' in x
        if d is not None and x.get('status')=='Aprovado':
            prop=d.scalar(select(R).where(R.org_id==u.org_id,R.kind=='proposals',R.id==row.id))
            lead=d.scalar(select(R).where(R.org_id==u.org_id,R.kind=='leads',R.id==x.get('leadId')))
            out['saleCompleted']=bool(prop and g['sv_cf_is_sold'](d,prop))
            if lead:out['contactPhone']=g['serialize'](lead).get('phone','')
        if detail:
            a=people(row)
            out['applicants']=a if u.role in reviewers else [{'cpf':'***.***.***-'+p['cpf'][-2:]} for p in a]
        elif u.role not in reviewers:out.pop('notes',None)
        return out
    def offers_for(x):
        if 'offers' in x:return x['offers']
        if x.get('status')!='Aprovado' or not x.get('bank'):return []
        return [{k:x.get(k,0) for k in ('bank','approvedIndex','amount','entry','entryDiscount','graceDays')}|{'terms':[{'installments':x.get('installments'),'installmentValue':x.get('installmentValue')}]}]
    def require_choice(d,oid,pid):
        row=d.scalar(select(Case).where(Case.id==pid,Case.org_id==oid))
        if row:
            x=json.loads(row.body)
            if x.get('offers') and not x.get('selectedOffer'):
                raise HTTPException(409,'Selecione o banco e o parcelamento escolhido pelo cliente antes de registrar a venda.')
    g['sv444_require_finance_choice']=require_choice
    def contract_prefill(d,oid,pid,client_name):
        row=d.scalar(select(Case).where(Case.id==pid,Case.org_id==oid))
        if not row:return {}
        x=json.loads(row.body)
        if x.get('status')!='Aprovado' or ' '.join(x.get('approvedName','').casefold().split())!=' '.join(client_name.casefold().split()):return {}
        a=people(row)[x['approvedIndex']]
        return {'cpf':a['cpf'],'birthDate':a.get('birthDate','')}
    g['sv432_contract_prefill']=contract_prefill
    def setting_view(d,oid):
        row=d.get(Settings,oid)
        prefs=FollowUp.model_validate_json(row.body) if row else FollowUp()
        template=d.get(Template,oid)
        return {**prefs.model_dump(),'template':{'name':template.name,'variables':json.loads(template.variables)} if template else None}
    @app.get('/api/solar-financing-settings')
    def settings(c=Depends(ctx)):
        d,u,_=c;role(u,commercial|reviewers)
        return setting_view(d,u.org_id)
    @app.put('/api/solar-financing-settings')
    def save_settings(b:FollowUp,c=Depends(ctx)):
        d,u,_=c;role(u,{'owner','admin'})
        if b.yellow>=b.red:raise HTTPException(422,'O prazo crítico deve ser maior que o prazo de atenção.')
        d.merge(Settings(org_id=u.org_id,body=b.model_dump_json()));g['add_audit'](d,u,u.org_id,'solar_financing.settings',{});d.commit()
        return setting_view(d,u.org_id)
    @app.post('/api/solar-financing-settings/template')
    async def upload_template(file:UploadFile=File(...),c=Depends(ctx)):
        from contract_docx_v287 import TemplateError,template_keys
        from contract_pdf_v290 import pdf_template_keys
        d,u,_=c;role(u,{'owner','admin'})
        name=(file.filename or '').replace(chr(92),'/').split('/')[-1][:180]
        if not name.lower().endswith(('.pdf','.docx')):raise HTTPException(422,'Selecione um PDF preenchível ou DOCX com variáveis.')
        raw=await file.read(5*1024*1024+1)
        if len(raw)>5*1024*1024:raise HTTPException(413,'O modelo deve ter até 5 MB.')
        try:keys=pdf_template_keys(raw) if name.lower().endswith('.pdf') else template_keys(raw)
        except TemplateError as e:raise HTTPException(422,str(e)) from None
        allowed={'empresa','cliente','proposta','titular','cpf','data_nascimento','banco','valor_proposta','valor_financiado','desconto_entrada','entrada','parcelas','valor_parcela','carencia','responsavel','data','observacoes'}
        if not keys or set(keys)-allowed:raise HTTPException(422,'Variáveis desconhecidas: '+', '.join(sorted(set(keys)-allowed)[:10]))
        d.merge(Template(org_id=u.org_id,name=name,data=cipher().encrypt(raw),variables=json.dumps(keys,ensure_ascii=False)))
        g['add_audit'](d,u,u.org_id,'solar_financing.template',{});d.commit();return setting_view(d,u.org_id)
    @app.delete('/api/solar-financing-settings/template')
    def remove_template(c=Depends(ctx)):
        d,u,_=c;role(u,{'owner','admin'});row=d.get(Template,u.org_id)
        if row:d.delete(row);g['add_audit'](d,u,u.org_id,'solar_financing.template_removed',{});d.commit()
        return setting_view(d,u.org_id)
    @app.get('/api/solar-financing')
    def queue(c=Depends(ctx)):
        d,u,_=c;role(u,reviewers)
        visible=None if u.role=='administrative' else set(d.scalars(select(R.id).where(R.org_id==u.org_id,R.kind=='proposals')))
        return [view(row,u,d=d) for row in d.scalars(select(Case).where(Case.org_id==u.org_id)) if visible is None or row.id in visible]
    @app.get('/api/solar-financing/dashboard-summary')
    def dashboard_summary(c=Depends(ctx)):
        d,u,_=c;role(u,commercial);g['read_kind']('proposals',u)
        proposals={r.id:r for r in d.scalars(select(R).where(R.org_id==u.org_id,R.kind=='proposals'))}
        out=[]
        for r in d.scalars(select(Case).where(Case.org_id==u.org_id)):
            if r.id not in proposals:continue
            try:g['get_record'](d,u.org_id,'proposals',r.id)
            except HTTPException as e:
                if e.status_code in (403,404):continue
                raise
            x=json.loads(r.body)
            out.append({'id':r.id,'status':x.get('status'),'saleCompleted':bool(g['sv_cf_is_sold'](d,proposals[r.id]))})
        return out
    @app.get('/api/solar-financing/{pid}')
    def detail(pid:str,c=Depends(ctx)):
        d,u,_=c;role(u,commercial|reviewers)
        return view(check_case(d,u,pid),u,True,d)
    @app.post('/api/solar-financing/{pid}',status_code=201)
    def submit(pid:str,b:Intake,c=Depends(ctx)):
        d,u,_=c;role(u,commercial)
        p=g['get_record'](d,u.org_id,'proposals',pid)
        snap=g['v17_snapshot'](d,u.org_id,pid)
        if not snap or snap.get('externalService') or snap.get('proposalType')=='services' or snap.get('commercialVersion')!=2:raise HTTPException(422,'Selecione uma proposta solar vinculada ao cliente.')
        if g['sv_cf_is_sold'](d,p):raise HTTPException(409,'Venda já concluída.')
        row=d.scalar(select(Case).where(Case.id==pid,Case.org_id==u.org_id).with_for_update())
        if g['sv_cf_active_financing'](d,u.org_id,pid):raise HTTPException(409,'Já existe crédito aprovado para esta proposta.')
        f=cipher();a=[{'birthDate':x.birthDate.isoformat(),'cpf':cpf_digits(x.cpf)} for x in b.applicants]
        if any(x.birthDate>=date.today() or x.birthDate.year<1900 for x in b.applicants) or len({x['cpf'] for x in a})!=len(a):raise HTTPException(422,'Informe datas de nascimento válidas e CPFs distintos.')
        if row:
            x=json.loads(row.body)
            if x['status']=='Aprovado':raise HTTPException(409,'A aprovação registrada deve ser preservada.')
            old=people(row);known={p['cpf']:p for p in old}
            if any(p['cpf'] in known and known[p['cpf']]['birthDate']!=p['birthDate'] for p in a):raise HTTPException(422,'Confira a data de nascimento do solicitante já cadastrado.')
            added=[p for p in a if p['cpf'] not in known]
            if not added and x['status']!='Recusado':raise HTTPException(409,'Solicitante já cadastrado nesta análise.')
            combined=old+added
            if len(combined)>10:raise HTTPException(422,'Até 10 solicitantes por proposta.')
            if x['status']=='Recusado':
                x.setdefault('previousReviews',[]).append({k:x.get(k) for k in ('status','notes','reviewedBy','updated')})
                x.update(status='Em análise',notes='')
            x.update(applicantCount=len(combined),updated=g['utc']().isoformat()+'Z')
            row.body=json.dumps(x,ensure_ascii=False);row.applicants=f.encrypt(json.dumps(combined,ensure_ascii=False).encode()).decode()
            g['add_audit'](d,u,u.org_id,'solar_financing.resubmit',{'proposalId':pid,'addedCount':len(added)});d.commit()
            return view(row,u)
        lead=json.loads(g['get_record'](d,u.org_id,'leads',snap['leadId']).body)
        total,_=financing_offer(snap,g['v236_quote_rules'](d,u.org_id))
        x={'proposalId':pid,'leadId':snap['leadId'],'clientName':lead.get('name','Cliente'),'sellerName':u.name,'submittedBy':u.id,'requestedAmount':float(total),'applicantCount':len(a),'status':'Em análise','created':g['utc']().isoformat()+'Z','notes':''}
        row=Case(id=pid,org_id=u.org_id,body=json.dumps(x,ensure_ascii=False),applicants=f.encrypt(json.dumps(a,ensure_ascii=False).encode()).decode());d.add(row)
        try:d.flush()
        except IntegrityError:d.rollback();raise HTTPException(409,'Solicitação já cadastrada.') from None
        g['add_audit'](d,u,u.org_id,'solar_financing.submit',{'proposalId':pid});d.commit()
        return view(row,u)
    @app.patch('/api/solar-financing/{pid}')
    def review(pid:str,b:Review,c=Depends(ctx)):
        d,u,_=c;role(u,reviewers);row=check_case(d,u,pid,True);x=json.loads(row.body)
        if x['status']=='Aprovado' and (b.offers is None or b.status!='Aprovado' or 'offers' not in x):raise HTTPException(409,'Aprovação registrada; preserve o histórico financeiro.')
        p=g['get_record'](d,u.org_id,'proposals',pid)
        if g['sv_cf_is_sold'](d,p):raise HTTPException(409,'Venda já concluída.')
        if b.status=='Aprovado' and b.offers is not None:
            if not b.offers:raise HTTPException(422,'Informe ao menos um banco aprovado.')
            if len({o.bank for o in b.offers})!=len(b.offers):raise HTTPException(422,'Não repita bancos.')
            applicants=people(row);total=cents(x['requestedAmount']);offers=[]
            for o in b.offers:
                if o.bank not in BANKS or o.approvedIndex>=len(applicants) or o.graceDays not in (30,60,90,120):raise HTTPException(422,'Confira banco, titular e carência.')
                amount,entry,discount=map(cents,(o.amount,o.entry,o.entryDiscount))
                if amount<=0 or discount>entry or amount+entry!=total:raise HTTPException(422,'Crédito e entrada prevista devem somar o valor da proposta; desconto não pode superar a entrada.')
                if len({t.installments for t in o.terms})!=len(o.terms) or any(t.installments not in TERMS or cents(t.installmentValue)<=0 for t in o.terms):raise HTTPException(422,'Confira os parcelamentos.')
                offers.append({'bank':o.bank,'approvedIndex':o.approvedIndex,'amount':float(amount),'entry':float(entry-discount),'entryDiscount':float(discount),'graceDays':o.graceDays,'terms':[{'installments':t.installments,'installmentValue':float(cents(t.installmentValue))} for t in sorted(o.terms,key=lambda t:t.installments)]})
            active=g['sv_cf_active_financing'](d,u.org_id,pid)
            if active and active.id!=x.get('financingId'):raise HTTPException(409,'Já existe crédito registrado para esta proposta.')
            selected=x.get('selectedOffer')
            if selected:
                old=next((o for o in x.get('offers',[]) if o['bank']==selected['bank']),None)
                new=next((o for o in offers if o['bank']==selected['bank']),None)
                if old!=new:raise HTTPException(409,'Preserve a condição selecionada pelo vendedor.')
            now=g['utc']().isoformat()+'Z'
            x.update(status='Aprovado',offers=offers,notes=b.notes.strip(),reviewedBy=u.name,updated=now,approvedAt=x.get('approvedAt') or now)
            row.body=json.dumps(x,ensure_ascii=False)
            g['sv_cf_sync_pipeline'](d,u,{'leadId':x['leadId'],'status':'Aprovado'})
            g['add_audit'](d,u,u.org_id,'solar_financing.review',{'proposalId':pid,'status':'Aprovado','bankCount':len(offers)});d.commit()
            return view(row,u,True,d)
        x.update(status=b.status,notes=b.notes.strip(),reviewedBy=u.name,updated=g['utc']().isoformat()+'Z')
        if b.status=='Aprovado':
            a=people(row)
            if b.approvedIndex is None or b.approvedIndex>=len(a) or not b.bank.strip() or b.amount is None or b.installments is None or b.installmentValue is None:raise HTTPException(422,'Informe titular, banco, valor aprovado e parcelas.')
            sale=cents(x['requestedAmount']);amount=cents(b.amount);discount=cents(b.entryDiscount)
            if not 0<amount<=sale or discount>sale-amount:raise HTTPException(422,'Confira o crédito e o desconto sobre a entrada.')
            if b.installments not in (12,24,36,48,60,72,84):raise HTTPException(422,'Selecione um prazo de 12 a 84 parcelas.')
            approved_name=' '.join(b.approvedName.split()) or a[b.approvedIndex].get('name','')
            # Older integrations may still supply a name; it is no longer required.
            sale-=discount
            if g['sv_cf_active_financing'](d,u.org_id,pid):raise HTTPException(409,'Já existe crédito registrado para esta proposta.')
            x.update(approvedIndex=b.approvedIndex,approvedName=approved_name,entryDiscount=float(discount),approvedAt=g['utc']().isoformat()+'Z',bank=b.bank.strip(),amount=float(amount),entry=float(sale-amount),installments=b.installments,installmentValue=float(cents(b.installmentValue)),graceDays=b.graceDays)
            # Pre-sale credit only: financial receivables are generated by the
            # existing sale handoff, never by the credit analysis itself.
            fin={'name':'Financiamento — '+x['clientName'],'leadId':x['leadId'],'proposalId':pid,'saleAmount':float(sale),'amount':float(amount),'entry':float(sale-amount),'bank':x['bank'],'installments':x['installments'],'rate':None,'status':'Aprovado','notes':'Aprovação registrada pelo administrativo.'}
            r=R(id=str(uuid.uuid4()),org_id=u.org_id,kind='financings',body=json.dumps(fin,ensure_ascii=False));d.add(r);d.flush();x['financingId']=r.id
            g['sv_cf_sync_pipeline'](d,u,fin)
        elif b.status=='Recusado':
            g['sv_cf_sync_pipeline'](d,u,{'leadId':x['leadId'],'status':'Recusado'})
        row.body=json.dumps(x,ensure_ascii=False)
        g['add_audit'](d,u,u.org_id,'solar_financing.review',{'proposalId':pid,'status':b.status});d.commit()
        return view(row,u,True,d)
    @app.post('/api/solar-financing/{pid}/choose')
    def choose(pid:str,b:Choice,c=Depends(ctx)):
        d,u,_=c;role(u,commercial)
        try:
            if d.get_bind().dialect.name=='postgresql':
                d.execute(text("SET LOCAL lock_timeout = '5s'"))
                d.execute(text("SET LOCAL statement_timeout = '12s'"))
            return choose_condition(d,u,pid,b)
        except OperationalError as e:
            d.rollback()
            code=getattr(e.orig,'sqlstate',None) or getattr(e.orig,'pgcode',None)
            if code in ('55P03','57014','40P01','40001') or 'database is locked' in str(e.orig).lower():
                raise HTTPException(409,'A confirmação está ocupada. Tente novamente em instantes.') from None
            raise
    def choose_condition(d,u,pid,b):
        p=g['get_record'](d,u.org_id,'proposals',pid,for_update=True)
        row=check_case(d,u,pid,True);x=json.loads(row.body)
        if g['sv_cf_is_sold'](d,p) or x.get('status')!='Aprovado' or not x.get('offers'):raise HTTPException(409,'Condição indisponível para seleção.')
        offer=next((o for o in x['offers'] if o['bank']==b.bank),None)
        term=next((t for t in offer['terms'] if t['installments']==b.installments),None) if offer else None
        if not term:raise HTTPException(422,'Selecione uma condição aprovada.')
        r=g['sv_cf_active_financing'](d,u.org_id,pid)
        if r and (r.id!=x.get('financingId') or json.loads(r.body).get('transactionId') or g['sv_cf_state'](d,u.org_id,'financings',json.loads(r.body))=='Liberado'):raise HTTPException(409,'Crédito já vinculado; preserve o histórico financeiro.')
        fin={'name':'Financiamento — '+x['clientName'],'leadId':x['leadId'],'proposalId':pid,'saleAmount':float(cents(offer['amount'])+cents(offer['entry'])),'amount':offer['amount'],'entry':offer['entry'],'bank':offer['bank'],'installments':term['installments'],'rate':None,'status':'Aprovado','notes':'Condição selecionada pelo vendedor.'}
        if r and x.get('selectedOffer')==b.model_dump():
            out=view(row,u,True,d);d.commit();return out
        if r:r.body=json.dumps(fin,ensure_ascii=False)
        else:
            r=R(id=str(uuid.uuid4()),org_id=u.org_id,kind='financings',body=json.dumps(fin,ensure_ascii=False));d.add(r);d.flush()
        x.update({k:offer[k] for k in ('approvedIndex','bank','amount','entry','entryDiscount','graceDays')},**term,selectedOffer=b.model_dump(),financingId=r.id)
        row.body=json.dumps(x,ensure_ascii=False)
        # Approval already advanced the lead; choosing a term must not rewrite or lock the lead again.
        g['add_audit'](d,u,u.org_id,'solar_financing.choose',{'proposalId':pid,'bank':b.bank,'installments':b.installments})
        out=view(row,u,True,d);d.commit()
        return out
    def commercial_report(d,oid,pid):
        row=d.scalar(select(Case).where(Case.id==pid,Case.org_id==oid))
        if not row:return None
        x=json.loads(row.body)
        if x.get('status')!='Aprovado':return None
        from financing_report_v444 import make_report
        snap=g['v17_snapshot'](d,oid,pid) or {}
        return make_report(x,offers_for(x),snap,g['v16_brand'](d,oid),d.get(g['Org'],oid).name,setting_view(d,oid)['reportTitle'])
    def append_report(d,oid,pid,raw):
        report=commercial_report(d,oid,pid)
        if not report:return raw
        from pypdf import PdfWriter
        writer=PdfWriter();writer.append(io.BytesIO(raw));writer.append(io.BytesIO(report))
        buf=io.BytesIO();writer.write(buf);return buf.getvalue()
    g['sv444_append_finance']=append_report
    @app.get('/api/solar-financing/{pid}/proposal')
    def linked_proposal(pid:str,c=Depends(ctx)):
        d,u,_=c;role(u,commercial|reviewers);check_case(d,u,pid)
        p=d.scalar(select(R).where(R.org_id==u.org_id,R.kind=='proposals',R.id==pid))
        if not p:raise HTTPException(404,'Proposta não encontrada.')
        raw=g['v238_pdf_bytes'](d,p);d.commit()
        return Response(raw,media_type='application/pdf',headers={'Content-Disposition':'inline; filename="proposta.pdf"','Cache-Control':'private, no-store'})
    @app.get('/api/solar-financing/{pid}/report')
    def report(pid:str,internal:bool=False,c=Depends(ctx)):
        d,u,_=c;role(u,commercial|reviewers);row=check_case(d,u,pid)
        if not internal or 'offers' in json.loads(row.body):
            pdf=commercial_report(d,u.org_id,pid)
            if not pdf:raise HTTPException(409,'Registre a aprovação para emitir o relatório.')
            return Response(pdf,media_type='application/pdf',headers={'Content-Disposition':'inline; filename="financiamento-solar.pdf"','Cache-Control':'no-store','X-Content-Type-Options':'nosniff'})
        role(u,reviewers)
        x=json.loads(row.body)
        if x['status']!='Aprovado':raise HTTPException(409,'Registre a aprovação para emitir o relatório.')
        a=people(row)[x['approvedIndex']]
        from reportlab.lib import colors
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import ParagraphStyle
        from reportlab.platypus import SimpleDocTemplate,Paragraph,Spacer,Table,TableStyle
        brand=g['v16_brand'](d,u.org_id);org=d.get(g['Org'],u.org_id)
        color=brand.get('color','#4B287D');color=color if re.fullmatch(r'#[0-9a-fA-F]{6}',str(color)) else '#4B287D'
        primary=colors.HexColor(color)
        title=ParagraphStyle('title',fontSize=19,leading=24,textColor=primary)
        body=ParagraphStyle('body',fontSize=10,leading=15)
        currency=lambda v:'R$ '+f'{float(v):,.2f}'.replace(',','_').replace('.',',').replace('_','.')
        model=d.get(Template,u.org_id)
        if model:
            from contract_docx_v287 import TemplateError,make_pdf
            from contract_pdf_v290 import fill_pdf
            vals={'empresa':brand.get('displayName') or org.name,'cliente':x['clientName'],'proposta':pid,'titular':x['approvedName'],'cpf':a['cpf'],'data_nascimento':a.get('birthDate',''),'banco':x['bank'],'valor_proposta':currency(x['requestedAmount']),'valor_financiado':currency(x['amount']),'desconto_entrada':currency(x.get('entryDiscount',0)),'entrada':currency(x['entry']),'parcelas':str(x['installments']),'valor_parcela':currency(x['installmentValue']),'carencia':str(x['graceDays']),'responsavel':x['reviewedBy'],'data':x['updated'][:10],'observacoes':x['notes']}
            try:
                raw=cipher().decrypt(model.data);values={k:str(vals[k] or '') for k in json.loads(model.variables)}
                pdf=fill_pdf(raw,values) if model.name.lower().endswith('.pdf') else make_pdf(raw,values)
            except TemplateError as e:raise HTTPException(422,str(e)) from None
            return Response(pdf,media_type='application/pdf',headers={'Content-Disposition':'inline; filename="financiamento-solar.pdf"','Cache-Control':'no-store','X-Content-Type-Options':'nosniff'})
        fields=[('Cliente',x['clientName']),('Proposta',pid),('Titular aprovado',x['approvedName']),('CPF',a['cpf']),('Data de nascimento',a.get('birthDate','—')),('Banco',x['bank']),('Valor da proposta',currency(x['requestedAmount'])),('Valor financiado',currency(x['amount'])),('Desconto na entrada',currency(x.get('entryDiscount',0))),('Entrada',currency(x['entry'])),('Parcelas',f"{x['installments']} × {currency(x['installmentValue'])}"),('Carência',str(x['graceDays'])+' dias'),('Responsável',x['reviewedBy']),('Data',x['updated'][:10]),('Observações',x['notes'] or '—')]
        table=Table([[Paragraph(escape(k),body),Paragraph(escape(str(v)),body)] for k,v in fields],colWidths=[145,350])
        table.setStyle(TableStyle([('ROWBACKGROUNDS',(0,0),(-1,-1),[colors.HexColor('#F3F4F6'),colors.white]),('VALIGN',(0,0),(-1,-1),'TOP'),('TOPPADDING',(0,0),(-1,-1),8),('BOTTOMPADDING',(0,0),(-1,-1),8)]))
        buf=io.BytesIO();SimpleDocTemplate(buf,pagesize=A4,rightMargin=50,leftMargin=50,topMargin=45,bottomMargin=45).build([Paragraph(escape(brand.get('displayName') or org.name),body),Spacer(1,12),Paragraph(escape(setting_view(d,u.org_id)['reportTitle'].strip() or 'Relatório de financiamento solar'),title),Spacer(1,18),table,Spacer(1,14),Paragraph('Registro interno das condições informadas pela instituição financeira. Não substitui o contrato bancário nem representa liberação automática de crédito.',body)])
        return Response(buf.getvalue(),media_type='application/pdf',headers={'Content-Disposition':'inline; filename="financiamento-solar.pdf"','Cache-Control':'no-store','X-Content-Type-Options':'nosniff'})
