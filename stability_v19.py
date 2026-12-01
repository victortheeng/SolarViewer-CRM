"""Shared rules for dashboard, modules and reports; no migration of legacy records."""
from module_summary import norm, truth, number
from datetime import date, timedelta

def task_state(row):
    status=norm(row.get('status'))
    if status in {'cancelado','cancelada'}:return 'cancelled'
    if truth(row.get('done')) or status in {'concluido','concluida','finalizado','finalizada'}:return 'done'
    return 'pending'

def payment_state(row):
    status=norm(row.get('status'))
    if status in {'cancelado','cancelada','estornado','estornada'}:return 'cancelled'
    if 'paid' in row and row['paid'] not in (None,''):
        return 'paid' if truth(row['paid']) else 'pending'
    return 'paid' if status in {'pago','paga','recebido','recebida','quitado','quitada','liquidado','liquidada'} else 'pending'

def cashflow(rows):
    result=dict(financeIn=0,financeOut=0,financePendingIn=0,financePendingOut=0)
    for row in rows:
        state=payment_state(row);kind=norm(row.get('type'))
        if state=='cancelled':continue
        suffix='In' if kind in {'entrada','receita'} else 'Out' if kind in {'saida','despesa'} else None
        if suffix:result['finance'+('Pending' if state=='pending' else '')+suffix]+=max(0,number(row.get('amount')))
    return {k:round(v,2) for k,v in result.items()}


def finance_match(row,filter_key='',start=None,end=None,today=None):
    day=str(row.get('due') or '')[:10]
    if (start or end) and (not day or start and day<str(start) or end and day>str(end)):return False
    state=payment_state(row);direction=norm(row.get('type'))
    if filter_key=='receivable':return state=='pending' and direction in {'entrada','receita'}
    if filter_key=='payable':return state=='pending' and direction in {'saida','despesa'}
    if filter_key=='paid':return state=='paid'
    if filter_key=='overdue':return state=='pending' and bool(day) and day<str(today)
    if filter_key=='today':return state=='pending' and day==str(today)
    if filter_key=='upcoming':return state=='pending' and bool(today) and str(today)<day<=str(date.fromisoformat(str(today))+timedelta(days=7))
    if filter_key=='undated':return not day and state=='pending'
    if filter_key=='cancelled':return state=='cancelled'
    return True
