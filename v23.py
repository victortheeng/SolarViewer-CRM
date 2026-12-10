"""Commercial follow-ups and compact cash management. Existing records remain intact."""
import json,csv,io
from datetime import date,datetime,timedelta
from fastapi import Depends,HTTPException
from fastapi.responses import Response
from pydantic import BaseModel,Field
from sqlalchemy import Column,String,Text,select
from stability_v19 import cashflow,payment_state
from module_summary import norm

class FinanceSettlement(BaseModel):
    settledOn:date
    method:str=Field(default='',max_length=100)
    bankAccount:str=Field(default='',max_length=100)
class FinanceSplit(BaseModel):
    count:int=Field(ge=1,le=120)
    firstDue:date
    entry:float=Field(default=0,ge=0,le=1e9)
    entryDue:date|None=None
    entryMethod:str=Field(default='',max_length=100)
    method:str=Field(default='',max_length=100)
    # Equal monthly installments, with cents reconciled on the final installment.
def installment_date(first,index):
    from calendar import monthrange
    month=first.year*12+first.month-1+index
    y,m=divmod(month,12);m+=1
    return date(y,m,min(first.day,monthrange(y,m)[1]))
class Contact(BaseModel):
    situation:str=Field(min_length=1,max_length=1000)
    channel:str=Field(pattern='^(WhatsApp|Ligação|E-mail|Presencial|Outro)$')
    next_contact:date|None=None
class Loss(BaseModel):
    reason:str=Field(min_length=1,max_length=300)
class Preferences(BaseModel):
    yellow:int=Field(default=2,ge=1,le=90)
    red:int=Field(default=5,ge=2,le=180)
    greenColor:str=Field(default='#42ba8c',pattern=r'^#[0-9a-fA-F]{6}$')
    yellowColor:str=Field(default='#eab54d',pattern=r'^#[0-9a-fA-F]{6}$')
    redColor:str=Field(default='#ef6464',pattern=r'^#[0-9a-fA-F]{6}$')
    commissionPct:float=Field(default=0,ge=0,le=100)
class QuoteRules(BaseModel):
    labor:float=Field(default=0,ge=0,le=1e8)
    laborMode:str=Field(default='fixed',pattern='^(fixed|perPanel)
    expenses:float=Field(default=0,ge=0,le=1e8)
    infraPct:float=Field(default=0,ge=0,le=100)
    engineeringCost:float=Field(default=0,ge=0,le=1e8)
    logisticsCost:float=Field(default=0,ge=0,le=1e8)
    taxPct:float=Field(default=0,ge=0,le=90)
    taxBase:str=Field(default='service',pattern='^(sale|service)$')
    maxDiscountPct:float=Field(default=0,ge=0,le=90)
    cardRates:dict[str,list[float]]=Field(default_factory=lambda:{'Visa':[3.35,3.78,4.22,4.74,5.48,6.08,6.79,7.67,8.41,8.85,9.78,10.63],'Mastercard':[3.35,3.78,4.22,4.74,5.48,6.08,6.79,7.67,8.41,8.85,9.78,10.63],'Elo':[3.90,4.43,4.87,5.39,6.13,6.73,7.44,8.32,9.06,9.50,10.43,11.28],'Amex':[3.85,4.38,4.82,5.34,6.08,6.68,7.39,8.27,9.01,9.45,10.38,11.23]})
    marginPct:float=Field(default=0,ge=0,le=90)
    cashDiscount:float=Field(default=0,ge=0,le=100)
    financeMonths:int=Field(default=60,ge=1,le=360)
    financeRate:float=Field(default=0,ge=0,le=20)
    financeEntry:float=Field(default=0,ge=0,le=100)
    financeTerms:str=Field(default='Sujeito à aprovação de crédito.',max_length=180)
    tariff:float=Field(default=0,ge=0,le=100)
    hsp:float=Field(default=4.3,gt=0,le=10)
    losses:float=Field(default=.2,ge=0,le=.8)
    moduleWatts:int=Field(default=620,ge=1,le=2000)
    projectionYears:int=Field(default=30,ge=1,le=30)
    degradationPct:float=Field(default=.5,ge=0,le=5)
    compensatedPercent:float=Field(default=90,ge=0,le=100)
    annualMaintenance:float=Field(default=0,ge=0,le=1e7)
class ProposalTiming(BaseModel):
    validityDays:int=Field(default=10,ge=1,le=365)
    hotHours:float=Field(default=1,gt=0,le=8760)
    warmHours:float=Field(default=24,gt=0,le=8760)
    coldHours:float=Field(default=72,gt=0,le=8760)

class PipelineMove(BaseModel):
    phase:str=Field(pattern='^(initial|sent|finance-approved|finance-rejected)$')
class AgendaImport(BaseModel):
    csvText:str=Field(max_length=300000)

def install(app,g):
    Base,R=g['Base'],g['Record'];ctx=g['context'];role=g['req_role'];get=g['get_record'];audit=g['add_audit'];utc=g['utc'];serial=g['serialize']; managers={'owner','admin','manager'};commercial=managers|{'seller'}
    class Pref(Base):
        __tablename__='v23_commercial_prefs';id=Column(String,primary_key=True);body=Column(Text,nullable=False)
    class Pricing(Base):
        __tablename__='v236_quote_rules';id=Column(String,primary_key=True);body=Column(Text,nullable=False)
    class Timing(Base):
        __tablename__='v250_proposal_timing';id=Column(String,primary_key=True);body=Column(Text,nullable=False)
    Base.metadata.create_all(g['engine'])
    def proposal_timing(d,oid):
        p=d.get(Timing,oid);return ProposalTiming.model_validate_json(p.body) if p else ProposalTiming()
    g['v250_proposal_timing']=proposal_timing
    @app.get('/api/v23/proposal-timing')
    def read_timing(c=Depends(ctx)):
        d,u,_=c;role(u,commercial);return proposal_timing(d,u.org_id)
    @app.put('/api/v23/proposal-timing')
    def save_timing(b:ProposalTiming,c=Depends(ctx)):
        d,u,_=c;role(u,managers)
        if not b.hotHours<b.warmHours<b.coldHours:raise HTTPException(422,'Os limites devem crescer na ordem Quente, Morna e Fria.')
        d.merge(Timing(id=u.org_id,body=b.model_dump_json()));audit(d,u,u.org_id,'proposal.timing',{});d.commit();return b
    def quote_rules(d,oid):
        p=d.get(Pricing,oid);return QuoteRules.model_validate_json(p.body) if p else QuoteRules()
    g['v236_quote_rules']=quote_rules
    @app.get('/api/v23/quote-rules')
    def read_rules(c=Depends(ctx)):
        d,u,_=c;role(u,commercial);return {**(quote_rules(d,u.org_id).model_dump() if g['sv351_can_cost'](u) else g['sv351_redact'](quote_rules(d,u.org_id).model_dump())),'configured':d.get(Pricing,u.org_id) is not None}
    @app.put('/api/v23/quote-rules')
    def save_rules(b:QuoteRules,c=Depends(ctx)):
        d,u,_=c;role(u,{'owner','admin'})
        previous=quote_rules(d,u.org_id)
        if any(k not in {'Fibrocimento','Cerâmico','Metálico','Laje','Solo','Outro'} or not 0<=v<=1000 for k,v in b.roofLaborPct.items()):raise HTTPException(422,'Acréscimo de telhado inválido.')
        if u.role not in {'owner','admin'} and b.maxDiscountPct!=previous.maxDiscountPct:raise HTTPException(403,'Somente a direção pode alterar o teto de desconto.')
        if b.marginPct+b.taxPct+prefs(d,u.org_id).commissionPct>=100:raise HTTPException(422,'Margem, imposto e comissão devem somar menos de 100%.')
        if set(b.cardRates)!={'Visa','Mastercard','Elo','Amex'} or any(len(a)!=12 or any(not 0<=x<100 for x in a) for a in b.cardRates.values()):raise HTTPException(422,'Tabela de cartão inválida.')
        d.merge(Pricing(id=u.org_id,body=b.model_dump_json()));audit(d,u,u.org_id,'quote.rules',{});d.commit();return b
    def prefs(d,oid):
        p=d.get(Pref,oid);return Preferences.model_validate_json(p.body) if p else Preferences()
    g['v23_prefs']=prefs
    @app.get('/api/v23/setup-status')
    def setup_status(c=Depends(ctx)):
        d,u,_=c;return {'pricingConfigured':d.get(Pricing,u.org_id) is not None,'alertsConfigured':d.get(Pref,u.org_id) is not None}
    @app.get('/api/v23/preferences')
    def preferences(c=Depends(ctx)):
        d,u,_=c;p=prefs(d,u.org_id).model_dump();return p if g['sv351_can_cost'](u) else g['sv351_redact'](p)
    @app.put('/api/v23/preferences')
    def save_prefs(b:Preferences,c=Depends(ctx)):
        d,u,_=c;role(u,managers)
        if not g['sv351_can_cost'](u):b.commissionPct=prefs(d,u.org_id).commissionPct
        if b.yellow>=b.red:raise HTTPException(422,'O prazo Atrasado deve ser maior que o prazo Atenção.')
        rules=quote_rules(d,u.org_id)
        if b.commissionPct+rules.marginPct+rules.taxPct>=100:raise HTTPException(422,'Margem, imposto e comissão devem somar menos de 100%.')
        d.merge(Pref(id=u.org_id,body=b.model_dump_json()));audit(d,u,u.org_id,'commercial.preferences',{});d.commit();return b if g['sv351_can_cost'](u) else g['sv351_redact'](b.model_dump())
    def update_lead(d,u,rid,data,action):
        role(u,commercial);r=get(d,u.org_id,'leads',rid);old=json.loads(r.body);r.body=json.dumps({**old,**data},ensure_ascii=False);r.updated=utc();audit(d,u,u.org_id,action,{'id':rid});d.commit();return serial(r)
    @app.post('/api/v23/leads/{rid}/contact')
    def contact(rid:str,b:Contact,c=Depends(ctx)):
        d,u,_=c;role(u,commercial);r=get(d,u.org_id,'leads',rid);old=json.loads(r.body)
        if old.get('stage') in ('Perdido','Fechado','Ganho','Venda fechada'):raise HTTPException(409,'Reative o lead antes de registrar contato.')
        if not b.situation.strip():raise HTTPException(422,'Informe a situação atual.')
        timestamp=utc().isoformat()+'Z';data={'lastContactAt':timestamp,'situation':b.situation.strip(),'next_contact':str(b.next_contact) if b.next_contact else ''}
        d.add(R(org_id=u.org_id,kind='notes',body=json.dumps({'leadId':rid,'content':b.channel+' — '+b.situation.strip(),'author':u.name,'date':g['business_day']()},ensure_ascii=False)))
        return update_lead(d,u,rid,data,'leads.contact')
    @app.post('/api/v23/leads/{rid}/lost')
    def lost(rid:str,b:Loss,c=Depends(ctx)):
        d,u,_=c
        if not b.reason.strip():raise HTTPException(422,'Informe o motivo do arquivamento.')
        role(u,commercial);r=get(d,u.org_id,'leads',rid)
        if json.loads(r.body).get('stage') in ('Fechado','Ganho','Venda fechada'):raise HTTPException(409,'Venda concluída não pode ser arquivada como oportunidade. Preserve o histórico da venda.')
        return update_lead(d,u,rid,{'stage':'Perdido','lossReason':b.reason.strip(),'lostAt':utc().isoformat()+'Z'},'leads.lost')
    @app.post('/api/v23/leads/{rid}/reactivate')
    def reactivate(rid:str,c=Depends(ctx)):
        d,u,_=c;role(u,commercial);r=get(d,u.org_id,'leads',rid)
        if json.loads(r.body).get('stage')!='Perdido':raise HTTPException(409,'Somente leads arquivados podem ser reativados.')
        return update_lead(d,u,rid,{'stage':'Novo lead','pipelinePhase':'initial','lossReason':'','lostAt':'','leadBoard':'active','situation':'Lead reativado; contato ainda não registrado.'},'leads.reactivate')
    # Preserve the legacy stage used by the approved dashboard and other modules.
    def phase(x,delivered):
        if x.get('stage') in ('Fechado','Ganho','Venda fechada'):return 'sold'
        if x.get('stage')=='Perdido':return 'lost'
        return x.get('pipelinePhase') if x.get('pipelinePhase') in ('initial','sent','finance-approved','finance-rejected') else 'sent' if x['id'] in delivered else 'initial'
    @app.get('/api/v23/pipeline')
    def pipeline(offset:int=0,c=Depends(ctx)):
        d,u,_=c;g['read_kind']('leads',u);offset=max(0,offset)
        delivered=g['v235_delivered_leads'](d,u.org_id)
        stmt=select(R).where(R.org_id==u.org_id,R.kind=='leads').order_by(R.updated.desc(),R.id.desc())
        rows=[];skipped=0
        for r in d.scalars(stmt.execution_options(yield_per=250)):
            x=serial(r)
            if g['sv_traffic'](x) and x['id'] not in delivered and x.get('pipelinePhase') not in ('sent','finance-approved','finance-rejected') and x.get('stage') not in ('Fechado','Ganho','Venda fechada'):continue
            if skipped<offset:skipped+=1;continue
            rows.append(x)
            if len(rows)>=501:break
        flags=g['sv272_pipeline_flags'](d,u.org_id) if u.role in commercial and g['module_enabled'](d,u.org_id,'adminops') else {}
        result={'rows':[{**x,'pipelineStage':phase(x,delivered),'adminUrgent':bool(flags.get(x['id'])),'adminPendingCount':int(flags.get(x['id'],0))} for x in rows[:500]],'more':len(rows)>500};d.commit();return result
    @app.get('/api/v23/pipeline/{rid}/proposals')
    def pipeline_proposals(rid:str,c=Depends(ctx)):
        d,u,_=c;role(u,commercial);get(d,u.org_id,'leads',rid)
        return [{'id':x['id'],'price':x.get('price'),'status':x.get('status'),'kwp':x.get('kwp')} for r in d.scalars(select(R).where(R.org_id==u.org_id,R.kind=='proposals').order_by(R.updated.desc())) if (x:=serial(r)).get('leadId')==rid]
    @app.post('/api/v23/pipeline/{rid}/move')
    def pipeline_move(rid:str,b:PipelineMove,c=Depends(ctx)):
        d,u,_=c;role(u,commercial);r=get(d,u.org_id,'leads',rid);old=serial(r)
        if old.get('stage') in ('Fechado','Ganho','Venda fechada'):raise HTTPException(409,'Venda concluída; preserve o histórico financeiro.')
        if b.phase=='sent' and rid not in g['v235_delivered_leads'](d,u.org_id):raise HTTPException(409,'Confirme o envio de uma proposta vinculada primeiro.')
        stage={'initial':'Novo lead','sent':'Proposta','finance-approved':'Negociação','finance-rejected':'Negociação'}[b.phase]
        data={'stage':stage,'pipelinePhase':b.phase,'lossReason':'','lostAt':''}
        if old.get('stage')=='Perdido':data['leadBoard']='active' if b.phase=='initial' else (old.get('leadBoard') or 'active')
        if b.phase=='sent':data['leadBoard']='converted'
        return update_lead(d,u,rid,data,'pipeline.'+b.phase)
    @app.get('/api/v23/lead-map')
    def lead_map(c=Depends(ctx)):
        from municipios_v21 import load_rows,norm as city_norm
        d,u,_=c;g['read_kind']('leads',u)
        try: cities=load_rows() or []
        except (OSError,ValueError): cities=[]
        index={(city_norm(x['city']),x['uf']):x for x in cities}
        leads=[]
        for r in d.scalars(select(R).where(R.org_id==u.org_id,R.kind=='leads').execution_options(yield_per=250)):
            x=serial(r);point=None;precision=None
            try:
                lat,lon=float(x.get('latitude')),float(x.get('longitude'))
                if -35<=lat<=6 and -75<=lon<=-28:point=[lat,lon];precision='Coordenadas registradas'
            except (ValueError,TypeError):pass
            if point is None:
                city=index.get((city_norm(x.get('city') or ''),str(x.get('state') or '').upper()))
                if city:point=[city['latitude'],city['longitude']];precision='Centro do município (aproximado)'
            leads.append({**{k:x.get(k) for k in ('id','name','address','city','state','stage','leadBoard','firstMeeting','lastContactAt')},'point':point,'precision':precision})
        return {'leads':leads,'municipalitiesAvailable':bool(cities)}
    @app.post('/api/v23/finance/{rid}/settle')
    def settle_finance(rid:str,b:FinanceSettlement,c=Depends(ctx)):
        d,u,_=c;role(u,managers)
        if str(b.settledOn)>g['business_day']():raise HTTPException(422,'A data de liquidação não pode estar no futuro.')
        r=d.scalar(select(R).where(R.org_id==u.org_id,R.kind=='transactions',R.id==rid).with_for_update())
        if not r:raise HTTPException(404,'Lançamento não encontrado.')
        x=json.loads(r.body)
        if payment_state(x)!='pending':raise HTTPException(409,'Lançamento já liquidado ou cancelado.')
        if x.get('externalId'):raise HTTPException(409,'Cobrança vinculada a provedor: confirme a baixa pelo provedor.')
        x.update(paid=True,status='Pago',settledOn=str(b.settledOn),method=b.method or x.get('method',''),bankAccount=b.bankAccount)
        r.body=json.dumps(x,ensure_ascii=False);r.updated=utc()
        g['sv_cf_settled'](d,u,r,x)
        audit(d,u,u.org_id,'finance.settle',{'id':rid,'settledOn':str(b.settledOn)});d.commit();return serial(r)
    @app.post('/api/v23/finance/{rid}/split')
    def split_finance(rid:str,b:FinanceSplit,c=Depends(ctx)):
        from decimal import Decimal,ROUND_HALF_UP
        d,u,_=c;role(u,managers)
        r=d.scalar(select(R).where(R.org_id==u.org_id,R.kind=='transactions',R.id==rid).with_for_update())
        if not r:raise HTTPException(404,'Lançamento não encontrado.')
        x=json.loads(r.body)
        if payment_state(x)!='pending' or x.get('installmentGroup') or x.get('externalId') or x.get('commissionId') or x.get('financingId') or x.get('purchaseId'):raise HTTPException(409,'Somente lançamento em aberto, ainda não parcelado e sem cobrança externa.')
        total=int((Decimal(str(x.get('amount') or 0))*100).quantize(Decimal('1'),rounding=ROUND_HALF_UP))
        entry=int((Decimal(str(b.entry))*100).quantize(Decimal('1'),rounding=ROUND_HALF_UP))
        if (b.count==1 and not entry) or entry>=total or total-entry<b.count:raise HTTPException(422,'Valor insuficiente para as parcelas.')
        if entry and not b.entryDue:raise HTTPException(422,'Informe o vencimento da entrada.')
        each,rest=divmod(total-entry,b.count)
        parts=[]
        if entry:parts.append((entry,b.entryDue,'Entrada',b.entryMethod or x.get('method','')))
        for i in range(b.count):parts.append((each+(rest if i==b.count-1 else 0),installment_date(b.firstDue,i),f'Parcela {i+1}/{b.count}',b.method or x.get('method','')))
        result=[]
        for i,(cents,due,label,method) in enumerate(parts):
            data={**x,'name':str(x.get('name','Lançamento'))[:300]+' — '+label,'amount':cents/100,'due':str(due),'method':method,'installmentGroup':rid,'installmentNumber':i+1,'installmentCount':len(parts),'paid':False,'status':'Previsto'}
            target=r if i==0 else R(org_id=u.org_id,kind='transactions',body='{}')
            target.body=json.dumps(data,ensure_ascii=False);target.updated=utc()
            if i:d.add(target)
            d.flush();result.append(serial(target))
        audit(d,u,u.org_id,'finance.split',{'id':rid,'count':len(parts)});d.commit();return result
    @app.get('/api/v23/finance/operations')
    def finance_operations(c=Depends(ctx)):
        d,u,_=c;role(u,managers)
        from collections import defaultdict
        tx=defaultdict(list)
        for r in d.scalars(select(R).where(R.org_id==u.org_id,R.kind=='transactions')):
            x=serial(r)
            if x.get('proposalId'):tx[x['proposalId']].append(x)
        projects=[]
        for rid,rows in tx.items():
            p=d.scalar(select(R).where(R.org_id==u.org_id,R.kind=='proposals',R.id==rid))
            if not p:continue
            x=serial(p);f=cashflow(rows)
            cost=x.get('cost') if g['sv351_can_cost'](u) else None
            projects.append({'id':rid,'name':x.get('name') or next((z.get('name') for z in rows if z.get('name')),'Projeto'),'sale':x.get('price'),'estimatedCost':cost,'received':f['financeIn'],'receivable':f['financePendingIn'],'paid':f['financeOut'],'payable':f['financePendingOut'],'cashResult':round(f['financeIn']-f['financeOut'],2)})
        projects.sort(key=lambda z:-float(z.get('sale') or 0))
        comm=[]
        for r in d.scalars(select(R).where(R.org_id==u.org_id,R.kind=='commissions')):
            x=serial(r);st=g['sv_cf_state'](d,u.org_id,'commissions',x);comm.append({**x,'status':st,'paid':st=='Pago'})
        active=[x for x in comm if norm(x.get('status')) not in ('cancelado','cancelada','estornado','estornada')]
        return {'projects':projects[:100],'projectCount':len(projects),'commissionPending':round(sum(float(x.get('amount') or 0) for x in active if not x['paid']),2),'commissionPaid':round(sum(float(x.get('amount') or 0) for x in active if x['paid']),2),'commissionCount':len(active),'commissionRate':prefs(d,u.org_id).commissionPct if g['sv351_can_cost'](u) else None}
    @app.get('/api/v23/finance')
    def finance(start:date|None=None,end:date|None=None,c=Depends(ctx)):
        d,u,_=c;role(u,managers)
        if start and end and start>end:raise HTTPException(422,'Período inválido.')
        from stability_v19 import finance_match
        from collections import defaultdict
        today=g['business_day']();week_end=str(date.fromisoformat(today)+timedelta(days=7))
        rows=[];realized=[];unknown_settlement=0;undated=0
        for r in d.scalars(select(R).where(R.org_id==u.org_id,R.kind=='transactions').execution_options(yield_per=250)):
            x=serial(r)
            if payment_state(x)=='paid':
                day=str(x.get('settledOn') or '')[:10]
                if not day:unknown_settlement+=1
                elif (not start or day>=str(start)) and (not end or day<=str(end)):realized.append(x)
            if finance_match(x,'undated',today=today):undated+=1
            if finance_match(x,start=start,end=end,today=today):rows.append(x)
        f=cashflow(rows);actual=cashflow(realized)
        alerts={};counts={}
        for key in ('receivable','payable','paid','overdue','today','undated','cancelled'):
            matches=[x for x in rows if finance_match(x,key,today=today)]
            counts[key]=len(matches)
            if key in ('overdue','today','undated'):
                z=cashflow(matches);alerts[key]={'count':len(matches),'receivable':z['financePendingIn'],'payable':z['financePendingOut']}
        upcoming=[x for x in rows if payment_state(x)=='pending' and today<str(x.get('due') or '')[:10]<=week_end]
        z=cashflow(upcoming);alerts['upcoming']={'count':len(upcoming),'receivable':z['financePendingIn'],'payable':z['financePendingOut']}
        months=defaultdict(list);categories=defaultdict(list)
        for x in rows:
            day=str(x.get('due') or '')[:10]
            if day and payment_state(x)!='cancelled':months[day[:7]].append(x)
            if norm(x.get('type')) in ('saida','despesa') and payment_state(x)!='cancelled':categories[str(x.get('category') or 'Sem categoria')].append(x)
        monthly=[]
        for key,group in sorted(months.items())[-12:]:
            m=cashflow(group);monthly.append({'month':key,'received':m['financeIn'],'paid':m['financeOut'],'receivable':m['financePendingIn'],'payable':m['financePendingOut']})
        expense_categories=[]
        for key,group in categories.items():
            m=cashflow(group);expense_categories.append({'name':key,'paid':m['financeOut'],'payable':m['financePendingOut']})
        expense_categories.sort(key=lambda x:-(x['paid']+x['payable']))
        return {'received':f['financeIn'],'paid':f['financeOut'],'receivable':f['financePendingIn'],'payable':f['financePendingOut'],'balance':round(f['financeIn']-f['financeOut'],2),'projectedBalance':round(f['financeIn']+f['financePendingIn']-f['financeOut']-f['financePendingOut'],2),'overdue':counts['overdue'],'undated':undated,'counts':counts,'total':len(rows),'alerts':alerts,'monthly':monthly,'expenseCategories':expense_categories[:8],'today':today,'settlement':{'received':actual['financeIn'],'paid':actual['financeOut'],'balance':round(actual['financeIn']-actual['financeOut'],2),'unknownDate':unknown_settlement},'basis':'Vencimento cadastrado; não é data de liquidação bancária.'}
    @app.get('/api/v23/appointments/export')
    def export_agenda(c=Depends(ctx)):
        d,u,_=c;role(u,commercial|{'technician'});buf=io.StringIO();w=csv.writer(buf);keys=['name','date','time','location','status','notes'];w.writerow(keys)
        def safe(v):
            s=str(v or '');return "'"+s if s.lstrip().startswith(('=','+','-','@','\t','\r')) else s
        for r in d.scalars(select(R).where(R.org_id==u.org_id,R.kind=='appointments')):
            x=serial(r);w.writerow([safe(x.get(k)) for k in keys])
        return Response('\ufeff'+buf.getvalue(),media_type='text/csv; charset=utf-8',headers={'Content-Disposition':'attachment; filename=agendamentos.csv'})
    @app.post('/api/v23/appointments/import')
    def import_agenda(b:AgendaImport,c=Depends(ctx)):
        d,u,_=c;role(u,commercial);reader=csv.DictReader(io.StringIO(b.csvText.lstrip('\ufeff')));keys={'name','date','time','location','status','notes'}
        if not reader.fieldnames or not {'name','date'}<=set(reader.fieldnames) or not set(reader.fieldnames)<=keys:raise HTTPException(422,'CSV precisa de name,date e opcionalmente time,location,status,notes.')
        data=[]
        for i,row in enumerate(reader):
            if i>=1000:raise HTTPException(422,'Máximo de 1000 compromissos por importação.')
            if not row.get('name') or not row.get('date') or None in row:raise HTTPException(422,f'Linha {i+2} inválida.')
            row=g['clean']('appointments',{k:v for k,v in row.items() if v is not None});row.setdefault('status','Agendada');row['assignedTo']=u.name
            if row.get('time'):
                try:datetime.strptime(row['time'],'%H:%M')
                except ValueError:raise HTTPException(422,f'Horário inválido na linha {i+2}.')
            g['sv351_stamp'](d,u,'appointments',row);data.append(row)
        for row in data:d.add(R(org_id=u.org_id,kind='appointments',body=json.dumps(row,ensure_ascii=False)))
        audit(d,u,u.org_id,'appointments.import',{'count':len(data)});d.commit();return {'added':len(data)}
)
    laborSmallMax:int=Field(default=0,ge=0,le=10000)
    laborSmallRate:float=Field(default=0,ge=0,le=1e8)
    roofLaborPct:dict[str,float]=Field(default_factory=dict,max_length=6)

    expenses:float=Field(default=0,ge=0,le=1e8)
    infraPct:float=Field(default=0,ge=0,le=100)
    engineeringCost:float=Field(default=0,ge=0,le=1e8)
    logisticsCost:float=Field(default=0,ge=0,le=1e8)
    taxPct:float=Field(default=0,ge=0,le=90)
    taxBase:str=Field(default='service',pattern='^(sale|service)$')
    maxDiscountPct:float=Field(default=0,ge=0,le=90)
    cardRates:dict[str,list[float]]=Field(default_factory=lambda:{'Visa':[3.35,3.78,4.22,4.74,5.48,6.08,6.79,7.67,8.41,8.85,9.78,10.63],'Mastercard':[3.35,3.78,4.22,4.74,5.48,6.08,6.79,7.67,8.41,8.85,9.78,10.63],'Elo':[3.90,4.43,4.87,5.39,6.13,6.73,7.44,8.32,9.06,9.50,10.43,11.28],'Amex':[3.85,4.38,4.82,5.34,6.08,6.68,7.39,8.27,9.01,9.45,10.38,11.23]})
    marginPct:float=Field(default=0,ge=0,le=90)
    cashDiscount:float=Field(default=0,ge=0,le=100)
    financeMonths:int=Field(default=60,ge=1,le=360)
    financeRate:float=Field(default=0,ge=0,le=20)
    financeEntry:float=Field(default=0,ge=0,le=100)
    financeTerms:str=Field(default='Sujeito à aprovação de crédito.',max_length=180)
    tariff:float=Field(default=0,ge=0,le=100)
    hsp:float=Field(default=4.3,gt=0,le=10)
    losses:float=Field(default=.2,ge=0,le=.8)
    moduleWatts:int=Field(default=620,ge=1,le=2000)
    projectionYears:int=Field(default=30,ge=1,le=30)
    degradationPct:float=Field(default=.5,ge=0,le=5)
    compensatedPercent:float=Field(default=90,ge=0,le=100)
    annualMaintenance:float=Field(default=0,ge=0,le=1e7)
class ProposalTiming(BaseModel):
    validityDays:int=Field(default=10,ge=1,le=365)
    hotHours:float=Field(default=1,gt=0,le=8760)
    warmHours:float=Field(default=24,gt=0,le=8760)
    coldHours:float=Field(default=72,gt=0,le=8760)

class PipelineMove(BaseModel):
    phase:str=Field(pattern='^(initial|sent|finance-approved|finance-rejected)$')
class AgendaImport(BaseModel):
    csvText:str=Field(max_length=300000)

def install(app,g):
    Base,R=g['Base'],g['Record'];ctx=g['context'];role=g['req_role'];get=g['get_record'];audit=g['add_audit'];utc=g['utc'];serial=g['serialize']; managers={'owner','admin','manager'};commercial=managers|{'seller'}
    class Pref(Base):
        __tablename__='v23_commercial_prefs';id=Column(String,primary_key=True);body=Column(Text,nullable=False)
    class Pricing(Base):
        __tablename__='v236_quote_rules';id=Column(String,primary_key=True);body=Column(Text,nullable=False)
    class Timing(Base):
        __tablename__='v250_proposal_timing';id=Column(String,primary_key=True);body=Column(Text,nullable=False)
    Base.metadata.create_all(g['engine'])
    def proposal_timing(d,oid):
        p=d.get(Timing,oid);return ProposalTiming.model_validate_json(p.body) if p else ProposalTiming()
    g['v250_proposal_timing']=proposal_timing
    @app.get('/api/v23/proposal-timing')
    def read_timing(c=Depends(ctx)):
        d,u,_=c;role(u,commercial);return proposal_timing(d,u.org_id)
    @app.put('/api/v23/proposal-timing')
    def save_timing(b:ProposalTiming,c=Depends(ctx)):
        d,u,_=c;role(u,managers)
        if not b.hotHours<b.warmHours<b.coldHours:raise HTTPException(422,'Os limites devem crescer na ordem Quente, Morna e Fria.')
        d.merge(Timing(id=u.org_id,body=b.model_dump_json()));audit(d,u,u.org_id,'proposal.timing',{});d.commit();return b
    def quote_rules(d,oid):
        p=d.get(Pricing,oid);return QuoteRules.model_validate_json(p.body) if p else QuoteRules()
    g['v236_quote_rules']=quote_rules
    @app.get('/api/v23/quote-rules')
    def read_rules(c=Depends(ctx)):
        d,u,_=c;role(u,commercial);return {**(quote_rules(d,u.org_id).model_dump() if g['sv351_can_cost'](u) else g['sv351_redact'](quote_rules(d,u.org_id).model_dump())),'configured':d.get(Pricing,u.org_id) is not None}
    @app.put('/api/v23/quote-rules')
    def save_rules(b:QuoteRules,c=Depends(ctx)):
        d,u,_=c;role(u,{'owner','admin'})
        previous=quote_rules(d,u.org_id)
        if u.role not in {'owner','admin'} and b.maxDiscountPct!=previous.maxDiscountPct:raise HTTPException(403,'Somente a direção pode alterar o teto de desconto.')
        if b.marginPct+b.taxPct+prefs(d,u.org_id).commissionPct>=100:raise HTTPException(422,'Margem, imposto e comissão devem somar menos de 100%.')
        if set(b.cardRates)!={'Visa','Mastercard','Elo','Amex'} or any(len(a)!=12 or any(not 0<=x<100 for x in a) for a in b.cardRates.values()):raise HTTPException(422,'Tabela de cartão inválida.')
        d.merge(Pricing(id=u.org_id,body=b.model_dump_json()));audit(d,u,u.org_id,'quote.rules',{});d.commit();return b
    def prefs(d,oid):
        p=d.get(Pref,oid);return Preferences.model_validate_json(p.body) if p else Preferences()
    g['v23_prefs']=prefs
    @app.get('/api/v23/setup-status')
    def setup_status(c=Depends(ctx)):
        d,u,_=c;return {'pricingConfigured':d.get(Pricing,u.org_id) is not None,'alertsConfigured':d.get(Pref,u.org_id) is not None}
    @app.get('/api/v23/preferences')
    def preferences(c=Depends(ctx)):
        d,u,_=c;p=prefs(d,u.org_id).model_dump();return p if g['sv351_can_cost'](u) else g['sv351_redact'](p)
    @app.put('/api/v23/preferences')
    def save_prefs(b:Preferences,c=Depends(ctx)):
        d,u,_=c;role(u,managers)
        if not g['sv351_can_cost'](u):b.commissionPct=prefs(d,u.org_id).commissionPct
        if b.yellow>=b.red:raise HTTPException(422,'O prazo Atrasado deve ser maior que o prazo Atenção.')
        rules=quote_rules(d,u.org_id)
        if b.commissionPct+rules.marginPct+rules.taxPct>=100:raise HTTPException(422,'Margem, imposto e comissão devem somar menos de 100%.')
        d.merge(Pref(id=u.org_id,body=b.model_dump_json()));audit(d,u,u.org_id,'commercial.preferences',{});d.commit();return b if g['sv351_can_cost'](u) else g['sv351_redact'](b.model_dump())
    def update_lead(d,u,rid,data,action):
        role(u,commercial);r=get(d,u.org_id,'leads',rid);old=json.loads(r.body);r.body=json.dumps({**old,**data},ensure_ascii=False);r.updated=utc();audit(d,u,u.org_id,action,{'id':rid});d.commit();return serial(r)
    @app.post('/api/v23/leads/{rid}/contact')
    def contact(rid:str,b:Contact,c=Depends(ctx)):
        d,u,_=c;role(u,commercial);r=get(d,u.org_id,'leads',rid);old=json.loads(r.body)
        if old.get('stage') in ('Perdido','Fechado','Ganho','Venda fechada'):raise HTTPException(409,'Reative o lead antes de registrar contato.')
        if not b.situation.strip():raise HTTPException(422,'Informe a situação atual.')
        timestamp=utc().isoformat()+'Z';data={'lastContactAt':timestamp,'situation':b.situation.strip(),'next_contact':str(b.next_contact) if b.next_contact else ''}
        d.add(R(org_id=u.org_id,kind='notes',body=json.dumps({'leadId':rid,'content':b.channel+' — '+b.situation.strip(),'author':u.name,'date':g['business_day']()},ensure_ascii=False)))
        return update_lead(d,u,rid,data,'leads.contact')
    @app.post('/api/v23/leads/{rid}/lost')
    def lost(rid:str,b:Loss,c=Depends(ctx)):
        d,u,_=c
        if not b.reason.strip():raise HTTPException(422,'Informe o motivo do arquivamento.')
        role(u,commercial);r=get(d,u.org_id,'leads',rid)
        if json.loads(r.body).get('stage') in ('Fechado','Ganho','Venda fechada'):raise HTTPException(409,'Venda concluída não pode ser arquivada como oportunidade. Preserve o histórico da venda.')
        return update_lead(d,u,rid,{'stage':'Perdido','lossReason':b.reason.strip(),'lostAt':utc().isoformat()+'Z'},'leads.lost')
    @app.post('/api/v23/leads/{rid}/reactivate')
    def reactivate(rid:str,c=Depends(ctx)):
        d,u,_=c;role(u,commercial);r=get(d,u.org_id,'leads',rid)
        if json.loads(r.body).get('stage')!='Perdido':raise HTTPException(409,'Somente leads arquivados podem ser reativados.')
        return update_lead(d,u,rid,{'stage':'Novo lead','pipelinePhase':'initial','lossReason':'','lostAt':'','leadBoard':'active','situation':'Lead reativado; contato ainda não registrado.'},'leads.reactivate')
    # Preserve the legacy stage used by the approved dashboard and other modules.
    def phase(x,delivered):
        if x.get('stage') in ('Fechado','Ganho','Venda fechada'):return 'sold'
        if x.get('stage')=='Perdido':return 'lost'
        return x.get('pipelinePhase') if x.get('pipelinePhase') in ('initial','sent','finance-approved','finance-rejected') else 'sent' if x['id'] in delivered else 'initial'
    @app.get('/api/v23/pipeline')
    def pipeline(offset:int=0,c=Depends(ctx)):
        d,u,_=c;g['read_kind']('leads',u);offset=max(0,offset)
        delivered=g['v235_delivered_leads'](d,u.org_id)
        stmt=select(R).where(R.org_id==u.org_id,R.kind=='leads').order_by(R.updated.desc(),R.id.desc())
        rows=[];skipped=0
        for r in d.scalars(stmt.execution_options(yield_per=250)):
            x=serial(r)
            if g['sv_traffic'](x) and x['id'] not in delivered and x.get('pipelinePhase') not in ('sent','finance-approved','finance-rejected') and x.get('stage') not in ('Fechado','Ganho','Venda fechada'):continue
            if skipped<offset:skipped+=1;continue
            rows.append(x)
            if len(rows)>=501:break
        flags=g['sv272_pipeline_flags'](d,u.org_id) if u.role in commercial and g['module_enabled'](d,u.org_id,'adminops') else {}
        result={'rows':[{**x,'pipelineStage':phase(x,delivered),'adminUrgent':bool(flags.get(x['id'])),'adminPendingCount':int(flags.get(x['id'],0))} for x in rows[:500]],'more':len(rows)>500};d.commit();return result
    @app.get('/api/v23/pipeline/{rid}/proposals')
    def pipeline_proposals(rid:str,c=Depends(ctx)):
        d,u,_=c;role(u,commercial);get(d,u.org_id,'leads',rid)
        return [{'id':x['id'],'price':x.get('price'),'status':x.get('status'),'kwp':x.get('kwp')} for r in d.scalars(select(R).where(R.org_id==u.org_id,R.kind=='proposals').order_by(R.updated.desc())) if (x:=serial(r)).get('leadId')==rid]
    @app.post('/api/v23/pipeline/{rid}/move')
    def pipeline_move(rid:str,b:PipelineMove,c=Depends(ctx)):
        d,u,_=c;role(u,commercial);r=get(d,u.org_id,'leads',rid);old=serial(r)
        if old.get('stage') in ('Fechado','Ganho','Venda fechada'):raise HTTPException(409,'Venda concluída; preserve o histórico financeiro.')
        if b.phase=='sent' and rid not in g['v235_delivered_leads'](d,u.org_id):raise HTTPException(409,'Confirme o envio de uma proposta vinculada primeiro.')
        stage={'initial':'Novo lead','sent':'Proposta','finance-approved':'Negociação','finance-rejected':'Negociação'}[b.phase]
        data={'stage':stage,'pipelinePhase':b.phase,'lossReason':'','lostAt':''}
        if old.get('stage')=='Perdido':data['leadBoard']='active' if b.phase=='initial' else (old.get('leadBoard') or 'active')
        if b.phase=='sent':data['leadBoard']='converted'
        return update_lead(d,u,rid,data,'pipeline.'+b.phase)
    @app.get('/api/v23/lead-map')
    def lead_map(c=Depends(ctx)):
        from municipios_v21 import load_rows,norm as city_norm
        d,u,_=c;g['read_kind']('leads',u)
        try: cities=load_rows() or []
        except (OSError,ValueError): cities=[]
        index={(city_norm(x['city']),x['uf']):x for x in cities}
        leads=[]
        for r in d.scalars(select(R).where(R.org_id==u.org_id,R.kind=='leads').execution_options(yield_per=250)):
            x=serial(r);point=None;precision=None
            try:
                lat,lon=float(x.get('latitude')),float(x.get('longitude'))
                if -35<=lat<=6 and -75<=lon<=-28:point=[lat,lon];precision='Coordenadas registradas'
            except (ValueError,TypeError):pass
            if point is None:
                city=index.get((city_norm(x.get('city') or ''),str(x.get('state') or '').upper()))
                if city:point=[city['latitude'],city['longitude']];precision='Centro do município (aproximado)'
            leads.append({**{k:x.get(k) for k in ('id','name','address','city','state','stage','leadBoard','firstMeeting','lastContactAt')},'point':point,'precision':precision})
        return {'leads':leads,'municipalitiesAvailable':bool(cities)}
    @app.post('/api/v23/finance/{rid}/settle')
    def settle_finance(rid:str,b:FinanceSettlement,c=Depends(ctx)):
        d,u,_=c;role(u,managers)
        if str(b.settledOn)>g['business_day']():raise HTTPException(422,'A data de liquidação não pode estar no futuro.')
        r=d.scalar(select(R).where(R.org_id==u.org_id,R.kind=='transactions',R.id==rid).with_for_update())
        if not r:raise HTTPException(404,'Lançamento não encontrado.')
        x=json.loads(r.body)
        if payment_state(x)!='pending':raise HTTPException(409,'Lançamento já liquidado ou cancelado.')
        if x.get('externalId'):raise HTTPException(409,'Cobrança vinculada a provedor: confirme a baixa pelo provedor.')
        x.update(paid=True,status='Pago',settledOn=str(b.settledOn),method=b.method or x.get('method',''),bankAccount=b.bankAccount)
        r.body=json.dumps(x,ensure_ascii=False);r.updated=utc()
        g['sv_cf_settled'](d,u,r,x)
        audit(d,u,u.org_id,'finance.settle',{'id':rid,'settledOn':str(b.settledOn)});d.commit();return serial(r)
    @app.post('/api/v23/finance/{rid}/split')
    def split_finance(rid:str,b:FinanceSplit,c=Depends(ctx)):
        from decimal import Decimal,ROUND_HALF_UP
        d,u,_=c;role(u,managers)
        r=d.scalar(select(R).where(R.org_id==u.org_id,R.kind=='transactions',R.id==rid).with_for_update())
        if not r:raise HTTPException(404,'Lançamento não encontrado.')
        x=json.loads(r.body)
        if payment_state(x)!='pending' or x.get('installmentGroup') or x.get('externalId') or x.get('commissionId') or x.get('financingId') or x.get('purchaseId'):raise HTTPException(409,'Somente lançamento em aberto, ainda não parcelado e sem cobrança externa.')
        total=int((Decimal(str(x.get('amount') or 0))*100).quantize(Decimal('1'),rounding=ROUND_HALF_UP))
        entry=int((Decimal(str(b.entry))*100).quantize(Decimal('1'),rounding=ROUND_HALF_UP))
        if (b.count==1 and not entry) or entry>=total or total-entry<b.count:raise HTTPException(422,'Valor insuficiente para as parcelas.')
        if entry and not b.entryDue:raise HTTPException(422,'Informe o vencimento da entrada.')
        each,rest=divmod(total-entry,b.count)
        parts=[]
        if entry:parts.append((entry,b.entryDue,'Entrada',b.entryMethod or x.get('method','')))
        for i in range(b.count):parts.append((each+(rest if i==b.count-1 else 0),installment_date(b.firstDue,i),f'Parcela {i+1}/{b.count}',b.method or x.get('method','')))
        result=[]
        for i,(cents,due,label,method) in enumerate(parts):
            data={**x,'name':str(x.get('name','Lançamento'))[:300]+' — '+label,'amount':cents/100,'due':str(due),'method':method,'installmentGroup':rid,'installmentNumber':i+1,'installmentCount':len(parts),'paid':False,'status':'Previsto'}
            target=r if i==0 else R(org_id=u.org_id,kind='transactions',body='{}')
            target.body=json.dumps(data,ensure_ascii=False);target.updated=utc()
            if i:d.add(target)
            d.flush();result.append(serial(target))
        audit(d,u,u.org_id,'finance.split',{'id':rid,'count':len(parts)});d.commit();return result
    @app.get('/api/v23/finance/operations')
    def finance_operations(c=Depends(ctx)):
        d,u,_=c;role(u,managers)
        from collections import defaultdict
        tx=defaultdict(list)
        for r in d.scalars(select(R).where(R.org_id==u.org_id,R.kind=='transactions')):
            x=serial(r)
            if x.get('proposalId'):tx[x['proposalId']].append(x)
        projects=[]
        for rid,rows in tx.items():
            p=d.scalar(select(R).where(R.org_id==u.org_id,R.kind=='proposals',R.id==rid))
            if not p:continue
            x=serial(p);f=cashflow(rows)
            cost=x.get('cost') if g['sv351_can_cost'](u) else None
            projects.append({'id':rid,'name':x.get('name') or next((z.get('name') for z in rows if z.get('name')),'Projeto'),'sale':x.get('price'),'estimatedCost':cost,'received':f['financeIn'],'receivable':f['financePendingIn'],'paid':f['financeOut'],'payable':f['financePendingOut'],'cashResult':round(f['financeIn']-f['financeOut'],2)})
        projects.sort(key=lambda z:-float(z.get('sale') or 0))
        comm=[]
        for r in d.scalars(select(R).where(R.org_id==u.org_id,R.kind=='commissions')):
            x=serial(r);st=g['sv_cf_state'](d,u.org_id,'commissions',x);comm.append({**x,'status':st,'paid':st=='Pago'})
        active=[x for x in comm if norm(x.get('status')) not in ('cancelado','cancelada','estornado','estornada')]
        return {'projects':projects[:100],'projectCount':len(projects),'commissionPending':round(sum(float(x.get('amount') or 0) for x in active if not x['paid']),2),'commissionPaid':round(sum(float(x.get('amount') or 0) for x in active if x['paid']),2),'commissionCount':len(active),'commissionRate':prefs(d,u.org_id).commissionPct if g['sv351_can_cost'](u) else None}
    @app.get('/api/v23/finance')
    def finance(start:date|None=None,end:date|None=None,c=Depends(ctx)):
        d,u,_=c;role(u,managers)
        if start and end and start>end:raise HTTPException(422,'Período inválido.')
        from stability_v19 import finance_match
        from collections import defaultdict
        today=g['business_day']();week_end=str(date.fromisoformat(today)+timedelta(days=7))
        rows=[];realized=[];unknown_settlement=0;undated=0
        for r in d.scalars(select(R).where(R.org_id==u.org_id,R.kind=='transactions').execution_options(yield_per=250)):
            x=serial(r)
            if payment_state(x)=='paid':
                day=str(x.get('settledOn') or '')[:10]
                if not day:unknown_settlement+=1
                elif (not start or day>=str(start)) and (not end or day<=str(end)):realized.append(x)
            if finance_match(x,'undated',today=today):undated+=1
            if finance_match(x,start=start,end=end,today=today):rows.append(x)
        f=cashflow(rows);actual=cashflow(realized)
        alerts={};counts={}
        for key in ('receivable','payable','paid','overdue','today','undated','cancelled'):
            matches=[x for x in rows if finance_match(x,key,today=today)]
            counts[key]=len(matches)
            if key in ('overdue','today','undated'):
                z=cashflow(matches);alerts[key]={'count':len(matches),'receivable':z['financePendingIn'],'payable':z['financePendingOut']}
        upcoming=[x for x in rows if payment_state(x)=='pending' and today<str(x.get('due') or '')[:10]<=week_end]
        z=cashflow(upcoming);alerts['upcoming']={'count':len(upcoming),'receivable':z['financePendingIn'],'payable':z['financePendingOut']}
        months=defaultdict(list);categories=defaultdict(list)
        for x in rows:
            day=str(x.get('due') or '')[:10]
            if day and payment_state(x)!='cancelled':months[day[:7]].append(x)
            if norm(x.get('type')) in ('saida','despesa') and payment_state(x)!='cancelled':categories[str(x.get('category') or 'Sem categoria')].append(x)
        monthly=[]
        for key,group in sorted(months.items())[-12:]:
            m=cashflow(group);monthly.append({'month':key,'received':m['financeIn'],'paid':m['financeOut'],'receivable':m['financePendingIn'],'payable':m['financePendingOut']})
        expense_categories=[]
        for key,group in categories.items():
            m=cashflow(group);expense_categories.append({'name':key,'paid':m['financeOut'],'payable':m['financePendingOut']})
        expense_categories.sort(key=lambda x:-(x['paid']+x['payable']))
        return {'received':f['financeIn'],'paid':f['financeOut'],'receivable':f['financePendingIn'],'payable':f['financePendingOut'],'balance':round(f['financeIn']-f['financeOut'],2),'projectedBalance':round(f['financeIn']+f['financePendingIn']-f['financeOut']-f['financePendingOut'],2),'overdue':counts['overdue'],'undated':undated,'counts':counts,'total':len(rows),'alerts':alerts,'monthly':monthly,'expenseCategories':expense_categories[:8],'today':today,'settlement':{'received':actual['financeIn'],'paid':actual['financeOut'],'balance':round(actual['financeIn']-actual['financeOut'],2),'unknownDate':unknown_settlement},'basis':'Vencimento cadastrado; não é data de liquidação bancária.'}
    @app.get('/api/v23/appointments/export')
    def export_agenda(c=Depends(ctx)):
        d,u,_=c;role(u,commercial|{'technician'});buf=io.StringIO();w=csv.writer(buf);keys=['name','date','time','location','status','notes'];w.writerow(keys)
        def safe(v):
            s=str(v or '');return "'"+s if s.lstrip().startswith(('=','+','-','@','\t','\r')) else s
        for r in d.scalars(select(R).where(R.org_id==u.org_id,R.kind=='appointments')):
            x=serial(r);w.writerow([safe(x.get(k)) for k in keys])
        return Response('\ufeff'+buf.getvalue(),media_type='text/csv; charset=utf-8',headers={'Content-Disposition':'attachment; filename=agendamentos.csv'})
    @app.post('/api/v23/appointments/import')
    def import_agenda(b:AgendaImport,c=Depends(ctx)):
        d,u,_=c;role(u,commercial);reader=csv.DictReader(io.StringIO(b.csvText.lstrip('\ufeff')));keys={'name','date','time','location','status','notes'}
        if not reader.fieldnames or not {'name','date'}<=set(reader.fieldnames) or not set(reader.fieldnames)<=keys:raise HTTPException(422,'CSV precisa de name,date e opcionalmente time,location,status,notes.')
        data=[]
        for i,row in enumerate(reader):
            if i>=1000:raise HTTPException(422,'Máximo de 1000 compromissos por importação.')
            if not row.get('name') or not row.get('date') or None in row:raise HTTPException(422,f'Linha {i+2} inválida.')
            row=g['clean']('appointments',{k:v for k,v in row.items() if v is not None});row.setdefault('status','Agendada');row['assignedTo']=u.name
            if row.get('time'):
                try:datetime.strptime(row['time'],'%H:%M')
                except ValueError:raise HTTPException(422,f'Horário inválido na linha {i+2}.')
            g['sv351_stamp'](d,u,'appointments',row);data.append(row)
        for row in data:d.add(R(org_id=u.org_id,kind='appointments',body=json.dumps(row,ensure_ascii=False)))
        audit(d,u,u.org_id,'appointments.import',{'count':len(data)});d.commit();return {'added':len(data)}
