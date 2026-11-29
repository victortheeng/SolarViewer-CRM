# SolarViewer CRM — V23.10

Sistema de gestão comercial para empresas de energia solar.

## Recursos
- Gestão de leads e funil comercial.
- Propostas comerciais e modelos de PDF.
- Financeiro, custos e margens.
- Calculadora solar e consulta NASA POWER.

## Execução local
Requer Python 3.12 (versão utilizada no Dockerfile).

```bash
pip install -r requirements.txt
uvicorn server:app --host 127.0.0.1 --port 8000
```

No Windows, também é possível executar `iniciar.bat`, que auxilia na configuração local. Acesse http://127.0.0.1:8000. Consulte `COMECE_AQUI_V23_10_COMPLETO.md` após a importação do pacote.

## Hospedagem
O projeto inclui Dockerfile e configuração de ambiente. Antes de publicar, configurar PostgreSQL, chave de criptografia, HTTPS, MFA e credenciais por variáveis de ambiente. Nunca versionar `.env`, bancos de clientes ou backups.

## Status
Versão V23.10 consolidada. Ainda não homologada para produção.
