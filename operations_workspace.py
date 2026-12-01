"""Project workspace. One sold proposal = one project, regardless of customer identity."""
import json,uuid
from decimal import Decimal
from fastapi import Depends,HTTPException,UploadFile,File,Form
from fastapi.responses import Response
from sqlalchemy import Column,String,Text,LargeBinary,DateTime,select,func
from sqlalchemy.exc import IntegrityError
from urllib.parse import quote
from stability_v19 import payment_state
from proposal_policy import short_equipment,norm
KINDS=('engineering','homologations','purchases','deliveries','installations','workorders','plants')
CANCEL={'cancelado','cancelada','estornado','estornada'}
DONE={'engineering':{'aprovado','concluido'},'homologations':{'concluido'},'purchases':{'recebido'},'deliveries':{'entregue'},'installations':{'concluida','concluido'},'workorders':{'concluida','concluido'},'plants':{'ativa'}}
def active(rows):
    return [r for r in rows if norm(r.get('status')) not in CANCEL]
def complete(kind,rows):
    rows=active(rows)
    return bool(rows) and all(norm(x.get('status')) in DONE[kind] for x in rows)
def money(rows):
    return float(sum((Decimal(str(x.get('amount') or 0)) for x in rows),Decimal('0')))
def install(app,g):
    R,Base=g['Record'],g['Base'];ctx=g['context'];role=g['req_role'];serial=g['serialize'];utc=g['utc'];audit=g['add_audit']
    managers={'owner','admin','manager'}
    class ProjectFile(Base):
        __tablename__='sv_operations_files'
        id=Column(String,primary_key=True)
        org_id=Column(String,index=True,nullable=False)
        proposal_id=Column(String,index=True,nullable=False)
        category=Column(String,nullable=False)
        name=Column(String,nullable=False)
        mime=Column(String,nullable=False)
        content=Column(LargeBinary,nullable=False)
        created=Column(DateTime,nullable=False)
    Base.metadata.create_all(g['engine'])
    def handoffs(d,oid):
        return g['sv_ops_handoffs'](d,oid)
    def project_records(d,oid):
        maps=handoffs(d,oid);byid={}
        for pid,h in maps.items():
            for k in KINDS:
                if h.get(k):byid[(k,h[k])]=pid
        rows={k:[] for k in (*KINDS,'transactions','proposals','leads','contracts')}
        for r in d.scalars(select(R).where(R.org_id==oid,R.kind.in_(tuple(rows))).order_by(R.created.desc())):
            x=serial(r);x['proposalId']=byid.get((r.kind,r.id),x.get('proposalId')) if r.kind in KINDS else x.get('proposalId')
            rows[r.kind].append(x)
        return maps,rows
    def released(d,oid,h):
        return bool(h.get('contracts') and g['sv_ops_admin_released'](d,oid,h['contracts']))
    def get_project(d,oid,pid,maps=None,rows=None):
        if maps is None:maps,rows=project_records(d,oid)
        h=maps.get(pid)
        p=next((x for x in rows['proposals'] if x['id']==pid),None)
        if not h or not p:raise HTTPException(404,'Obra não encontrada.')
        client=next((x for x in rows['leads'] if x['id']==p.get('leadId')), {})
        snap=g['v17_snapshot'](d,oid,pid) or {}
        rec={k:[x for x in rows[k] if x.get('proposalId')==pid] for k in KINDS}
        ok=released(d,oid,h)
        flags={k:complete(k,v) for k,v in rec.items()}
        stage='Aguardando administrativo' if not ok else 'Entregue' if flags['plants'] else 'Engenharia' if not flags['engineering'] else 'Compras e logística' if not flags['purchases'] or (active(rec['deliveries']) and not flags['deliveries']) else 'Instalação' if not flags['installations'] else 'Vistoria e conexão' if not flags['homologations'] else 'Pronta para entrega'
        materials=[]
        for x in snap.get('items',[]):
            for item in (x.get('kitComponents') or [x]):
                qty=item.get('quantity',0)*(x.get('quantity',1) if x.get('kitComponents') else 1)
                materials.append({'name':item.get('shortName') or short_equipment(item),'quantity':qty,'kind':item.get('kind','')})
        tx=[x for x in rows['transactions'] if x.get('proposalId')==pid and payment_state(x)!='cancelled']
        expenses=[x for x in tx if x.get('type')=='Saída'];income=[x for x in tx if x.get('type')=='Entrada']
        days=[]
        for k in ('engineering','purchases','deliveries','installations','workorders'):
            for x in active(rec[k]):
                if norm(x.get('status')) in DONE[k]:continue
                day=next((str(x[a])[:10] for a in ('deadline','due','scheduled') if x.get(a)),None)
                if day:days.append({'date':day,'name':x.get('name',''),'kind':k})
        days.sort(key=lambda x:x['date'])
        return {'id':pid,'contractId':h.get('contracts'),'leadId':p.get('leadId'),'name':client.get('name') or 'Cliente','address':client.get('address') or snap.get('deliveryCity') or '', 'city':snap.get('deliveryCity') or '', 'kwp':p.get('kwp'),'panels':snap.get('panels',p.get('panels')),'inverter':snap.get('inverter',p.get('inverter')),'phases':snap.get('phases'),'area':snap.get('installationArea'),'released':ok,'stage':stage,'flags':flags,'records':rec,'materials':materials,'schedule':days,'overdue':any(x['date']<g['business_day']() for x in days),'finance':{'sale':p.get('price',0),'estimatedCost':snap.get('cost',p.get('cost',0)),'expensesRecorded':money(expenses),'expensesPaid':money([x for x in expenses if payment_state(x)=='paid']),'receiptsPaid':money([x for x in income if payment_state(x)=='paid']),'purchaseTotal':money(active(rec['purchases'])),'transactions':tx}}
    def resolve(d,oid,kind,rid,data):
        maps=handoffs(d,oid)
        pid=next((p for p,h in maps.items() if h.get(kind)==rid and rid),None)
        return pid or data.get('proposalId') or ''
    def validate(d,u,kind,data,rid=None,old=None):
        if kind not in KINDS:return
        prev=resolve(d,u.org_id,kind,rid,old or {}) if old is not None else ''
        pid=resolve(d,u.org_id,kind,rid,data)
        if prev and (not pid or prev!=pid or ('proposalId' in data and data['proposalId']!=prev)):
            raise HTTPException(409,'O vínculo da obra é permanente.')
        # Infer only exact record links, never infer by customer alone.
        for field,k in [('installationId','installations'),('purchaseId','purchases')]:
            if data.get(field):
                link=g['get_record'](d,u.org_id,k,str(data[field]))
                linked=resolve(d,u.org_id,k,link.id,json.loads(link.body))
                if linked and pid and linked!=pid:raise HTTPException(422,'Registro pertence a outra obra.')
                if linked:pid=linked
        if not pid:return
        h=handoffs(d,u.org_id).get(pid)
        if not h:raise HTTPException(422,'Selecione uma proposta vendida.')
        p=json.loads(g['get_record'](d,u.org_id,'proposals',pid).body)
        if data.get('leadId') and data['leadId']!=p.get('leadId'):raise HTTPException(422,'Obra de outro cliente.')
        data.update(proposalId=pid,leadId=p.get('leadId'))
        if not released(d,u.org_id,h):
            if norm(data.get('status')) not in ('','pendente') or float(data.get('progress') or 0)>0:
                raise HTTPException(409,'Aguarde a liberação administrativa da obra.')
        if kind=='installations' and norm(data.get('status')) in ('em execucao','concluida','concluido'):
            p=get_project(d,u.org_id,pid)
            if not p['flags']['engineering']:raise HTTPException(409,'A engenharia deve liberar a execução.')
            if any(active(p['records'][k]) and not p['flags'][k] for k in ('purchases','deliveries')):raise HTTPException(409,'Confira as compras e entregas antes da execução.')
            if norm(data.get('status')) in ('concluida','concluido'):data['progress']=100
        if kind=='plants' and norm(data.get('status'))=='ativa':
            p=get_project(d,u.org_id,pid)
            if not all(p['flags'][k] for k in ('engineering','homologations','installations')):raise HTTPException(409,'Conclua engenharia, instalação e homologação antes de ativar a usina.')
            if any(active(p['records'][k]) and not p['flags'][k] for k in ('purchases','deliveries','workorders')):raise HTTPException(409,'Existem pendências de compras, entregas ou ordens de serviço.')
        if kind=='purchases' and old and old.get('transactionId') and (any(data.get(k)!=old.get(k) for k in ('amount','supplierId')) or norm(data.get('status')) in CANCEL):
            raise HTTPException(409,'Compra vinculada ao financeiro. Preserve o valor e fornecedor registrados.')
    g['sv_ops_validate']=validate
    def protect(d,u,kind,rid,data):
        if kind in KINDS and resolve(d,u.org_id,kind,rid,data):raise HTTPException(409,'Registro da obra: preserve o histórico e utilize o cancelamento.')
    g['sv_ops_protect']=protect
    def field_guard(d,u,rid,data):
        pid=resolve(d,u.org_id,'workorders',rid,data)
        if pid and not released(d,u.org_id,handoffs(d,u.org_id).get(pid,{})):raise HTTPException(409,'Obra aguardando liberação administrativa.')
    g['sv_ops_field_guard']=field_guard
    def visible(d,u,p):
        from team_access import RESOURCE,level
        p['records']={k:v if level(u,RESOURCE[k]) else [] for k,v in p['records'].items()}
        if not level(u,'finance'):p['finance']={'sale':0,'estimatedCost':0,'expensesRecorded':0,'expensesPaid':0,'receiptsPaid':0,'purchaseTotal':0,'transactions':[]}
        if not max(level(u,'purchases'),level(u,'engineering')):p['materials']=[]
        return p
    @app.get('/api/operations')
    def workspace(c=Depends(ctx)):
        d,u,_=c;role(u,managers);maps,rows=project_records(d,u.org_id)
        projects=[get_project(d,u.org_id,p['id'],maps,rows) for p in rows['proposals'] if p['id'] in maps]
        return {'projects':[{k:v for k,v in p.items() if k not in ('materials','finance','records')} for p in projects],'records':{k:rows[k] if g['sv_staff_level'](u, __import__('team_access').RESOURCE[k]) else [] for k in KINDS},'unlinked':{k:[x for x in rows[k] if not x.get('proposalId')] if g['sv_staff_level'](u,__import__('team_access').RESOURCE[k]) else [] for k in KINDS}}
    @app.get('/api/operations/{pid}')
    def detail(pid:str,c=Depends(ctx)):
        d,u,_=c;role(u,managers);p=get_project(d,u.org_id,pid)
        p['documents']=[{'id':x.id,'name':x.name,'category':x.category,'created':x.created.isoformat()} for x in d.scalars(select(ProjectFile).where(ProjectFile.org_id==u.org_id,ProjectFile.proposal_id==pid).order_by(ProjectFile.created.desc()))]
        if not max(g['sv_staff_level'](u,'engineering'),g['sv_staff_level'](u,'administrative')):p['documents']=[]
        return visible(d,u,p)
    @app.post('/api/operations/{pid}/purchase/{rid}/payable')
    def payable(pid:str,rid:str,c=Depends(ctx)):
        d,u,_=c;role(u,managers);p=get_project(d,u.org_id,pid)
        if not p['released']:raise HTTPException(409,'Aguarde a liberação administrativa.')
        if not any(x['id']==rid for x in p['records']['purchases']):raise HTTPException(404,'Compra não vinculada à obra.')
        r=d.scalar(select(R).where(R.org_id==u.org_id,R.kind=='purchases',R.id==rid).with_for_update())
        x=json.loads(r.body)
        if x.get('transactionId'):
            tx=g['get_record'](d,u.org_id,'transactions',x['transactionId'])
            return {'transactionId':tx.id}
        if norm(x.get('status')) not in ('comprado','recebido') or float(x.get('amount') or 0)<=0:raise HTTPException(409,'Confirme a compra e o valor antes de lançar.')
        tid=str(uuid.uuid5(uuid.NAMESPACE_URL,'solarviewer:purchase:'+u.org_id+':'+rid))
        body={'name':'Compra — '+x['name'],'type':'Saída','amount':x['amount'],'category':'Materiais da obra','status':'Previsto','paid':False,'leadId':p['leadId'],'proposalId':pid,'purchaseId':rid}
        if x.get('due'):body['due']=x['due']
        tx=R(id=tid,org_id=u.org_id,kind='transactions',body=json.dumps(body,ensure_ascii=False));d.add(tx)
        try:d.flush()
        except IntegrityError:d.rollback();raise HTTPException(409,'Lançamento concorrente. Atualize a página.') from None
        x.update(transactionId=tid,proposalId=pid);r.body=json.dumps(x,ensure_ascii=False);r.updated=utc()
        audit(d,u,u.org_id,'operations.purchase.payable',{'id':rid,'transactionId':tid});d.commit();return {'transactionId':tid}
    @app.post('/api/operations/{pid}/documents',status_code=201)
    async def upload(pid:str,category:str=Form(...),file:UploadFile=File(...),c=Depends(ctx)):
        d,u,_=c;role(u,managers);p=get_project(d,u.org_id,pid)
        if not p['released']:raise HTTPException(409,'Aguarde a liberação administrativa.')
        if category not in ('Vistoria técnica','Projeto elétrico','ART/TRT/RRT','Homologação','Comissionamento','Entrega','Outro'):raise HTTPException(422,'Categoria inválida.')
        if (d.scalar(select(func.count()).select_from(ProjectFile).where(ProjectFile.org_id==u.org_id,ProjectFile.proposal_id==pid)) or 0)>=40:raise HTTPException(409,'Limite de 40 documentos por obra.')
        raw=await file.read(5*1024*1024+1)
        if len(raw)>5*1024*1024:raise HTTPException(413,'Limite de 5 MB.')
        if raw.startswith(b'%PDF-'):mime='application/pdf'
        else:
            from v17 import safe_image
            raw=safe_image(raw);mime='image/jpeg'
        name=(file.filename or 'arquivo').replace(chr(92),'/').split('/')[-1][:150]
        x=ProjectFile(id=str(uuid.uuid4()),org_id=u.org_id,proposal_id=pid,category=category,name=name,mime=mime,content=raw,created=utc());d.add(x)
        audit(d,u,u.org_id,'operations.document',{'id':pid,'category':category});d.commit();return {'id':x.id}
    @app.get('/api/operations/{pid}/documents/{fid}')
    def download(pid:str,fid:str,c=Depends(ctx)):
        d,u,_=c;role(u,managers);x=d.get(ProjectFile,fid)
        if not x or x.org_id!=u.org_id or x.proposal_id!=pid:raise HTTPException(404,'Documento indisponível.')
        return Response(x.content,media_type=x.mime,headers={'Content-Disposition':"attachment; filename*=UTF-8''"+quote(x.name),'X-Content-Type-Options':'nosniff'})
