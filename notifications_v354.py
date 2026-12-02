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
        def add(key,route,category,title,day,detail='',priority='normal'):
            token=hashlib.sha256(str(key).encode()).hexdigest()
            rows.append(dict(id=token,route=route,category=category,title=str(title or 'Pendência')[:240],day=str(day or today)[:10],detail=str(detail or '')[:600],priority=priority))
        if u.role!='administrative':
            rules={'tasks':('due','Tarefas',lambda x:task_state(x)=='pending'),'leads':('next_contact','Comercial',lambda x:norm(x.get('stage')) not in ('fechado','ganho','venda fechada','perdido')),'appointments':('date','Agenda',lambda x:norm(x.get('status')) not in ('cancelado','cancelada','concluido','concluida','realizado','realizada')),'installations':('due','Operações',lambda x:norm(x.get('status')) not in ('concluido','concluida','cancelado','cancelada')),'alerts':('date','Operações',lambda x:norm(x.get('status')) not in ('resolvido','resolvida')),'transactions':('due','Financeiro',lambda x:payment_state(x)=='pending')}
            rules={k:v for k,v in rules.items() if g['kind_allowed'](k,u)}
            for r in d.scalars(select(R).where(R.org_id==u.org_id,R.kind.in_(rules)).execution_options(yield_per=200)):
                x=json.loads(r.body);field,cat,predicate=rules[r.kind];day=str(x.get(field) or '')[:10]
                if not day or day>horizon or not predicate(x):continue
                if r.kind=='appointments' and day<today:continue
                route={'leads':'pipeline','appointments':'calendar'}.get(r.kind,r.kind)
                add((r.kind,r.id,day),route,cat,x.get('name') or x.get('title'),day,'Atrasado' if day<today else 'Hoje' if day==today else 'Próximos dias','high' if day<today else 'normal')
        if u.role in {'owner','admin'}:
            dx=g['sv354_deye_state'](d,u)
            for x in dx.get('stations',[]):
                if str(x.get('connectionStatus','')).upper()=='OFFLINE':add(('deye',x.get('id')),'deye','Operações',x.get('name'),today,'Usina offline','high')
        if u.role in {'owner','admin','manager','seller','administrative'}:
            for n in g['sv354_admin_notices'](c):add((n['id'],n['message']),n['route'],'Documentação',n['name'],today,n['message'],'high')
        if u.role in {'owner','admin','manager','seller'}:
            for x in g['sv354_discount_notices'](c):
                if x['status']=='pending' and u.role=='manager':label='Desconto aguardando sua aprovação'
                elif x['status'] in ('approved','rejected') and u.role=='seller':label='Desconto aprovado' if x['status']=='approved' else 'Desconto reprovado'
                else:continue
                day=(x.get('decidedAt') or x['created'])[:10]
                if x['status']!='pending' and day<(date.fromisoformat(today)-timedelta(days=30)).isoformat():continue
                add(('discount',x['id'],x['status']),'proposals','Descontos',x.get('clientName') or x['sellerName'],day,label+' · '+str(x['percent'])+'%','high' if x['status']=='pending' else 'normal')
        rows.sort(key=lambda x:(x['priority']!='high',x['day'],x['id']))
        return rows
    @app.get('/api/notifications')
    def inbox(c=Depends(ctx)):
        d,u,_=c;rows=events(c)
        seen=set(d.scalars(select(Read.event_id).where(Read.user_id==u.id)))
        for x in rows:x['read']=x['id'] in seen
        rows.sort(key=lambda x:(x['read'],x['priority']!='high',x['day'],x['id']))
        return {'unread':sum(not x['read'] for x in rows),'total':len(rows),'items':rows[:100]}
    @app.post('/api/notifications/read')
    def mark(b:ReadInput,c=Depends(ctx)):
        d,u,_=c;visible={x['id'] for x in events(c)}
        for key in set(b.ids)&visible:
            if not d.get(Read,(u.id,key)):d.add(Read(user_id=u.id,event_id=key,read_at=g['utc']()))
        d.commit();return {'ok':True}
