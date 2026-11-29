# Critérios de aceite antes da comercialização

A V22 é uma base para homologação, não uma certificação de produção. Não é necessário reconstruir o visual para continuar, mas ainda há trabalho técnico e externo.

- [ ] Instalação Windows real, backup, restauração e atualização com cópia do banco da empresa.
- [ ] Jornada de venda completa com integradora piloto e permissões dos perfis, incluindo todos os botões de uso crítico.
- [ ] NASA POWER com a base completa de municípios instalada e consulta real; OCR com contas reais.
- [ ] Homologar Deye com usinas autorizadas; negociar ao menos um fornecedor com API e direito de uso comercial; outros fabricantes e WhatsApp conforme necessidade.
- [ ] Domínio, DNS, TLS, proxy, PostgreSQL, migração supervisionada e conferência dos registros, backups externos criptografados e restauração, monitoramento, limites de upload e de tráfego no proxy.
- [ ] MFA dos sócios, auditoria de segurança completa (incluindo permissões granulares, autenticação, sessões, concorrência, uploads e dependências), testes de carga simultânea e proteção distribuída contra abuso. O limitador atual de tentativas é local ao processo; não protege uma implantação distribuída sozinho. Não habilitar vários workers antes de validar migrações, concorrência e tarefas periódicas.
- [ ] Revisão comercial/jurídica: planos, regularização, termos, privacidade, LGPD, contratos, autorizações de APIs e responsabilidade técnica.
- [ ] Beta controlado e correção de falhas críticas antes do lançamento.

## Recursos planejados ainda não concluídos nesta versão
Montagem automática de kits completos com acessórios, compatibilidade elétrica completa (tensão, corrente, MPPT, strings etc.), reservas automáticas de estoque, precificação completa com frete/impostos/comissão integrados, IA com ações, editor avançado de automações, filtros por filial, permissões granulares, MFA dos usuários de integradoras, backup remoto automatizado e homologação PostgreSQL. Mantidas as funcionalidades V21 existentes. Os cálculos são estimativas e as sugestões de equipamentos requerem validação profissional.

A pesquisa de texto agora cobre os registros antigos nos módulos suportados; ainda percorre dados do banco. Nem todos os seletores e módulos usam paginação. Não foram feitas otimizações gráficas profundas, novos conectores externos, auditoria integral ou implantação. O resultado local não permite prometer uma capacidade de produção.
