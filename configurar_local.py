"""Configuração segura para uso local no Windows/Linux.
Não execute para substituir configurações de produção já existentes.
"""
from pathlib import Path
import re
from cryptography.fernet import Fernet

ROOT=Path(__file__).resolve().parent
file=ROOT/'.env'
if not file.exists():
    sample=ROOT/'.env.example'
    file.write_text(sample.read_text(encoding='utf-8'),encoding='utf-8')
text=file.read_text(encoding='utf-8')
match=re.search(r'^[ \t]*APP_ENCRYPTION_KEY[ \t]*=[ \t]*(.*)$',text,flags=re.M)
if match and not match.group(1).strip():
    key=Fernet.generate_key().decode('ascii')
    text=text[:match.start(1)] + key + text[match.end(1):]
    file.write_text(text,encoding='utf-8')
    print('Chave local de protecao de credenciais configurada.')
elif not match:
    print('AVISO: APP_ENCRYPTION_KEY nao encontrada no arquivo .env')
else:
    print('Configuracao existente preservada.')
