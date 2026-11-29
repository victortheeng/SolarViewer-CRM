# Antes de publicar o SolarViewer

Este roteiro é uma lista de verificações, não uma implantação feita nem auditoria.

## Validação técnica
- Testar V21 no Windows, em dois navegadores e com duas empresas de teste independentes; testar permissões de vendedor, técnico, administrador e proprietário. Revisar se funções do servidor refletem as permissões de cada cargo.
- Testar a jornada completa com propostas reais de uma integradora autorizada. Não usar preços DEMO. Confirmar compatibilidade elétrica com responsável técnico e tarifas com distribuidora.
- Revisar uploads: restringir tamanho de requisição no proxy, antivírus/sandbox de documentos, limites de CPU/memória e concorrência. O leitor local tem timeout, limite de arquivo/páginas e nenhuma transmissão ao Groq, mas isso não substitui isolamento de segurança. Avaliar dependências e atualizações de segurança.
- Ativar MFA para os sócios (`REQUIRE_ADMIN_MFA=true`) somente após configurar e testar o segundo fator e a recuperação de acesso, conforme guia V15/V17. Guardar APP_ENCRYPTION_KEY e configurações em cofre seguro, sem compartilhar .env.
- Realizar auditoria de isolamento multiempresa, autenticação, CSRF, autorização, uploads, sessões e concorrência; testar carga com base representativa, restauração e indisponibilidade de APIs.

## Infraestrutura
- Comprar domínio e escolher hospedagem. Configurar DNS, TLS e proxy reverso. Definir `PUBLIC_BASE_URL=https://seu-dominio`, `COOKIE_SECURE=true` e verificar proteção de sessões.
- A imagem Docker corrige a lista de arquivos Python. `docker compose build` e `docker compose up -d` exigem Docker, .env e senha PostgreSQL forte, compatível com URL (preferir aleatória alfanumérica). A porta do Compose fica local no host. Não abra o PostgreSQL na internet. O banco SQLite local não é convertido ao iniciar o Compose; faça migração supervisionada e valide contagens e relacionamentos. Não use banco real no primeiro teste. A base opcional de municípios deve ser baixada antes de montar a imagem, ou fornecida como arquivo somente leitura.
- Configurar backups criptografados fora do servidor, retenção e restauração testada. O script atual de backup diário cobre SQLite; PostgreSQL precisa de pg_dump/pg_restore e automatização externa. Nunca guardar backups ou .env em pasta pública.
- Configurar logs sem dados sensíveis, monitoramento da disponibilidade, alertas de incidentes e política de atualização/rollback. `verificar_producao.bat` é verificador de configuração, não prova funcionamento.

## APIs, dados e comercial
- Deye: manter aplicação compartilhada desativada até confirmar condições, autorizar acesso a usinas e homologar dados. Demais fornecedores/fabricantes: solicitar parceria, documentação, limites, regiões, autenticação e direito de uso comercial de dados/imagens. Não usar scraping ou dados falsamente rotulados como ao vivo.
- Validar limites do Groq, envio Gmail e recuperação de senha por HTTPS; nenhuma migração automática para serviços pagos.
- Elaborar termos de uso, política de privacidade, contratos com integradoras, rotina de atendimento a titulares LGPD, retenção/exclusão, segurança de credenciais, registro de consentimentos e responsabilidade técnica. Revisar com profissional habilitado antes de publicar. Regularizar atividade fiscal/comercial e definir preços/limites conforme custos reais.
- Selecionar integradoras piloto, documentar falhas e resultados, só então decidir lançamento. A V21 não é homologação comercial nem garante conformidade.

## Ainda não implementado integralmente
Monitoramento multimarcas e APIs de fornecedores/WhatsApp; kits completos e compatibilidade elétrica; leitura de contas de todos os modelos; filtros por filial; conciliação e recorrência financeira avançadas; reservas de estoque; comparação visual de versões de propostas; portal de garantias avançado; técnico offline; IA por voz/ações autônomas; editor visual de automações; permissões granulares; backup remoto; auditoria/pen test/carga; migração PostgreSQL homologada, infraestrutura e contratos comerciais definitivos. Esses itens exigem trabalho e validação adicional, não devem ser anunciados como prontos.
