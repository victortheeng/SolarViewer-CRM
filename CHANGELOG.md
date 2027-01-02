# V942 — extensão Solfácil em Configurações (01/01/2027)

- Configurações, Integrações: botão **Extensão Solfácil**, que mostra se ela está instalada neste navegador ou abre a instalação.
- Relatório por período: registros criados depois das 21h caíam no dia seguinte. Agora seguem o horário de Brasília.

# V941 — endereço obrigatório no contrato (01/01/2027)

- Documentação e contratos, etapa 1: se o cliente não tiver endereço, CEP, cidade e estado no cadastro, é obrigatório preencher para avançar e gerar o contrato. Fica salvo no cadastro do cliente.
- Contratos já enviados pela Clicksign, assinados ou concluídos não mudam.

# V940 — kits Solfácil na proposta (01/01/2027)

- Na seleção do kit (proposta completa e avulsa), escolha entre **Fortlev** e **Solfácil**: aparecem só os kits do fornecedor escolhido.
- Os preços da Solfácil são lidos na hora pela extensão `extensao-solfacil/`, com o login da própria pessoa. O CRM não recebe senha nem token. Só consulta: não cria carrinho nem pedido.
- O botão aparece para proprietário e administrador. Sem a extensão, o CRM mostra como instalar e oferece o arquivo (`scripts/build_extension.py` gera o pacote).
- Servidor: `solfacil_kits.py`. Testes: `tests/test_solfacil_kits.py` e `tests/browser_solfacil.py`.

# V900 — inteligência e crescimento (22/12/2026)

- **Prospecção**: mapa com empresas de verdade e tamanho do telhado (OpenStreetMap, sem chave; servidores que aceitam uso comercial), rota do dia com melhor ordem e Google Maps, resultado da visita em um toque. Interessado vira lead no Funil de vendas com endereço, contato, conta e telhado. Histórico e planilha continuam.
- **SolarViewer AI**: cinco perguntas prontas calculadas com os dados do CRM, sem IA e sem custo. Pergunta livre usa a Groq (`GROQ_API_KEY`, só no servidor); nomes viram códigos e telefones não saem do CRM. Sem chave, a tela diz e não inventa. A lista do dia fica só em Tarefas.
- **Marketing**: link e QR de captação por lugar de divulgação (`/quero`), de onde vieram as vendas e quanto custou cada uma, e quem chamar de novo. Mensagem promocional só para quem autorizou, com saída por SAIR ou `/sair`, e 30 dias entre uma e outra.
- **Central de atendimento**: conversa entre a empresa e o dono do CRM. Quem responde usa `/administracao`, aba Atendimento. Os chamados antigos viram conversa.
- Mensagens com clientes agora abrem em Configurações, WhatsApp e e-mail.
- Regras em `static/growth-core.js` (testes em `tests/growth_core_check.js`), servidor em `growth.py` (`tests/test_growth.py`), exemplos em `static/growth-demo.js`.

# V816 — engenharia refeita por página (22/12/2026)

- O painel geral saiu. Cada página tem o seu jeito de trabalhar: agenda (Visita), pasta do projeto (Projetos), linha do tempo da concessionária (Homologação), lista de compra (Compras), rastreio (Logística), escala por equipe (Instalações), quadro (Ordens) e roteiro do dia (Área do técnico).
- Depois de cada ação aparece uma janela dizendo para onde a obra foi, com as mensagens prontas para cliente e equipe. "Como funciona" explica cada página.
- Sair do CRM ficou em um toque (`static/eng-send.js`): WhatsApp, e-mail, Google Agenda ou arquivo de agenda, rota e portais, sempre com o texto preenchido. Previsão de chuva: MET Norway (CC BY 4.0).
- `Configurações > Automações da engenharia`: o que sai sozinho, prazos, contatos, portais e mensagens.
- Um link só por cliente: o antigo Portal do cliente leva para `/acompanhar`, que continua valendo depois da obra pronta.
- Regras seguem em `static/eng-core.js` e `eng_core.py`; as duas mudam juntas.

# V800 — engenharia completa (21/12/2026)

- Uma obra única da venda liberada até a usina ligada: visita, projeto, homologação, materiais, instalação, vistoria e medidor. Regras em `static/eng-core.js` e `eng_core.py` (as duas precisam mudar juntas; `tests/test_eng_core.py` confere), listas e textos em `static/eng-flow.js`.
- Painel com próximo passo, atrasos, quadros por etapa, agenda, ART, lista de compra, resultado e automações com mensagens editáveis.
- `/acompanhar`: página do cliente, com link próprio por obra, sem senha.
- Servidor: `engineering_flow.py`. Envio automático precisa de `PUBLIC_BASE_URL` e WhatsApp Cloud API (ou SMTP) configurados; sem isso as mensagens saem com um toque.
- Visão geral, comercial e administrativo sem mudança.

# V8 — landing e contraste

- Página comercial reformulada, com grade sutil e roxo mais claro.
- Demonstrações interativas e calculadora de cenários.
- Correção de contraste dos textos e logotipo.
- Textura de fundo no CRM sem interferir com formulários e tabelas.
- Backend preservado.

# V6

- Resumos por módulo calculados no servidor, com dados reais e isolamento por empresa.
- Visão expansível dos cadastros no dashboard.
- Página pública reformulada com etapas interativas, recursos, planos, FAQ e contratação manual.
- Preservadas as assinaturas e a administração da V5.
- 24 testes de API aprovados; interface isolada verificada com dados simulados.

# V5 — 25/11/2026

- Migração da V4 para gestão manual de assinaturas. Removidas chamadas e webhooks Asaas (plataforma e integradoras); dados legados preservados.
- Administração independente de usuários do CRM, com credenciais criadas no servidor, sessões e CSRF próprios.
- Registro de recebimentos, concessão de cortesia, validade, renovação, suspensão, reativação e histórico.
- Cadastro público substituído por convite de uso único (7 dias), vinculado ao e-mail escolhido pela equipe e condicionado a uma assinatura válida.
- Site comercial com contato WhatsApp/e-mail configurável e contratação sob consulta.
- Bloqueio no backend ao vencer ou suspender; contas antigas aguardam liberação manual.
- 20 testes automatizados aprovados; validação visual completa bloqueada no ambiente.


## V7 — landing roxa interativa e texturas
- Nova landing page com estrutura comercial ampliada, estilo roxo e branco e animações sutis.
- Seções de dores, solução, módulos, contratação, planos e FAQ revisadas.
- Texturas minimalistas e microinterações adicionadas também dentro do CRM.
- Accent roxo definido como padrão em novas instalações.

## V15 — consolidação de funcionalidades
- Groq como provedor padrão, cotas por organização e globais, dados mínimos e sem fallback pago.
- Central comercial, histórico de registros, cálculo solar, PDF revisado, checklist técnico.
- Portal por link restrito e revogável com solicitações de suporte.
- Importação de leituras CSV e alertas; sem alegar sincronização com fabricantes.
- Recuperação de senha SMTP, TOTP administrativo, backup SQLite e cabeçalhos de segurança.
- Dockerfile corrigido para incluir módulos importados.

## V16 — Professional Edition (piloto)
- Central de integrações administrativa, Deye em consulta com isolamento e criptografia, cotas e sincronização opcional.
- Menu recolhível, cadastros guiados, rascunhos, favoritos, dashboard por exibição, calendário, documentos, notificações, busca e jornada ampliadas.
- Suporte, lixeira, consulta CEP/CNPJ, aviso de duplicidade, chat com histórico e identidade de proposta por empresa.
- Financeiro dos sócios, limites de IA, configuração Groq/SMTP pelo painel, correções anteriores de e-mail e inicializador.
- Guias próprios de design e TDD; 33 testes aprovados e teste de navegador isolado. Limitações em COMECE_AQUI_V16.md.

## V17 — Ultimate Edition (piloto)
- V16 + diagnóstico Deye preservados.
- Marketplace visual, cotação congelada com preço calculado no servidor, PDF com fotos, aceite comercial por link e encaminhamento idempotente da operação.
- Portal com convite e acesso independente, fotos de OS, validação de imagens, backup SQLite opcional e verificação de restauração.
- Interface Glass/Minimal, abas, menu compacto, ficha cliente, dashboard reordenável e IA contextual.
- Limites e itens pendentes documentados em COMECE_AQUI_V17.md.

## V18 — Premium Redesign
- Dashboard com prioridade visual, ações rápidas, perfis de exibição, estados vazios compactos e separação dos leads recentes do financeiro.
- Navegação reorganizada em grupos e abas relacionadas sem excluir registros; ícones específicos.
- Marketplace independente e construtor de proposta em seis etapas no módulo de origem. Rascunho local e revisão com itens/valores.
- Textura de granulação fina e aurora, grid opcional e superfície sem textura. Ajustes no tema claro e no contraste da seleção do menu.
- Teste de navegador V18, documentação e orientações de design revisadas; backend V17 preservado.

## V19 — Estabilidade
- Corrige cálculo de caixa, pendências e cancelamentos, validação de campos e vínculos.
- Protege tentativas repetidas de criação de proposta, reativação de equipe e função do proprietário.
- Seletores de registros vinculados, edição sem formulário impossível para propostas congeladas, filtros de navegação por cargo.
- Amplia regressão e mantém o visual V18 e conectores existentes.

## V20 — Cadastros inteligentes
- Seletores contextuais, reaproveitamento de vínculos, autor/data automáticos de notas, prazos opcionais.
- Dimensionamento com seleção de lead e módulo; sugestão de quantidades e verificação de potência em proposta, margem efetiva e condições de pagamento.
- Calculadora de comissão; coerência do status de pagamento e progresso da instalação.
- Bloqueio de vínculos entre clientes incompatíveis e relatório financeiro mensal apenas realizado.
- 57 testes de servidor e regressão Chromium isolada.

## V21 — Automação inteligente
- Leitura assistida de conta de energia (texto/PDF; OCR local opcional), revisão explícita.
- NASA POWER por coordenadas, base municipal opcional, sugestões de módulos/inversor sem validação elétrica.
- Financiamento e projeções; revisão de propostas com referência ao original; relatório por período e exportações.
- Movimentações de estoque auditáveis, importação CSV de categoria/potência, catálogo DEMO incorporado.
- Validação de requisições não repete conteúdo sensível; Dockerfile inclui módulos cumulativos.
- 70 testes pytest aprovados; navegação nova testada em Chromium. APIs externas não homologadas.

## V22 — Base estável para homologação
- Índices compostos, dashboard com agregações seletivas, tabelas com paginação e busca abrangente, busca global sem o teto antigo.
- NASA por município/UF, localização assistida do lead e cache da base local; coordenadas manuais avançadas.
- Diagnóstico administrativo, readiness, limite de corpo API, revogação de sessão ao desativar, restrições comerciais do técnico e modo de produção opcional.
- Testes e benchmark sintético documentados. Pendências externas e internas explícitas. Preservação da identidade visual V18–V21.

## V23
Leads com alertas e perdas, propostas com validade e atividade de link, agenda CSV, financeiro enxuto, comissões padrão e venda vinculada à operação. Dashboard preservado.
