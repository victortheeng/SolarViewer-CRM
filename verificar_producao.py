"""Preflight informativo, não é auditoria nem faz alterações."""
from pathlib import Path
from dotenv import dotenv_values
from urllib.parse import urlsplit
root=Path(__file__).resolve().parent;c=dotenv_values(root/'.env');ok=True
checks=[('HTTPS público',urlsplit(c.get('PUBLIC_BASE_URL') or '').scheme=='https'),('Cookies seguros',(c.get('COOKIE_SECURE') or '').lower()=='true'),('MFA obrigatório para administração',(c.get('REQUIRE_ADMIN_MFA') or '').lower()=='true'),('Chave de criptografia definida',bool(c.get('APP_ENCRYPTION_KEY'))),('PostgreSQL configurado',(c.get('DATABASE_URL') or '').startswith('postgresql')),('Diretório de backup externo configurado',bool(c.get('SV_AUTO_BACKUP_DIR')))]
for label,value in checks:
 print(('OK' if value else 'REVISAR')+' | '+label);ok=ok and value
print('\nConfirme também a configuração real do proxy, backup e restauração, segurança de arquivos, contratos, LGPD, APIs e testes de carga. Este script não comprova que esses serviços funcionam.')
