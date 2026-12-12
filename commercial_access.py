"""Commercial team assignment, record scoping and price visibility."""
from collections import Counter
from fastapi import HTTPException
from sqlalchemy import Column, String, select, func, and_, or_, not_, event, cast
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Session, with_loader_criteria

SCOPED={'leads','proposals','contacts','notes','appointments','tasks','messages','commissions','financings','contracts','documents','transactions','installations','purchases','deliveries','engineering','homologations','workorders','plants','maintenance','subscriptions'}
COST_KEYS={'financeServiceSurcharge','financeServicePct','financeRatePct','financeBasePrice','financeSurcharge','laborMode','laborSmallMax','laborSmallRate','laborSmallBelow','laborSmallPct','laborBelowRate','roofLaborPct','cost','unitPrice','catalogUnitPrice','overridePrice','manualPrice','priceSource','priceChangedBy','equipmentTotal','labor','expenses','marginPct','margin','marginPercent','effectiveMargin','profit','profitPct','estimatedProfit','grossProfit','grossMargin','netMargin','costBreakdown','netProfit','pricePerUnit','unitCost','freight','material','infrastructure','engineeringCost','logisticsCost','taxPct','commissionPct','infraPct','extraDiscount','estimatedCost','stockCost','costPrice','netProfitPct','unit_price','single_price','final_price'}
def can_cost(u):return u.role in {'owner','admin'}
def redact(value, catalog=False):
    if isinstance(value,list):return [redact(x,catalog) for x in value]
    if not isinstance(value,dict):return value
    blocked=COST_KEYS|({'price','total','single_price','unit_price','final_price','costPrice'} if catalog else set())
    result={k:redact(v,catalog) for k,v in value.items() if k not in blocked}
    if catalog and 'price' in value:result['priced']=value['price'] is not None and float(value['price'] or 0)>=0
    return result
def public_record(kind,data,u):
    if can_cost(u):return data
    if kind in ('equipment','kits','suppliers'):return redact(data,True)
    if kind=='proposals':return redact(data)
    return data

def install(g):
    B,U,R=g['Base'],g['User'],g['Record']
    class Assignment(B):
        __tablename__='sv351_sales_team_assignments'
        seller_id=Column(String,primary_key=True)
        org_id=Column(String,nullable=False,index=True)
        supervisor_id=Column(String,nullable=False,index=True)
    B.metadata.create_all(g['engine'])
    def supervisor(d,uid,oid):
        a=d.get(Assignment,uid)
        return a.supervisor_id if a and a.org_id==oid else None
    def assign(d,org,seller_id,manager_id):
        user=d.get(U,seller_id)
        if not user or user.org_id!=org or user.role!='seller':raise HTTPException(422,'Vincule apenas vendedores.')
        if manager_id:
            m=d.get(U,manager_id)
            if not m or m.org_id!=org or m.role!='manager' or m.active!='true':raise HTTPException(422,'Selecione um supervisor ativo da empresa.')
            d.merge(Assignment(seller_id=seller_id,org_id=org,supervisor_id=manager_id))
        else:
            a=d.get(Assignment,seller_id)
            if a and a.org_id==org:d.delete(a)
    def members(d,u):
        ids={u.id}
        # Stored role IDs remain stable: admin = Gerente; manager = Supervisor.
        if u.role=='admin' and u.active=='true':
            ids.update(d.scalars(select(U.id).where(U.org_id==u.org_id,U.role.in_(['manager','seller']))))
        if u.role=='manager' and u.active=='true':
            ids.update(d.scalars(select(Assignment.seller_id).join(U,U.id==Assignment.seller_id).where(Assignment.org_id==u.org_id,Assignment.supervisor_id==u.id,U.org_id==u.org_id,U.role=='seller')))
        return ids
    def set_scope(d,u):
        if u.role not in ('seller','manager','admin'):return
        ids=members(d,u)
        users=d.scalars(select(U).where(U.org_id==u.org_id)).all()
        counts=Counter(x.name for x in users)
        names={x.name for x in users if x.id in ids and counts[x.name]==1}
        names.update(x.email for x in users if x.id in ids)
        d.info['sv351_scope']=(u.org_id,tuple(ids),tuple(names),u.role)
    @event.listens_for(Session,'do_orm_execute')
    def scoped_queries(state):
        scope=state.session.info.get('sv351_scope')
        if not scope or not state.is_select:return
        oid,ids,names,role=scope
        dialect=state.session.get_bind().dialect.name
        def field(table,key):
            if dialect=='postgresql':return func.jsonb_extract_path_text(cast(table.c.body,JSONB),key)
            return func.json_extract(table.c.body,'$.'+key)
        def blank(value):return func.coalesce(value,'')==''
        def own(table,keys):
            explicit=field(table,'ownerUserId')
            legacy=or_(*[field(table,k).in_(names) for k in keys])
            return or_(explicit.in_(ids),and_(blank(explicit),legacy))
        table=R.__table__
        leads=table.alias('sv351_visible_leads')
        lead_ids=select(leads.c.id).where(leads.c.org_id==oid,leads.c.kind=='leads',own(leads,['owner']))
        link=field(table,'leadId');proposal_link=field(table,'proposalId')
        proposals=table.alias('sv351_visible_proposals')
        # Proposal authorship is independent of the customer's assigned salesperson.
        # Never fall back to lead ownership when an explicit author exists.
        def authored(t):
            author=field(t,'sellerUserId')
            return or_(author.in_(ids),and_(blank(author),own(t,['sellerName','owner','author','sellerId'])))
        proposal_ids=select(proposals.c.id).where(proposals.c.org_id==oid,proposals.c.kind=='proposals',authored(proposals))
        linked=or_(proposal_link.in_(proposal_ids),and_(blank(proposal_link),link.in_(lead_ids)),and_(blank(link),blank(proposal_link),or_(own(table,['owner','assignedTo','author','sellerId']),field(table,'sellerUserId').in_(ids),and_(table.c.kind.in_(('tasks','appointments')),or_(field(table,'assignedTo').in_(ids),field(table,'assignedTo').in_(names))))))
        scoped_kinds=SCOPED if role!='admin' else {'leads','proposals','contacts','notes','appointments','tasks','messages','commissions','financings','contracts','documents','transactions','installations','purchases','deliveries','engineering','homologations','workorders','plants','maintenance','subscriptions'}
        visible=or_(not_(table.c.kind.in_(scoped_kinds)),and_(table.c.kind=='leads',own(table,['owner'])),and_(table.c.kind=='proposals',authored(table)),and_(table.c.kind.not_in(('leads','proposals')),linked))
        # Managers keep unrelated operational/financial records; linked records
        # still obey proposal scope. Standalone records are not proposals.
        if role=='admin':
            visible=or_(visible,and_(table.c.kind.not_in(('leads','proposals')),blank(link),blank(proposal_link)))
        # Apply to every ORM Record query, including lists, counts, lookups, exports and joined reports.
        state.statement=state.statement.options(with_loader_criteria(R,visible,include_aliases=True))
    def visible_lead_ids(d,oid):
        return set(d.scalars(select(R.id).where(R.org_id==oid,R.kind=='leads')))
    def stamp(d,u,kind,data,old=None):
        if kind not in SCOPED:return
        if kind=='leads':
            if u.role=='seller':
                if old and 'owner' in data and data['owner']!=old.get('owner'):raise HTTPException(403,'O vendedor não pode transferir clientes.')
                data['owner']=u.name;data['ownerUserId']=u.id;return
            if old and data.get('owner')==old.get('owner') and old.get('ownerUserId'):
                data['ownerUserId']=old['ownerUserId'];return
            name=data.get('owner') or u.name
            users=d.scalars(select(U).where(U.org_id==u.org_id,U.name==name)).all()
            if name==u.name:target=u
            elif len(users)==1:target=users[0]
            else:
                if u.role in ('manager','admin'):raise HTTPException(422,'Selecione um responsável da sua equipe.')
                return
            if u.role in ('manager','admin') and target.id not in members(d,u):raise HTTPException(403,'Responsável fora da equipe.')
            data['owner']=target.name;data['ownerUserId']=target.id
        elif kind=='proposals' and not old:
            data['ownerUserId']=u.id
        elif not data.get('leadId') and not old:
            data['ownerUserId']=u.id
    g.update(sv351_supervisor=supervisor,sv351_assign=assign,sv351_members=members,sv351_scope=set_scope,sv351_stamp=stamp,sv351_can_cost=can_cost,sv351_redact=redact,sv351_public_record=public_record,sv351_visible_lead_ids=visible_lead_ids)
