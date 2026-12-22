"""Scoped persistent notification inbox; no external network calls."""
import hashlib,json
from datetime import date,timedelta
from fastapi import Depends
from pydantic import BaseModel,Field
from sqlalchemy import Column,String,DateTime,select
from module_summary import norm
from stability_v19 import task_state,payment_state
class ReadInput(BaseModel):
    ids:list[str]=Field(max_length=200)
def install(app,g):
    B,R=g['Base'],g['Record'];ctx=g['context']
    class Read(B):
        __tablename__='sv354_notification_read'
        user_id=Column(String,primary_key=True)
        event_id=Column(String(64),primary_key=True)
        read_at=Column(DateTime,nullable=False)
    B.metadata.create_all(g['engine'])
    def events(c):
        d,u,_=c;today=g['business_day']();horizon=(date.fromisoformat(today)+timedelta(days=3)).isoformat();rows=[]
        def add(key,route,category,title,day,detail='',priority='normal',pending=True):
            if not g['module_enabled'](d,u.org_id,route):return
            token=hashlib.sha256(str(key).encode()).hexdigest()
            rows.append(dict(id=token,route=route,category=category,title=str(title or 'Pendência')[:240],day=str(day or today)[:10],detail=str(detail or '')[:600],priority=priority,pending=pending))
        # Notification audiences are narrower than general read permissions.
        area={'owner':{'tasks','leads','appointments','installations','alerts','transactions','engineering','workorders','purchases','deliveries','maintenance'},'admin':{'tasks','leads','appointments','installations','alerts','transactions','engineering','workorders','purchases','deliveries','maintenance'},'manager':{'tasks','leads','appointments'},'seller':{'tasks','leads','appointments'},'technician':{'tasks','appointments','workorders','installations','maintenance','engineering'},'viewer':set()}
        if u.role in area and area[u.role]:
            terminal={'concluido','concluida','cancelado','cancelada','finalizado','finalizada','realizado','realizada','entregue','recebido','recebida','aprovado','aprovada','comprado','comprada'}
            active=lambda x:norm(x.get('status')) not in terminal
            rules={'tasks':('due','Tarefas',lambda x:task_state(x)=='pending'),'leads':('next_contact','Comercial',lambda x:norm(x.get('stage')) not in ('fechado','ganho','venda fechada','perdido')),'appointments':('date','Agenda',active),'installations':('due','Operações',active),'alerts':('date','Operações',lambda x:norm(x.get('status')) not in terminal|{'resolvido','resolvida'}),'transactions':('due','Financeiro',lambda x:payment_state(x)=='pending'),'engineering':('deadline','Engenharia',active),'workorders':('scheduled','Operações',active),'purchases':('due','Operações',active),'deliveries':('due','Operações',active),'maintenance':('due','Operações',active)}
            rules={k:v for k,v in rules.items() if k in area[u.role] and g['kind_allowed'](k,u)}
            U=g['User'];users=list(d.scalars(select(U).where(U.org_id==u.org_id)))
            unique_name=sum(x.name==u.name for x in users)==1
            mine={u.id,u.email}|({u.name} if unique_name else set())
            lead_owners={}
            def own(x):
                return x.get('ownerUserId')==u.id if x.get('ownerUserId') else x.get('owner') in mine
            def related(x):
                lid=x.get('leadId')
                if not lid:return False
                if lid not in lead_owners:
                    r=d.scalar(select(R).where(R.org_id==u.org_id,R.kind=='leads',R.id==lid))
                    lead_owners[lid]=own(json.loads(r.body)) if r else False
                return lead_owners[lid]
            for r in d.scalars(select(R).where(R.org_id==u.org_id,R.kind.in_(rules)).execution_options(yield_per=200)):
                x=json.loads(r.body);field,cat,predicate=rules[r.kind];day=str(x.get(field) or '')[:10]
                if not day or day>horizon or not predicate(x):continue
                if r.kind=='appointments' and day<today:continue
                assigned=next((x.get(k) for k in ('assignedTo','technician','technicalOwner','owner') if x.get(k)),None)
                if u.role=='owner':
                    pass  # The company owner oversees every responsible user in this tenant.
                elif r.kind=='leads':
                    # A supervisor sees follow-ups from the team, a seller only their own.
                    if u.role!='manager' and not own(x):continue
                elif r.kind in ('tasks','appointments'):
                    if assigned and assigned not in mine:continue
                    if not assigned and not (own(x) or related(x)):continue
                elif r.kind=='transactions':
                    if u.role not in ('owner','admin'):continue
                elif assigned:
                    if assigned not in mine:continue
                elif u.role not in ('owner','admin'):
                    if not own(x):continue
                route={'leads':'pipeline','appointments':'calendar','workorders':'field' if u.role=='technician' else 'workorders'}.get(r.kind,r.kind)
                add((r.kind,r.id,day),route,cat,x.get('name') or x.get('title'),day,'Atrasado' if day<today else 'Hoje' if day==today else 'Próximos dias','high' if day<today else 'normal')
        if u.role in {'owner','admin'}:
            dx=g['sv354_deye_state'](d,u) if g['module_enabled'](d,u.org_id,'deye') else {}
            for x in dx.get('stations',[]):
                if str(x.get('connectionStatus','')).upper()=='OFFLINE':add(('deye',x.get('id')),'deye','Operações',x.get('name'),today,'Usina offline','high')
        if u.role in {'owner','admin','manager','seller','administrative'}:
            for n in (g['sv354_admin_notices'](c) if g['module_enabled'](d,u.org_id,'adminops') else []):add((n['id'],n['message']),n['route'],'Documentação',n['name'],today,n['message'],'high')
        if u.role in {'owner','admin','manager','seller'}:
            for x in (g['sv354_discount_notices'](c) if g['module_enabled'](d,u.org_id,'proposals') else []):
                if x['status']=='pending' and u.role in ('owner','admin'):label='Desconto aguardando sua aprovação'
                elif x['status'] in ('approved','rejected') and u.role in ('owner','admin','seller'):label='Desconto aprovado' if x['status']=='approved' else 'Desconto reprovado'
                else:continue
                day=(x.get('decidedAt') or x['created'])[:10]
                if x['status']!='pending' and day<(date.fromisoformat(today)-timedelta(days=30)).isoformat():continue
                add(('discount',x['id'],x['status']),'proposals','Descontos',x.get('clientName') or x['sellerName'],day,label+' · '+str(x['percent'])+'%','high' if x['status']=='pending' else 'normal',pending=x['status']=='pending')
        for x in g['sv_support_notices'](d,u):add(('support',x['id'],x['day']),'support','Atendimento','O SolarViewer respondeu',x['day'],'Abra a Central de atendimento para ler.',pending=False)
        rows.sort(key=lambda x:(x['priority']!='high',x['day'],x['id']))
        return rows
    @app.get('/api/notifications')
    def inbox(c=Depends(ctx)):
        d,u,_=c;rows=events(c)
        seen=set(d.scalars(select(Read.event_id).where(Read.user_id==u.id)))
        for x in rows:x['read']=x['id'] in seen
        rows.sort(key=lambda x:(x['read'],x['priority']!='high',x['day'],x['id']))
        return {'unread':sum(not x['read'] for x in rows),'pending':sum(x['pending'] for x in rows),'total':len(rows),'items':rows[:100]}
    @app.post('/api/notifications/read')
    def mark(b:ReadInput,c=Depends(ctx)):
        d,u,_=c;visible={x['id'] for x in events(c)}
        for key in set(b.ids)&visible:
            if not d.get(Read,(u.id,key)):d.add(Read(user_id=u.id,event_id=key,read_at=g['utc']()))
        d.commit();return {'ok':True}
