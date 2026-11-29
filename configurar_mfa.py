"""Local trusted-console enrollment. Do not send the displayed secret to anyone."""
from getpass import getpass
import base64,secrets,time
from sqlalchemy import select,delete
from server import SessionLocal,PlatformAdmin,PlatformSession,AdminMFA,FERNET,PH
from security_v15 import code
if __name__=='__main__':
    if not FERNET:raise SystemExit('Configure primeiro a criptografia com configurar_local.py.')
    with SessionLocal() as d:
        email=input('E-mail administrativo: ').strip().lower();a=d.scalar(select(PlatformAdmin).where(PlatformAdmin.email==email))
        try:ok=a and PH.verify(a.password,getpass('Senha administrativa: '))
        except Exception:ok=False
        if not ok:raise SystemExit('Credenciais inválidas.')
        if d.get(AdminMFA,a.id) and input('Substituir autenticador existente? Digite SIM: ')!='SIM':raise SystemExit('Cancelado')
        secret=base64.b32encode(secrets.token_bytes(20)).decode();print('No aplicativo autenticador, adicionar conta manualmente, baseada em tempo (TOTP).\nNome: SolarViewer '+email+'\nChave secreta: '+secret+'\n6 dígitos, 30 segundos, SHA1. Não compartilhe.')
        entered=input('Digite o código atual para confirmar: ').strip();now=int(time.time())//30
        if not any(secrets.compare_digest(code(secret,step),entered) for step in (now-1,now,now+1)):raise SystemExit('Código inválido; nenhuma alteração salva.')
        row=d.get(AdminMFA,a.id)
        if not row:row=AdminMFA(admin_id=a.id,secret='');d.add(row)
        row.secret=FERNET.encrypt(secret.encode()).decode();row.last_step=-1
        d.execute(delete(PlatformSession).where(PlatformSession.admin_id==a.id));d.commit();print('Autenticador ativado; sessões anteriores encerradas.')
