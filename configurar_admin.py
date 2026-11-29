"""Executar somente no servidor confiável. Sem cadastro administrativo pela web."""
from getpass import getpass
from sqlalchemy import select,delete
from server import SessionLocal,PlatformAdmin,PlatformSession,PH
from manual_admin import normalize_email
from fastapi import HTTPException

def main():
    print('SOLARVIEWER - ADMINISTRACAO DA PLATAFORMA')
    print('Crie uma conta administrativa separada. Nao use a senha do Gmail.')
    try:email=normalize_email(input('E-mail do administrador: '))
    except HTTPException as e:raise SystemExit(e.detail)
    with SessionLocal() as d:
        admin=d.scalar(select(PlatformAdmin).where(PlatformAdmin.email==email))
        if admin and input('Conta existente. Redefinir senha e encerrar sessoes? Digite SIM: ').strip()!='SIM':return
        password=getpass('Senha administrativa (minimo 14 caracteres): ')
        if len(password)<14 or len(password)>128:raise SystemExit('Use de 14 a 128 caracteres.')
        if password!=getpass('Confirme a senha: '):raise SystemExit('Senhas diferentes. Nada foi salvo.')
        if admin:
            admin.password=PH.hash(password);d.execute(delete(PlatformSession).where(PlatformSession.admin_id==admin.id))
        else:d.add(PlatformAdmin(email=email,password=PH.hash(password)))
        d.commit()
    print('Administrador configurado. Acesse http://127.0.0.1:8000/administracao com o CRM iniciado.')
if __name__=='__main__':main()
