# 00 — Índice Geral

**Data-base:** 2026-12-17

| # | Documento | Estado | Observação |
|---|---|---|---|
| 01 | [Matriz Legal](01-MATRIZ-LEGAL.md) | Verificado em fontes oficiais (2026-12-17) | Base para as demais decisões |
| 02 | [Inventário de Dados](02-INVENTARIO-DADOS.md) | Levantado por leitura de código e bancos locais | Dados de produção no Home Server não acessados |
| 03 | [ROPA](03-REGISTRO-TRATAMENTO-ROPA.md) | Levantado | Bases legais marcadas como "proposta — revisão jurídica" |
| 04 | [Inventário de Bancos](04-INVENTARIO-BANCOS.md) | Levantado + seleção segura | Inclui nome atual, nome-alvo, plano de transição e proteção local |
| 05 | [Arquitetura e Fluxo de Dados](05-ARQUITETURA-E-FLUXO-DADOS.md) | Levantado | Origem → serviço → banco → consumidor → terceiro |
| 06 | [Matriz de Bases Legais](06-MATRIZ-BASES-LEGAIS.md) | Proposta técnica | Revisão jurídica obrigatória |
| 07 | [Retenção e Descarte](07-POLITICA-RETENCAO-DESCARTE.md) | Parcial | Lacunas registradas |
| 08 | [Inventário de Cookies](08-INVENTARIO-COOKIES.md) | Levantado | Sem cookies HTTP; localStorage e recursos externos mapeados |
| 09 | [Política de Segurança](09-POLITICA-SEGURANCA.md) | Atualizado 2026-12-17 | S2/S10 corrigidos no código; S3 preparado; lacunas restantes |
| 10 | [Matriz de Acesso](10-MATRIZ-ACESSO.md) | Levantado | RBAC real + pendências |
| 11 | [Gestão de Incidentes](11-GESTAO-INCIDENTES.md) | Criado | Prazo de 3 dias úteis (Res. 15/2024) |
| 12 | [Direitos dos Titulares](12-DIREITOS-TITULARES.md) | Parcial | Export/erase de cliente, lead e entregador funcionais; usuário/WhatsApp manuais |
| 13 | [Fornecedores e Operadores](13-FORNECEDORES-E-OPERADORES.md) | Levantado | Papéis propostos |
| 14 | [Transferência Internacional](14-TRANSFERENCIA-INTERNACIONAL.md) | Levantado | Avaliação pendente de mecanismo legal |
| 15 | [Riscos e RIPD](15-AVALIACAO-RISCOS-RIPD.md) | Criado | Inclui GPS e IA |
| 16 | [Legítimo Interesse](16-LEGITIMO-INTERESSE.md) | Proposta | Teste de balanceamento pendente de revisão |
| 17 | [ECA Digital](17-ECA-DIGITAL.md) | Avaliado | Não aplicável ao painel interno; revisão no site público |
| 18 | [Desenvolvimento Seguro](18-DESENVOLVIMENTO-SEGURO.md) | Criado | Privacy by Design |
| 19 | [Backup e Restauração](19-BACKUP-RESTAURACAO.md) | Atualizado 2026-12-17 | GPG obrigatório no backup SSD; teste de cifra/restauração em lab |
| 20 | [Termos e Documentos](20-TERMOS-E-DOCUMENTOS.md) | Criado | Separação por público |
| 21 | [Plano de Adequação](21-PLANO-DE-ADEQUACAO.md) | Criado | Fases A–H |
| — | [Relatório Final](RELATORIO-FINAL-GOVERNANCA-E-PRIVACIDADE.md) | Consolidado | Percentuais e pendências |
| — | [Relatório de Correções de Segurança e Dados](RELATORIO-CORRECOES-SEGURANCA-E-DADOS.md) | Consolidado 2026-12-17 | Segunda etapa: estado anterior → final, testes e evidências |

## Documentos públicos (rascunhos — NÃO publicar)

- [Política de Privacidade](public/politica-de-privacidade.md)
- [Política de Cookies](public/politica-de-cookies.md)
- [Termos de Uso](public/termos-de-uso.md)
- [Aviso — Clientes](public/aviso-privacidade-clientes.md)
- [Aviso — Driver PRO](public/aviso-privacidade-driver.md)

## Documentos internos complementares

- [Estado inicial do Git / preservação](internal/evidencias/00-estado-inicial-git.md)
- [Evidência das alterações desta missão](internal/evidencias/01-alteracoes-2026-12-17.md)
- [Evidência da proteção das bases locais](internal/evidencias/02-protecao-bases-locais-2026-12-17.md)
- [Procedimento de roles PostgreSQL](internal/procedimentos/roles-postgresql.md)
- [Modelos de incidente](internal/modelos/incidente-relatorio-preliminar.md)
- [Procedimento de atendimento ao titular](internal/procedimentos/atendimento-titular.md)
- [Modelo de solicitação de titular](internal/modelos/solicitacao-titular.md)
- [Checklist de novo fornecedor](internal/procedimentos/novo-fornecedor.md)
- [Matriz de risco](internal/matrizes/matriz-risco.md)
