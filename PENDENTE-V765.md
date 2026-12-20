# SolarViewer CRM: o que ainda falta (depois da V765)

Repositório oficial: victortheeng/SolarViewer-CRM (main). Último commit desta rodada: V764.
Regras: não mudar funcionalidade sem o dono pedir; visual em camadas (glass-v760.css entra no pacote via static/css-bundle.txt e scripts/build_css.py); trocar o ?v= de todo JS alterado em static/index.html; sem emojis e sem travessões nas respostas.

## Feito na V760 a V764 (não refazer)
- Seda a 30 fps com reação ao mouse (fx-silk.js).
- Troca de página sem aparecer duas vezes; Voltar entra junto com a página (fx-motion.js, fx-ui.js).
- Modo Compacto valendo no site todo (glass-v760.css).
- Anterior/Próxima só aparece quando há mais de uma página (Leads, Propostas, Financeiro).
- Lateral volta com os mesmos grupos abertos depois de recolher e expandir.
- Cache longo só para crm.bundle.css (versão = hash) e fontes (server.py, 3 linhas de cabeçalho).
- Confete de novo lead e venda desenhado num canvas só (app.js, função burst).
- Pendências/documentação: dados e unidades à esquerda, documentos à direita, sem sobrepor; "+ Anexar" volta a ser botão (fx-v700.js dropzones ignora input dentro de .btn/label.btn/.sv274-upload).
- Detalhe da proposta (Resumo financeiro, Equipamentos, Atendimento etc.) em vidro.
- Opção "Caixas lisas (sem vidro)" no menu Aparência (classe html.sv-solid, localStorage sv-solid).
- Removido o botão "Registrar aprovação" do detalhe da proposta.
- "Observações para o vendedor" virou "Detalhes do pagamento" na análise de financiamento.

- V765: a lista nacional de cidades do IBGE é baixada em segundo plano quando o servidor liga (regional_grid.py, _prewarm), então a primeira busca de cidade não espera. O cache de 1 dia já existia.
- V765: "Caixas lisas (sem vidro)" também em Configurações > Identidade do CRM > Aparência.
- Varredura automática dos modais que abrem sem dados: nenhuma caixa sobreposta nem botão gigante.

## Falta fazer
1. **Conferir a tela de pendências com dados reais** (proposta vendida > pendências), no computador e no celular. A correção foi feita pelo CSS sem conseguir abrir essa tela com dados aqui.
2. **Varredura de telas "jogadas"** como era a de pendências: abrir todos os modais e etapas (financiamento, análise de financiamento, documentação etapas 1 a 3, contrato, instalação, pós-venda, ordens de serviço) e procurar seções sobrepostas, botões gigantes e quadros de arrastar arquivo dentro de botões. Regras antigas com `:last-of-type{grid-column:1/-1}` costumam causar sobreposição.
3. **Efeito de conquista travado**: é o confete de lead/venda (svCelebrate > burst), já trocado por canvas na V763. Se continuar travado depois da publicação, descobrir qual efeito é (o confete de lead/venda já foi trocado por canvas). Procurar outras animações com muitos elementos se mexendo por cima do vidro e passar para canvas ou pausar o desfoque durante o efeito.
4. **Lentidão** (precisa mexer no servidor, só com autorização do dono):
   - Localização: a lista de cidades já fica pronta ao ligar (V765). Se ainda demorar, o tempo vem da consulta da distribuidora na ANEEL por cidade (regional_grid.distributor_candidates, cache de 1 dia); dá para pré-carregar as cidades mais usadas.
   - Buscar kits: os kits vêm da API da Fortlev, por fora (fortlev_catalog.py). O servidor já guarda as respostas por 5 a 60 minutos, então a demora é a própria Fortlev na primeira busca. V766 (autorizado): static/fx-prefetch.js chama GET /api/fortlev/surfaces?city= quando a cidade (deliveryCity) é preenchida na Nova proposta, aquecendo o cache de cidades e telhados da Fortlev (1 hora). Se ainda demorar, o próximo passo seria aquecer também region_center e os componentes do centro de distribuição.
   - Abrir proposta e lead demorando: medir no navegador do site publicado (F12 > Rede) quais chamadas /api demoram; não dá para medir com a base de teste vazia.
6. Lugares que ainda estão no modelo antigo: com "Caixas lisas" desligado, procurar fundos pretos sólidos com textura dentro de modais e painéis e passar para o vidro (`var(--g-surface-soft)`, borda `var(--g-border)`).

## Publicação
O projeto não tem publicação automática configurada no repositório (só Dockerfile). Depois do push, é preciso publicar de novo no painel da hospedagem. Para conferir: no site, Ctrl+U e procurar `fx-prefetch.js?v=766`.
