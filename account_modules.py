"""Account-level entitlements, independent from user roles and billing.
Legacy tenants have their original access until a platform administrator configures them.
"""
import json
from fastapi import HTTPException
from pydantic import BaseModel, Field

CATALOG = {
    'commercial': ('Comercial e propostas', ('leads','pipeline','contacts','proposals','solarcalc','solarstudy','marketplace','equipment','kits','suppliers','insights'), ()),
    'administrative': ('Administrativo e contratos', ('adminops','contracts','files','documents','solar-financing','powers'), ('commercial',)),
    'operations': ('Operações e engenharia', ('operations','engineering','homologations','purchases','deliveries','installations','workorders','field','plants','surveys','engauto'), ('commercial','administrative')),
    'finance': ('Financeiro, comissões e financiamentos', ('transactions','commissions','financings','subscriptions'), ('commercial',)),
    'post_sale': ('Pós-venda e monitoramento', ('monitoring','deye','alerts','maintenance','clientportal'), ('operations',)),
    'prospecting': ('Prospecção inteligente', ('prospecting','api-center'), ('commercial',)),
    'assistant': ('SolarViewer AI', ('assistant',), ('commercial',)),
    'communications': ('Central de atendimento', ('messages',), ('commercial',)),
    'marketing': ('Marketing e metas', ('campaigns','goals'), ('commercial',)),
}
CORE = frozenset(('dashboard','team','settings','posauto','branding','support','branches','tasks','calendar','appointments','notes'))
ALL = frozenset(CATALOG)
ROUTE_MODULE = {route:key for key,(_,routes,_) in CATALOG.items() for route in routes}
FULL_ONLY = frozenset(('audit','trash','automations','webhooks','customfields'))

class ModuleSelection(BaseModel):
    modules:list[str]=Field(max_length=len(CATALOG))
    seatLimit:int|None=Field(default=None,ge=1,le=10000)

def normalize(modules):
    chosen=set(modules)
    if len(chosen)!=len(modules) or chosen-ALL:
        raise HTTPException(422,'Seleção de módulos inválida.')
    for key in chosen:
        missing=set(CATALOG[key][2])-chosen
        if missing:
            raise HTTPException(422,CATALOG[key][0]+' requer: '+', '.join(CATALOG[k][0] for k in sorted(missing)))
    return [key for key in CATALOG if key in chosen]

def catalog():
    return [{'id':key,'label':label,'routes':list(routes),'requires':list(deps)} for key,(label,routes,deps) in CATALOG.items()]

def stored(d,Config,oid):
    row=d.get(Config,'modules:'+oid)
    if not row:return None
    # Corrupt entitlement records must never silently grant all modules.
    try:
        value=ModuleSelection.model_validate_json(row.value)
        normalize(value.modules)
        return value
    except Exception:
        raise HTTPException(503,'Configuração de módulos indisponível. Contate a administração.') from None

def save(d,Config,oid,selection):
    value=ModuleSelection(modules=normalize(selection.modules),seatLimit=selection.seatLimit)
    d.merge(Config(id='modules:'+oid,value=value.model_dump_json()))
    return value

def allowed_routes(modules):
    chosen=set(modules)
    return sorted(CORE|{r for r,k in ROUTE_MODULE.items() if k in chosen}|(FULL_ONLY if chosen==ALL else set()))

def route_allowed(modules,route):
    return modules is None or route in allowed_routes(modules)

def require_path(modules,path,method):
    """Fail closed for unclassified authenticated CRM APIs on configured tenants."""
    if modules is None:return
    parts=path.strip('/').split('/')
    if path in ('/api/auth/me','/api/auth/logout','/api/auth/change-password','/api/billing/plans','/api/resources','/api/dashboard','/api/search','/api/notifications','/api/notifications/read','/api/export/my-data.json','/api/org','/api/integrations/status') or path.startswith('/api/team'):
        return
    route=None
    if len(parts)>=3 and parts[1] in ('r','module-summary','exports'):
        route=parts[2].removesuffix('.csv')
    elif len(parts)>=4 and parts[1:3]==['v16','drafts']:
        route=parts[3]
    elif path.startswith('/api/operations'):
        route='operations'
        if path.endswith('/payable') and 'finance' not in modules:
            raise HTTPException(403,'Módulo Financeiro não contratado.')
    elif path.startswith('/api/solar-studies/'):route='solarstudy'
    elif path=='/api/eng-settings' or path=='/api/eng' or path.startswith('/api/eng/'):route='operations'
    elif path in ('/api/pos/day','/api/pos/auto','/api/pos-settings'):route='tasks'
    elif path=='/api/pos/goals':route='goals'
    elif path=='/api/pos/plants' or path.startswith('/api/pos/plants/'):route='plants'
    elif path=='/api/pos/care' or path.startswith('/api/pos/care/'):route='maintenance'
    elif path.startswith('/api/pos/links/'):route='deye'
    elif path=='/api/fin' or path.startswith('/api/fin/') or path=='/api/fin-settings':route='transactions'
    elif path=='/api/v21/finance/simulate':route='solarcalc'
    elif path.startswith('/api/v23/commercial-finance') or path.startswith('/api/v23/finance') or path.startswith('/api/v21/finance'):
        route='transactions'
    elif path.startswith('/api/prospect'):route='prospecting'
    elif path.startswith('/api/fortlev') or path.startswith('/api/solfacil') or path.startswith('/api/proposal-') or path.startswith('/api/pdf-templates') or path.startswith('/api/proposals') or path.startswith('/api/sv272/'):
        route='proposals'
    elif path.startswith('/api/solar-financing'):route='solar-financing'
    elif path.startswith('/api/sv26/'):route='adminops'
    elif path.startswith('/api/v17/client-accounts') or path.startswith('/api/advanced/portal-links'):
        route='clientportal'
    elif path.startswith('/api/v17/work') or path.startswith('/api/advanced/field'):route='field'
    elif path.startswith('/api/v17/') or path.startswith('/api/v23/proposal') or path.startswith('/api/v23/quote') or path.startswith('/api/v23/leads') or path.startswith('/api/v23/pipeline') or path.startswith('/api/v23/lead-map') or path.startswith('/api/v23/preferences') or path.startswith('/api/v23/setup-status') or path.startswith('/api/import/') or path.startswith('/api/v21/bill') or path.startswith('/api/v21/kits') or path.startswith('/api/v21/stock') or path.startswith('/api/v21/municipality') or path.startswith('/api/v21/irradiance') or path.startswith('/api/v22/municipalities') or path.startswith('/api/v22/irradiance') or path.startswith('/api/advanced/solar') or path.startswith('/api/advanced/timeline') or path.startswith('/api/advanced/overview') or path.startswith('/api/v16/lookup') or path.startswith('/api/v16/duplicates'):
        route='leads'
    elif path.startswith('/api/v23/appointments'):route='calendar'
    elif path.startswith('/api/v21/report'):route='insights'
    elif path.startswith('/api/v16/deye') or path.startswith('/api/monitoring') or path.startswith('/api/advanced/readings-import'):route='deye'
    elif path.startswith('/api/v16/chats') or path.startswith('/api/ai/'):route='assistant'
    elif path.startswith('/api/v16/files'):route='files'
    elif path.startswith('/api/v16/brand'):route='branding'
    elif path.startswith('/api/v16/support'):route='support'
    elif path.startswith('/api/marketing'):route='campaigns'
    elif path.startswith('/api/v16/trash'):route='trash'
    elif path.startswith('/api/audit'):route='audit'
    elif path=='/api/integrations/configure' or path.startswith('/api/integrations/whatsapp/send') or path.startswith('/api/integrations/email/send'):route='messages'
    if route is None or not route_allowed(modules,route):
        raise HTTPException(403,'Módulo não habilitado para esta empresa.')
