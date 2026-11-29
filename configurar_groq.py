"""Configuração local, nunca exibe a chave."""
from getpass import getpass
from pathlib import Path
from dotenv import set_key, dotenv_values
import httpx
root=Path(__file__).resolve().parent;env=root/'.env'
if not env.exists():env.write_text((root/'.env.example').read_text(encoding='utf-8'),encoding='utf-8')
print('Groq: https://console.groq.com/keys\nMantenha sua conta no plano gratuito. A chave nao sera exibida.')
key=getpass('Cole a chave Groq: ').strip()
if not key.startswith('gsk_') or len(key)<20 or any(c.isspace() for c in key):raise SystemExit('Chave Groq invalida; nada alterado.')
model='openai/gpt-oss-20b'
try:
    r=httpx.get('https://api.groq.com/openai/v1/models',headers={'Authorization':'Bearer '+key},timeout=15);r.raise_for_status()
    if model not in {x['id'] for x in r.json().get('data',[])}:raise SystemExit('Modelo padrao nao disponivel na conta; confira os modelos no Groq.')
except (httpx.HTTPError,ValueError,KeyError):raise SystemExit('Nao foi possivel validar a chave e o modelo. Verifique a internet e a conta. Nada alterado.')
for k,v in {'AI_PROVIDER':'groq','GROQ_API_KEY':key,'GROQ_MODEL':model,'GROQ_DAILY_REQUEST_LIMIT':'60'}.items():set_key(str(env),k,v)
print('Chave validada para listar modelos. Reinicie iniciar.bat e teste o Assistente IA. Nao houve geracao de texto neste teste.')
