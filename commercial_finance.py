"""Commercial finance: existing ledger is the source of truth; no bank transfer is initiated."""
import json
from decimal import Decimal, ROUND_HALF_UP
from fastapi import Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import Column, String, Text, select
from sqlalchemy.exc import IntegrityError
from stability_v19 import payment_state
from module_summary import norm

def cents(value):
    return Decimal(str(value or 0)).quantize(Decimal('.01'),rounding=ROUND_HALF_UP)

def financing_offer(snapshot, rules):
    price=cents(snapshot['price'])
    if snapshot.get('financeSurchargeApplied') or (snapshot.get('pricingMode')=='finance' and not snapshot.get('financePending')):return price,Decimal(0)
    surcharge=cents(max(Decimal(0),price-cents(snapshot.get('equipmentTotal')))*Decimal(str(rules.financeServicePct))/100)
    return price+surcharge,surcharge

def financing_parts(snapshot, rules):
    """Return actual business principal, not the sum of customer loan installments."""
    if snapshot.get('pricingMode')!='finance' or snapshot.get('deferredFinance'):
        return None
    price=cents(snapshot['price'])
    modern=snapshot.get('commercialVersion')==2
    if not modern:
        # Legacy snapshots did not freeze the bank and financing terms separately.
        # Do not reconstruct historical terms from today's settings.
        return None
    entry=cents(snapshot.get('entry'))
    if not 0<=entry<price:
        raise HTTPException(422,'Entrada do financiamento inválida.')
    return {'saleAmount':float(price),'entry':float(entry),'amount':float(price-entry),
            'bank':snapshot.get('bank') or '', 'installments':snapshot.get('bankMonths'),
            'rate':snapshot.get('bankRate')}

class CommissionRule(BaseModel):
    sellerId:str=Field(min_length=1,max_length=160)
    mode:str=Field(pattern='^(percent|fixed|default)$')
    value:float=Field(default=0,ge=0,le=1e9)
    releaseAfterReceipt:bool=False

class BankInput(BaseModel):
    name:str=Field(min_length=1,max_length=80)

class FinancingState(BaseModel):
    status:str=Field(pattern='^(Pendente|Em análise|Aprovado|Recusado|Cancelado)$')

def install(app,g):
    Base,R=g['Base'],g['Record'];ctx=g['context'];role=g['req_role']
    audit=g['add_audit'];serial=g['serialize'];utc=g['utc'];get=g['get_record']
    managers={'owner','admin','manager'}
    class Rule(Base):
        __tablename__='sv_commercial_finance_rules'
        id=Column(String,primary_key=True)
        org_id=Column(String,nullable=False,index=True)
        body=Column(Text,nullable=False)
    class Bank(Base):
        __tablename__='sv_commercial_finance_banks'
        id=Column(String,primary_key=True)
        org_id=Column(String,nullable=False,index=True)
        name=Column(String(80),nullable=False)
    Base.metadata.create_all(g['engine'])
    def rules(d,oid):
        return [json.loads(r.body) for r in d.scalars(select(Rule).where(Rule.org_id==oid))]
    def rule_for(d,oid,seller):
        return next((x for x in rules(d,oid) if x['sellerId']==seller),None)
    g['sv_cf_rule_for']=rule_for
    def find_tx(d,oid,x):
        tid=x.get('transactionId')
        if not tid:return None
        r=d.scalar(select(R).where(R.org_id==oid,R.kind=='transactions',R.id==tid))
        return serial(r) if r else None
    def state(d,oid,kind,x):
        tx=find_tx(d,oid,x)
        if tx:
            paid=payment_state(tx)
            if paid=='paid':return 'Pago' if kind=='commissions' else 'Liberado'
            if paid=='cancelled':return 'Cancelado'
            if kind=='commissions':return 'Liberada'
        s=norm(x.get('status'))
        if s in ('cancelado','cancelada','estornado','estornada'):return 'Cancelado'
        if kind=='commissions':
            if s in ('pago','paga','quitado','quitada'):return 'Pago'
            if s=='liberada' and not x.get('transactionId'):return 'Pendente'
            return 'Pendente'
        if s in ('liberado','liberada','recebido','recebida'):return 'Liberado'
        if s in ('recusado','reprovado','recusada','reprovada'):return 'Recusado'
        if s in ('aprovado','aprovada'):return 'Aprovado'
        if s=='em analise':return 'Em análise'
        return 'Pendente'
    g['sv_cf_state']=state
    def add(d,oid,kind,body):
        r=R(org_id=oid,kind=kind,body=json.dumps(body,ensure_ascii=False))
        d.add(r);d.flush();return r
    def write(r,x):
        r.body=json.dumps(x,ensure_ascii=False);r.updated=utc()
    def lock(d,oid,kind,rid):
        r=d.scalar(select(R).where(R.org_id==oid,R.kind==kind,R.id==rid).with_for_update())
        if not r:raise HTTPException(404,'Registro não encontrado.')
        return r
    @app.get('/api/v23/commercial-finance/rules')
    def list_rules(c=Depends(ctx)):
        d,u,_=c;role(u,managers)
        people=[{'id':x.id,'name':x.name} for x in d.scalars(select(g['User']).where(g['User'].org_id==u.org_id,g['User'].active=='true',g['User'].role.in_(('seller','manager','admin','owner'))))]
        if u.role=='manager':
            allowed=g['sv351_members'](d,u);people=[p for p in people if p['id'] in allowed]
        names={p['name'] for p in people}
        return {'rules':[r for r in rules(d,u.org_id) if r['sellerId'] in names],'staff':people,'defaultPct':g['v23_prefs'](d,u.org_id).commissionPct}
    @app.put('/api/v23/commercial-finance/rules')
    def save_rule(b:CommissionRule,c=Depends(ctx)):
        d,u,_=c;role(u,managers)
        if b.mode=='percent' and b.value>100:raise HTTPException(422,'Percentual máximo de 100%.')
        staff=d.scalar(select(g['User']).where(g['User'].org_id==u.org_id,g['User'].active=='true',g['User'].name==b.sellerId))
        if not staff or (u.role=='manager' and staff.id not in g['sv351_members'](d,u)):raise HTTPException(422,'Selecione um vendedor ativo da sua equipe.')
        import hashlib
        key=hashlib.sha256((u.org_id+'|'+b.sellerId).encode()).hexdigest()
        d.merge(Rule(id=key,org_id=u.org_id,body=b.model_dump_json()))
        audit(d,u,u.org_id,'commission.rule',{'seller':b.sellerId});d.commit()
        return b
    def active_financing(d,oid,pid,exclude=None):
        found=[]
        for r in d.scalars(select(R).where(R.org_id==oid,R.kind=='financings')):
            x=json.loads(r.body)
            if r.id!=exclude and x.get('proposalId')==pid and state(d,oid,'financings',x) not in ('Cancelado','Recusado'):
                found.append(r)
        if len(found)>1:raise HTTPException(409,'Há mais de um crédito ativo para a proposta. Regularize antes de continuar.')
        return found[0] if found else None
    g['sv_cf_active_financing']=active_financing
    def prepare_financing(d,u,x,exclude=None):
        if not x.get('proposalId') or x.get('transactionId'):return
        p=lock(d,u.org_id,'proposals',x['proposalId'])
        if g['sv_cf_is_sold'](d,p):raise HTTPException(409,'Venda já encaminhada ao financeiro. Utilize o registro existente.')
        snap=g['v17_snapshot'](d,u.org_id,p.id)
        if not snap or snap.get('externalService') or snap.get('commercialVersion')!=2:raise HTTPException(422,'Vincule uma proposta comercial válida.')
        if x.get('leadId') and x['leadId']!=snap['leadId']:raise HTTPException(422,'Proposta de outro cliente.')
        x['leadId']=snap['leadId']
        sale,surcharge=financing_offer(snap,g['v236_quote_rules'](d,u.org_id))
        if exclude and x.get('financeServiceSurcharge') is not None:
            surcharge=cents(x['financeServiceSurcharge']);sale=cents(snap['price'])+surcharge
        principal=cents(x.get('amount'))
        if not 0<principal<=sale or not str(x.get('bank') or '').strip():raise HTTPException(422,'Informe banco e crédito maior que zero e até o valor da proposta.')
        x.update(saleAmount=float(sale),entry=float(sale-principal),amount=float(principal),financeServiceSurcharge=float(surcharge))
        if state(d,u.org_id,'financings',x) not in ('Cancelado','Recusado') and active_financing(d,u.org_id,p.id,exclude):raise HTTPException(409,'Já existe solicitação de crédito ativa para esta proposta.')
    g['sv_cf_prepare_financing']=prepare_financing
    def sync_pipeline(d,u,x):
        if x.get('leadId') and x.get('status') in ('Aprovado','Recusado'):
            lead=get(d,u.org_id,'leads',x['leadId']);ld=json.loads(lead.body)
            if ld.get('stage') not in ('Fechado','Ganho','Venda fechada','Perdido'):
                ld.update(stage='Negociação',pipelinePhase='finance-approved' if x['status']=='Aprovado' else 'finance-rejected')
                write(lead,ld)
    g['sv_cf_sync_pipeline']=sync_pipeline
    @app.get('/api/v23/commercial-finance/banks')
    def list_banks(c=Depends(ctx)):
        d,u,_=c;role(u,managers)
        return [{'id':r.id,'name':r.name} for r in d.scalars(select(Bank).where(Bank.org_id==u.org_id).order_by(Bank.name))]
    @app.post('/api/v23/commercial-finance/banks',status_code=201)
    def save_bank(b:BankInput,c=Depends(ctx)):
        d,u,_=c;role(u,managers)
        name=' '.join(b.name.split())
        if not name:raise HTTPException(422,'Informe o nome da instituição.')
        import hashlib
        key=hashlib.sha256((u.org_id+'|'+norm(name)).encode()).hexdigest()
        r=d.get(Bank,key)
        if not r:
            r=Bank(id=key,org_id=u.org_id,name=name);d.add(r)
            audit(d,u,u.org_id,'financing.bank',{'id':key});d.commit()
        return {'id':r.id,'name':r.name}
    @app.get('/api/v23/commercial-finance/{kind}')
    def workspace(kind:str,c=Depends(ctx)):
        d,u,_=c;role(u,managers)
        if kind not in ('commissions','financings'):raise HTTPException(404,'Módulo não encontrado.')
        leads={r.id:json.loads(r.body).get('name','') for r in d.scalars(select(R).where(R.org_id==u.org_id,R.kind=='leads'))}
        rows=[]
        for r in d.scalars(select(R).where(R.org_id==u.org_id,R.kind==kind).order_by(R.created.desc())):
            x=serial(r);tx=find_tx(d,u.org_id,x)
            rows.append({**x,'clientName':leads.get(x.get('leadId'),'') or x.get('name',''),
                         'state':state(d,u.org_id,kind,x),
                         'transaction':tx})
        return {'rows':rows,'defaultPct':g['v23_prefs'](d,u.org_id).commissionPct}
    def release_commission(d,oid,r,u=None):
        """Libera a comissão e cria a conta a pagar. Usada pelo botão e pela liberação automática do financeiro."""
        rid=r.id;x=json.loads(r.body)
        st=state(d,oid,'commissions',x)
        if x.get('transactionId'):
            if not find_tx(d,oid,x):raise HTTPException(409,'Lançamento vinculado não encontrado. Revise o histórico.')
            return x['transactionId']
        if st!='Pendente' or cents(x.get('amount'))<=0:raise HTTPException(409,'Somente comissão pendente com valor positivo pode ser liberada.')
        if x.get('releaseAfterReceipt'):
            pid=x.get('proposalId')
            if not pid:raise HTTPException(409,'Comissão sem proposta vinculada.')
            receipts=[json.loads(z.body) for z in d.scalars(select(R).where(R.org_id==oid,R.kind=='transactions'))]
            receipts=[z for z in receipts if z.get('proposalId')==pid and z.get('type')=='Entrada' and payment_state(z)!='cancelled']
            if not receipts or any(payment_state(z)!='paid' for z in receipts):raise HTTPException(409,'Aguarde o recebimento integral da venda.')
            sale=cents(x.get('saleAmount'))
            if sale and sum((cents(z.get('amount')) for z in receipts),Decimal(0))<sale:raise HTTPException(409,'Recebimentos abaixo do valor da venda.')
        body={'name':x['name'],'type':'Saída','amount':float(cents(x['amount'])),'category':'Comissão','status':'Previsto','paid':False,'commissionId':rid}
        for key in ('leadId','proposalId','due'):
            if x.get(key):body[key]=x[key]
        import uuid
        tx=R(id=str(uuid.uuid5(uuid.NAMESPACE_URL,'solarviewer:commission:'+oid+':'+rid)),org_id=oid,kind='transactions',body=json.dumps(body,ensure_ascii=False))
        d.add(tx);d.flush()
        x.update(transactionId=tx.id,status='Liberada',releasedOn=g['business_day']())
        write(r,x);audit(d,u,oid,'commission.release',{'id':rid,'transactionId':tx.id});return tx.id
    g['sv_cf_release']=release_commission
    @app.post('/api/v23/commercial-finance/commissions/{rid}/release')
    def release(rid:str,c=Depends(ctx)):
        d,u,_=c;role(u,managers)
        r=lock(d,u.org_id,'commissions',rid)
        try:release_commission(d,u.org_id,r,u)
        except IntegrityError:
            d.rollback();raise HTTPException(409,'Liberação concorrente. Atualize a página.') from None
        d.commit();return serial(r)
    @app.post('/api/v23/commercial-finance/financings/{rid}/status')
    def finance_status(rid:str,b:FinancingState,c=Depends(ctx)):
        d,u,_=c;role(u,managers)
        r=lock(d,u.org_id,'financings',rid);x=json.loads(r.body)
        if state(d,u.org_id,'financings',x)=='Liberado':raise HTTPException(409,'Crédito já recebido; preserve o histórico.')
        if x.get('transactionId') and b.status in ('Recusado','Cancelado'):
            raise HTTPException(409,'Crédito de venda fechada: regularize a venda e o recebimento no financeiro.')
        x['status']=b.status
        prepare_financing(d,u,x,r.id)
        write(r,x);sync_pipeline(d,u,x)
        audit(d,u,u.org_id,'financing.status',{'id':rid,'status':b.status});d.commit();return serial(r)
    def settled(d,u,tx,x):
        for key,kind,target in [('commissionId','commissions','Pago'),('financingId','financings','Liberado')]:
            if not x.get(key):continue
            r=get(d,u.org_id,kind,x[key]);body=json.loads(r.body)
            if body.get('transactionId')!=tx.id:raise HTTPException(409,'Vínculo financeiro inconsistente.')
            body.update(status=target,settledOn=x['settledOn']);write(r,body)
    g['sv_cf_settled']=settled
