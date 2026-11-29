"""Indicadores de módulos: agregação no servidor, sempre por empresa."""
import unicodedata
import math
from collections import Counter

def norm(value):
    return ''.join(c for c in unicodedata.normalize('NFD',str(value or '').strip().lower()) if not unicodedata.combining(c))

def truth(value):
    return value is True or norm(value) in {'true','1','sim'}

def number(value):
    try:
        n=float(value or 0)
        return n if math.isfinite(n) else 0
    except (TypeError,ValueError):return 0

def card(label,value,fmt='number',detail=''):
    return {'label':label,'value':value,'format':fmt,'detail':detail}

def summarize(kind,rows,today):
    from stability_v19 import task_state
    n=len(rows)
    def count(fn):return sum(bool(fn(r)) for r in rows)
    def field(k):return count(lambda r: bool(r.get(k)))
    def total(k,fn=lambda r:True):return round(sum(number(r.get(k)) for r in rows if fn(r)),2)
    def distinct(k):return len({norm(r.get(k)) for r in rows if norm(r.get(k))})
    def status(*values):return count(lambda r:norm(r.get('status')) in values)
    def flag(k):return count(lambda r:truth(r.get(k)))
    def overdue(k,fn=lambda r:True):return count(lambda r:bool(r.get(k)) and str(r[k])[:10]<today and fn(r))
    def top(k,label):
        vals=Counter(str(r.get(k)).strip() for r in rows if r.get(k))
        return card(label,vals.most_common(1)[0][0] if vals else '—','text')
    def m(l,v,f='number',d=''):return card(l,v,f,d)
    def done(r):return norm(r.get('status')) in {'concluido','concluida','finalizado','finalizada','cancelado','cancelada','entregue','pago','paga','aprovado','aprovada','resolvido','resolvida','fechado','fechada','assinado','assinada'}
    def work(datefield='due'):
        return [m('Concluídos / encerrados',count(done)),m('Demais registros',count(lambda r:not done(r))),m('Prazo vencido',overdue(datefield,lambda r:not done(r)))]
    openlead=lambda r:norm(r.get('stage')) not in {'fechado','perdido','ganho','venda fechada'}
    config={
      'leads':lambda:[m('Em aberto',count(openlead)),m('Vendas fechadas',count(lambda r:norm(r.get('stage')) in {'fechado','ganho','venda fechada'})),m('Valor em aberto',total('value',openlead),'money')],
      'pipeline':lambda:[m('Em negociação',count(lambda r:norm(r.get('stage'))=='negociacao')),m('Fechados',count(lambda r:norm(r.get('stage')) in {'fechado','ganho','venda fechada'})),m('Valor em aberto',total('value',openlead),'money')],
      'contacts':lambda:[m('Com telefone',field('phone')),m('Com e-mail',field('email')),m('Empresas distintas',distinct('company'))],
      'proposals':lambda:[m('Valor total',total('price'),'money'),m('Potência proposta',total('kwp'),'kwp'),m('Aprovadas / aceitas',status('aprovado','aprovada','aceito','aceita','fechado','fechada'))],
      'installations':lambda:work(), 'engineering':lambda:work('deadline'), 'homologations':lambda:[m('Protocoladas',field('protocol')),m('Com data de aprovação',field('approved')),m('Com troca de medidor',field('meterChange'))],
      'workorders':lambda:[m('Encerradas',count(done)),m('Com técnico',field('technician')),m('Agendadas',field('scheduled'))],
      'purchases':lambda:[m('Valor total dos pedidos',total('amount'),'money'),m('Encerrados',count(done)),m('Prazo vencido',overdue('due',lambda r:not done(r)))],
      'deliveries':lambda:work(),
      'equipment':lambda:[m('Unidades em estoque',total('stock')),m('Sem estoque informado/positivo',count(lambda r:number(r.get('stock'))<=0)),m('Valor de estoque a custo',round(sum(number(r.get('cost'))*number(r.get('stock')) for r in rows),2),'money')],
      'kits':lambda:[m('Potência total cadastrada',total('kwp'),'kwp'),m('Módulos cadastrados',total('panels')),m('Preço médio',total('price')/n if n else 0,'money')],
      'suppliers':lambda:[m('Com telefone',field('phone')),m('Com e-mail',field('email')),m('Cidades',distinct('city'))],
      'tasks':lambda:[m('Pendentes',count(lambda r:task_state(r)=='pending')),m('Concluídas',count(lambda r:task_state(r)=='done')),m('Atrasadas',overdue('due',lambda r:task_state(r)=='pending'))],
      'appointments':lambda:[m('Hoje',count(lambda r:str(r.get('date',''))[:10]==today)),m('Futuras',count(lambda r:str(r.get('date',''))[:10]>today)),m('Encerradas',count(done))],
      'transactions':lambda:[m('Entradas registradas',total('amount',lambda r:norm(r.get('type'))=='entrada'),'money'),m('Saídas registradas',total('amount',lambda r:norm(r.get('type'))=='saida'),'money'),m('Saldo registrado',total('amount',lambda r:norm(r.get('type'))=='entrada')-total('amount',lambda r:norm(r.get('type'))=='saida'),'money')],
      'contracts':lambda:[m('Valor contratado registrado',total('value'),'money'),m('Com data de assinatura',field('signedAt')),m('Sem data de assinatura',n-field('signedAt'))],
      'financings':lambda:[m('Valor solicitado',total('amount'),'money'),m('Bancos distintos',distinct('bank')),m('Aprovados',status('aprovado','aprovada'))],
      'commissions':lambda:[m('Valor total',total('amount'),'money'),m('Pagas',total('amount',lambda r:norm(r.get('status')) in {'pago','paga'}),'money'),m('Prazo vencido',overdue('due',lambda r:not done(r)))],
      'goals':lambda:[m('Metas atingidas',count(lambda r:number(r.get('target'))>0 and number(r.get('achieved'))>=number(r.get('target')))),m('Com responsável',field('owner')),m('Períodos distintos',distinct('period'))],
      'plants':lambda:[m('Potência instalada',total('kwp'),'kwp'),m('Geração mensal informada',total('lastGenerationKwh'),'kwh'),m('Manutenções com prazo vencido',overdue('maintenanceDue'))],
      'alerts':lambda:[m('Em aberto',status('aberto','aberta','pendente')),m('Alta ou crítica',count(lambda r:norm(r.get('severity')) in {'alta','critica'})),m('Encerrados',count(done))],
      'maintenance':lambda:work(),
      'subscriptions':lambda:[m('Mensalidades cadastradas',total('monthly'),'money'),m('Ativos',status('ativo','ativa','active')),m('Vencimento passado',overdue('nextDue',lambda r:not done(r)))],
      'messages':lambda:[m('Recebidas',count(lambda r:norm(r.get('direction'))=='recebida')),m('Enviadas',count(lambda r:norm(r.get('direction'))=='enviada')),m('Via WhatsApp',count(lambda r:norm(r.get('channel'))=='whatsapp'))],
      'automations':lambda:[m('Ativas',flag('enabled')),m('Desativadas',n-flag('enabled')),m('Tipos de gatilho',distinct('trigger'))],
      'campaigns':lambda:[m('Orçamento cadastrado',total('budget'),'money'),m('Leads informados',total('leads')),m('Origens distintas',distinct('source'))],
      'documents':lambda:[m('Com link',field('url')),m('Com data de assinatura',field('signedAt')),m('Tipos distintos',distinct('type'))],
      'notes':lambda:[m('Autores informados',distinct('author')),m('Vinculadas a leads',field('leadId')),m('Registradas hoje',count(lambda r:str(r.get('created',''))[:10]==today))],
      'branches':lambda:[m('Ativas',flag('active')),m('Inativas',n-flag('active')),m('Cidades',distinct('city'))],
      'customfields':lambda:[m('Obrigatórios',flag('required')),m('Opcionais',n-flag('required')),m('Entidades distintas',distinct('entity'))],
      'webhooks':lambda:[m('Habilitados',flag('enabled')),m('Desabilitados',n-flag('enabled')),m('Com eventos definidos',field('events'))],
    }
    if kind=='leads':return [m('Total de Leads',n),m('Arquivados',count(lambda r:norm(r.get('stage'))=='perdido')),m('Agendados',count(lambda r:openlead(r) and r.get('leadBoard')=='scheduled'))]
    return [m('Total de registros',n),*(config[kind]() if kind in config else [])]
