"""Tenant-scoped staff permissions. Explicit allow-list for managed profiles.
Legacy staff keep their original privileges until the company reviews their access.
The HTTP gate is authoritative; the existing business rules remain in force.
"""
import json,re
from fastapi import Depends,HTTPException
from pydantic import BaseModel,Field
from sqlalchemy import Column,String,Text,Boolean,DateTime,select,delete
GROUPS={
 'dashboard':'Visão geral','commercial':'Comercial','calendar':'Agenda e tarefas','catalog':'Catálogo e fornecedores',
 'administrative':'Administrativo e contratos','operations':'Central de operações','engineering':'Engenharia e homologação',
 'purchases':'Compras e suprimentos','logistics':'Logística','installations':'Instalações e ordens de serviço','field':'Área do técnico',
 'finance':'Financeiro, comissões e financiamentos','post_sale':'Pós-venda e monitoramento','files':'Arquivos internos',
 'reports':'Relatórios gerais','assistant':'Assistente e comunicação','marketing':'Marketing e metas'}
ACTIONS={'approveSale':'Aprovar propostas e registrar venda','releaseAdmin':'Liberar/reabrir processo administrativo','approvePurchase':'Confirmar compras e gerar conta a pagar','export':'Exportar dados dos setores autorizados','delete':'Excluir registros permitidos'}
def preset(**kw):return {'dashboard':1,**kw}
PROFILES={
 'admin':('Administrador',{k:2 for k in GROUPS},list(ACTIONS)),
 'manager':('Gestor',{k:2 for k in GROUPS},list(ACTIONS)),
 'commercial_manager':('Gerente comercial',preset(commercial=2,calendar=2,catalog=1),['approveSale']),
 'seller':('Comercial',preset(commercial=2,calendar=2,catalog=1),[]),
 'administrative':('Administrativo e Financeiro',preset(administrative=2,finance=2,commercial=1),['releaseAdmin']),
 'finance':('Financeiro',preset(finance=2,commercial=1),[]),
 'engineering':('Engenharia',preset(operations=1,engineering=2,commercial=1,catalog=1),[]),
 'operations_manager':('Operações e Engenharia',preset(operations=1,engineering=2,purchases=2,logistics=2,installations=2,field=2,post_sale=2,commercial=1,catalog=2,calendar=2),[]),
 'buyer':('Comprador',preset(operations=1,purchases=2,catalog=2,commercial=1,logistics=1),[]),
 'technician':('Técnico',preset(field=2),[]),
 'viewer':('Somente leitura',preset(),[])
}
VISIBLE_PROFILES=('admin','manager','seller','administrative','operations_manager','technician')
PROFILE_ALIASES={'commercial_manager':'seller','finance':'administrative','engineering':'operations_manager','buyer':'operations_manager','viewer':'seller'}
PROFILE_DESCRIPTIONS={'admin':'Controle geral, configurações e equipe.','manager':'Supervisão de setores, relatórios e aprovações.','seller':'Leads, negociações, propostas e agenda.','administrative':'Documentação, contratos, contas e financiamentos.','operations_manager':'Engenharia, homologação, suprimentos e execução.','technician':'Ordens de serviço atribuídas e registros de campo.'}
RESOURCE={
 'leads':'commercial','contacts':'commercial','proposals':'commercial','notes':'commercial','messages':'assistant',
 'tasks':'calendar','appointments':'calendar','equipment':'catalog','kits':'catalog','suppliers':'catalog',
 'contracts':'administrative','documents':'administrative','engineering':'engineering','homologations':'engineering',
 'purchases':'purchases','deliveries':'logistics','installations':'installations','workorders':'installations',
 'transactions':'finance','commissions':'finance','financings':'finance','subscriptions':'finance',
 'plants':'post_sale','alerts':'post_sale','maintenance':'post_sale','campaigns':'marketing','goals':'marketing'}
PAGES={**RESOURCE,'dashboard':'dashboard','prospecting':'commercial','pipeline':'commercial','calendar':'calendar','solarcalc':'commercial','marketplace':'catalog','adminops':'administrative','operations':'operations','field':'field','monitoring':'post_sale','deye':'post_sale','clientportal':'post_sale','files':'files','insights':'reports','assistant':'assistant','api-center':'commercial'}
SAFE={'/api/auth/me','/api/auth/logout','/api/auth/change-password','/api/billing/plans'}
def fail(message='Acesso não autorizado para este perfil.'):raise HTTPException(403,message)
def access(u):return getattr(u,'_sv_staff_access',None)
def level(u,group):
    a=access(u)
    return 2 if not a or u.role in ('owner','admin') else a['permissions'].get(group,0)
def action(u,key):
    a=access(u)
    return not a or u.role in ('owner','admin') or key in a['actions']
def require_action(u,key):
    if not action(u,key):fail('Ação não autorizada para este perfil.')
def require(u,group,n=1):
    if level(u,group)<n:fail()
def managed_agent(u):
    a=access(u)
    return bool(a and a['profile']=='seller' and u.role not in ('owner','admin'))
def assigned_only(u):
    a=access(u)
    return u.role=='technician' or bool(a and a['profile']=='technician' and u.role not in ('owner','admin'))
def guard_record(u,kind,data,old=None):
    if not access(u) or u.role in ('owner','admin'):return
    if kind=='proposals' and data.get('status') in ('Aprovada','Vendida') and (not old or old.get('status')!=data['status']):require_action(u,'approveSale')
    if kind=='leads' and data.get('stage') in ('Fechado','Ganho','Venda fechada') and (not old or old.get('stage')!=data['stage']):require_action(u,'approveSale')
    if kind=='purchases' and data.get('status') in ('Comprado','Recebido') and (not old or old.get('status')!=data['status']):require_action(u,'approvePurchase')
def gate(u,path,method):
    a=access(u)
    if path in SAFE:return
    if a and a['mustChangePassword']:fail('Troque a senha temporária antes de acessar o CRM.')
    if not a or u.role in ('owner','admin'):return
    write=2 if method not in ('GET','HEAD') else 1
    # Account-level configuration and other unclassified endpoints are denied.
    if path in ('/api/team','/api/org','/api/resources') and method=='GET':return
    if path=='/api/dashboard' and method=='GET':require(u,'dashboard');return
    m=re.fullmatch(r'/api/r/([^/]+)(?:/[^/]+)?',path)
    if m:
        k=m[1]
        if k not in RESOURCE:fail()
        require(u,RESOURCE[k],write)
        if method=='DELETE':require_action(u,'delete')
        return
    m=re.fullmatch(r'/api/module-summary/([^/]+)',path)
    if m:
        group=PAGES.get(m[1])
        if not group:fail()
        require(u,group);return
    m=re.fullmatch(r'/api/exports/([^/]+)\.csv',path)
    if m and method=='GET':
        require_action(u,'export')
        if m[1] not in RESOURCE:fail()
        require(u,RESOURCE[m[1]]);return
    m=re.fullmatch(r'/api/v16/drafts/([^/]+)',path)
    if m:
        if m[1] not in RESOURCE:fail()
        require(u,RESOURCE[m[1]],write);return
    if path=='/api/search':fail('Use a pesquisa dentro dos módulos autorizados.')
    if path=='/api/v23/setup-status' and method=='GET':require(u,'commercial');return
    if path in ('/api/v23/preferences','/api/v23/proposal-timing','/api/v23/quote-rules','/api/proposal-policy') and method=='GET':require(u,'commercial');return
    if path in ('/api/proposal-policy/clients','/api/v23/proposal-activity','/api/v23/lead-map','/api/v16/duplicates') or path.startswith('/api/v23/pipeline') or re.fullmatch(r'/api/v23/leads/[^/]+/(contact|lost|reactivate)',path):
        require(u,'commercial',1 if path=='/api/v16/duplicates' else write);return
    if path.startswith('/api/prospect/'):require(u,'commercial',write);return
    if path=='/api/prospect':require(u,'commercial',write);return
    if path=='/api/import/leads':require(u,'commercial',2);return
    if path.startswith('/api/v17/quotes') or re.fullmatch(r'/api/v23/proposals/[^/]+/(sold|renew|delivered)',path) or re.fullmatch(r'/api/proposals/[^/]+/pdf',path):
        require(u,'commercial',write)
        if path.endswith(('/sold','/handoff')):require_action(u,'approveSale')
        return
    if path.startswith('/api/pdf-templates'):
        if method=='GET' and (path=='/api/pdf-templates' or re.fullmatch(r'/api/pdf-templates/(variables|[^/]+)',path)):require(u,'commercial');return
        if method=='POST' and re.fullmatch(r'/api/pdf-templates/[^/]+/proposal/[^/]+',path):require(u,'commercial',2);return
        fail()
    if path.startswith('/api/proposal-grid/') or path.startswith('/api/v22/municipalities') or path in ('/api/v22/irradiance','/api/v21/municipality','/api/v21/irradiance','/api/v21/kits/suggest','/api/v21/finance/simulate','/api/advanced/solar') or path.startswith('/api/v16/lookup/') or path.startswith('/api/v21/bill/'):
        if not any(level(u,k) for k in ('commercial','engineering','administrative')):fail()
        return
    if path=='/api/v17/catalog' and method=='GET' or re.fullmatch(r'/api/v17/catalog/[^/]+/photo',path) and method=='GET':
        if not max(level(u,'catalog'),level(u,'commercial')):fail()
        return
    if path.startswith('/api/fortlev/'):
        if path in ('/api/fortlev/status','/api/fortlev/catalog','/api/fortlev/surfaces','/api/fortlev/surfaces/check','/api/fortlev/kits') or path.startswith('/api/fortlev/candidates/'):
            if not max(level(u,'catalog'),level(u,'commercial')):fail()
            return
        if path=='/api/fortlev/import-catalog':require(u,'catalog',2);return
        fail()
    if path.startswith('/api/v21/stock/') or path=='/api/import/supplier-catalog' or path=='/api/v17/catalog/demo' or path.startswith('/api/v17/catalog/'):
        require(u,'catalog',write);return
    if path.startswith('/api/v23/finance') or path.startswith('/api/v23/commercial-finance'):
        if path in ('/api/v23/commercial-finance/rules','/api/v23/commercial-finance/banks') and method!='GET':fail('Configuração reservada à administração.')
        require(u,'finance',write);return
    if path.startswith('/api/sv26/'):
        if path=='/api/sv26/notifications':
            if not max(level(u,'commercial'),level(u,'administrative')):fail()
            return
        if path.startswith('/api/sv26/intake/') or re.fullmatch(r'/api/sv26/admin/[^/]+/(step/[^/]+|submit|docs/[^/]+|extract)',path):
            # Existing seller business rules enforce pre-submission intake only.
            if u.role=='seller' and level(u,'commercial')>=write:return
        if path.startswith('/api/sv26/admin') or path=='/api/sv26/clicksign-config' and method=='GET':
            require(u,'administrative',write)
            if path.endswith(('/release','/reopen')):require_action(u,'releaseAdmin')
            if method=='DELETE':require_action(u,'delete')
            return
        fail()
    if path.startswith('/api/sv272/excel'):
        require(u,'administrative',write);return
    if path.startswith('/api/operations'):
        require(u,'operations')
        if re.fullmatch(r'/api/operations/[^/]+/purchase/[^/]+/payable',path):
            require(u,'purchases',2);require_action(u,'approvePurchase');return
        if '/documents' in path:
            if max(level(u,'engineering'),level(u,'administrative'))<write:fail()
            return
        if method!='GET':fail()
        return
    if path.startswith('/api/advanced/field') or path.startswith('/api/v17/work/'):
        if max(level(u,'field'),level(u,'installations'))<write:fail()
        return
    if path.startswith('/api/v23/appointments/'):
        require(u,'calendar',write)
        if path.endswith('/export'):require_action(u,'export')
        return
    if path.startswith('/api/monitoring/readings') or path=='/api/advanced/readings-import' or path.startswith('/api/v16/deye'):
        require(u,'post_sale',write)
        if path.endswith(('/connect','/disconnect')):fail()
        return
    if path.startswith('/api/advanced/portal-links') or path.startswith('/api/v17/client-accounts'):
        require(u,'post_sale',write);return
    if path.startswith('/api/v16/files'):
        require(u,'files',write);return
    if path in ('/api/ai/draft','/api/v16/chats','/api/integrations/whatsapp/send','/api/integrations/email/send'):
        require(u,'assistant',write);return
    if path in ('/api/advanced/overview','/api/v21/report','/api/v21/report/export'):
        # Existing reports aggregate all sectors; do not expose partial-profile data.
        require(u,'reports')
        for group in ('commercial','calendar','finance','installations','engineering','purchases','post_sale'):require(u,group)
        if path.endswith('/export'):require_action(u,'export')
        return
    fail()

class ResetPassword(BaseModel):
    password:str=Field(min_length=12,max_length=128)
def install(app,g):
    Base=g['Base'];User=g['User'];Session=g['LoginSession'];role=g['req_role'];utc=g['utc'];audit=g['add_audit']
    class StaffAccess(Base):
        __tablename__='sv_staff_access'
        id=Column(String,primary_key=True)
        profile=Column(String,nullable=False)
        permissions=Column(Text,nullable=False)
        actions=Column(Text,nullable=False)
        must_change=Column(Boolean,nullable=False,default=False)
        last_access=Column(DateTime,nullable=True)
    Base.metadata.create_all(g['engine'])
    def row(d,u):return d.get(StaffAccess,u.id)
    def data(d,u):
        x=row(d,u)
        if not x:return None
        if x.profile=='legacy':return {'profile':'legacy','permissions':{},'actions':[],'mustChangePassword':bool(x.must_change),'lastAccess':x.last_access.isoformat()+'Z' if x.last_access else None}
        return {'profile':PROFILE_ALIASES.get(x.profile,x.profile),'permissions':json.loads(x.permissions),'actions':json.loads(x.actions),'mustChangePassword':bool(x.must_change),'lastAccess':x.last_access.isoformat()+'Z' if x.last_access else None}
    def attach(d,u):
        x=data(d,u)
        # Legacy access tracking does not apply managed restrictions.
        u._sv_staff_access=x if x and (x['profile']!='legacy' or x['mustChangePassword']) else None
        return x
    def public(d,u):return {'id':u.id,'name':u.name,'email':u.email,'role':u.role,'org_id':u.org_id,'access':data(d,u)}
    def track(d,u):
        x=row(d,u)
        if not x:
            x=StaffAccess(id=u.id,profile='legacy',permissions='{}',actions='[]',must_change=False);d.add(x)
        x.last_access=utc()
    def clear(d,u):
        x=row(d,u)
        if x:x.must_change=False
    def configure(d,actor,target,profile,permissions,actions,temporary=False):
        if profile not in PROFILES:raise HTTPException(422,'Perfil inválido.')
        if profile=='admin' and actor.role!='owner':fail('Somente o proprietário pode conceder acesso de administrador.')
        _,defaults,defaults_actions=PROFILES[profile]
        perms=dict(defaults) if permissions is None else dict(permissions)
        acts=list(defaults_actions) if actions is None else list(dict.fromkeys(actions))
        if any(k not in GROUPS or type(v) is not int or v not in (0,1,2) for k,v in perms.items()) or any(x not in ACTIONS for x in acts):raise HTTPException(422,'Permissões inválidas.')
        if profile=='admin':perms=dict(defaults);acts=list(defaults_actions)
        if not any(perms.values()):raise HTTPException(422,'Selecione pelo menos um módulo.')
        # Technician keeps the original assigned-order checks even with extra grants.
        active_groups={k for k,v in perms.items() if v}
        target.role='admin' if profile=='admin' else 'technician' if profile=='technician' and active_groups<={'dashboard','field'} else 'seller' if profile=='seller' and active_groups<={'dashboard','commercial','catalog','calendar'} and 'approveSale' not in acts else 'manager'
        x=row(d,target)
        if not x:
            x=StaffAccess(id=target.id,profile=profile,permissions='{}',actions='[]',must_change=temporary);d.add(x)
        x.profile=PROFILE_ALIASES.get(profile,profile);x.permissions=json.dumps(perms);x.actions=json.dumps(acts)
        if temporary:x.must_change=True
    def temporary(d,u):
        x=row(d,u)
        if not x:
            x=StaffAccess(id=u.id,profile='legacy',permissions='{}',actions='[]',must_change=True);d.add(x)
        x.must_change=True
    g.update(sv_staff_attach=attach,sv_staff_public=public,sv_staff_track=track,sv_staff_clear=clear,sv_staff_configure=configure,sv_staff_data=data,sv_staff_gate=gate,sv_staff_guard_record=guard_record,sv_staff_level=level,sv_staff_action=action,sv_staff_managed_agent=managed_agent,sv_staff_assigned=assigned_only)
    @app.get('/api/team/access')
    def options(c=Depends(g['context'])):
        d,u,_=c;role(u,{'owner','admin'})
        seats={'trial':3,'starter':3,'pro':12,'business':60}.get(d.get(g['Org'],u.org_id).plan,3)
        return {'groups':GROUPS,'actions':ACTIONS,'profiles':{k:{'label':PROFILES[k][0],'permissions':PROFILES[k][1],'actions':PROFILES[k][2],'description':PROFILE_DESCRIPTIONS[k]} for k in VISIBLE_PROFILES if k!='admin' or u.role=='owner'},'seats':seats}
    @app.post('/api/team/{uid}/reset-password')
    def reset(uid:str,b:ResetPassword,c=Depends(g['context'])):
        d,u,_=c;role(u,{'owner','admin'})
        x=d.scalar(select(User).where(User.id==uid,User.org_id==u.org_id))
        if not x:raise HTTPException(404,'Usuário não encontrado.')
        if x.id==u.id or x.role=='owner' or x.role=='admin' and u.role!='owner':fail('Não é possível redefinir a senha desta conta.')
        x.password=g['PH'].hash(b.password);temporary(d,x);d.execute(delete(Session).where(Session.user_id==x.id));audit(d,u,u.org_id,'team.password_reset',{'id':x.id});d.commit();return {'ok':True}
