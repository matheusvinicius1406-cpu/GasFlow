# GasFlow — Documentação Oficial

Índice central da documentação do GasFlow. Todo documento abaixo foi escrito a
partir do código e da infraestrutura **realmente presentes** no repositório na
data indicada. Onde não havia evidência de funcionamento, o texto diz
explicitamente "não verificado" em vez de assumir que o recurso existe.

| | |
|---|---|
| **Versão documentada** | `1.4.0` (frontend/desktop/mobile em lockstep; `version.json`) |
| **Branch oficial** | `main` (única branch permanente) |
| **Última consolidação** | 2026-12-30 (limpeza técnica do repositório) |
| **Escopo** | Backend, Frontend, Desktop, Mobile Driver PRO, Home Server, WhatsApp, Agente, Relay, IA, Infra, CI/CD, Docs, Marketing (planejamento) |

> **Regra de leitura.** `docs/STATUS_E_PLANO.md`, os checkpoints de outubro e os
> relatórios de campanhas antigas são **documentos históricos**: preservam o
> contexto da época e não representam o estado atual. O estado atual vem do
> código, do `README.md`, do `CHANGELOG.md` e dos relatórios datados mais
> recentes deste índice.

---

## Por onde começar

| Se você é… | Comece por |
|---|---|
| Desenvolvedor novo | [Visão geral do sistema](architecture/SYSTEM_OVERVIEW.md) → [Backend](architecture/BACKEND.md) → [Procedimentos de desenvolvimento](architecture/DEVELOPMENT.md) |
| DevOps / infra | [Infraestrutura](architecture/INFRASTRUCTURE.md) → [Deploy](architecture/DEPLOY_MAINTENANCE.md) → [Backup](architecture/BACKUP_RECOVERY.md) |
| Product / negócio | [Produto e proposta de valor](business/PRODUCT_AND_VALUE.md) → [Módulos](functional/MODULES.md) |
| Operação (Marcos Gás) | [Manual do operador](manual/OPERATOR_MANUAL.md) |
| Time de Marketing | [GasFlow Marketing](marketing/README.md) |

---

## 1. Arquitetura (técnica)

| # | Documento | Conteúdo |
|---|---|---|
| 1 | [Visão geral do sistema](architecture/SYSTEM_OVERVIEW.md) | Componentes, fronteiras, comunicação (tópicos 1 e 13) |
| 2 | [Backend](architecture/BACKEND.md) | FastAPI, DDD em 4 camadas, casos de uso, repositórios |
| 3 | [Frontend](architecture/FRONTEND.md) | React 19 + Vite, features, design system |
| 4 | [Desktop](architecture/DESKTOP.md) | Electron, backend embutido, agente de impressão |
| 5 | [Mobile Driver PRO](architecture/MOBILE_DRIVER_PRO.md) | React Native, offline-first, autenticação do entregador |
| 6 | [Home Server](architecture/HOME_SERVER.md) | Fonte de verdade, Docker, Caddy, Guardian |
| 7 | [GasFlow AI](architecture/GASFLOW_AI.md) | Providers, tools, prompts, conversas |
| 8 | [Banco de dados](architecture/DATABASE.md) | Entidades, relacionamentos, migrations, multi-tenant |
| 9 | [APIs e contratos](architecture/API_CONTRACTS.md) | Superfícies REST, versionamento, idempotência |
| 10 | [Autenticação e permissões](architecture/AUTH_AND_PERMISSIONS.md) | JWT, refresh, RBAC, credenciais de serviço |
| 11 | [Segurança](architecture/SECURITY.md) | Superfície de ataque, hardening, LGPD |
| 12 | [Infraestrutura e Docker](architecture/INFRASTRUCTURE.md) | Compose, redes, volumes, imagens |
| 13 | [Comunicação entre componentes](architecture/SYSTEM_OVERVIEW.md#comunicação-entre-componentes) | Diagrama de fluxos e contratos |
| 14 | [Integrações externas](architecture/INTEGRATIONS.md) | WhatsApp Cloud, geocoding, roteamento, pagamentos |
| 15 | [Atualizações automáticas](architecture/AUTO_UPDATES.md) | Desktop (electron-updater) e APK (Driver PRO) |
| 16 | [Logs e monitoramento](architecture/OBSERVABILITY.md) | Logs estruturados, Prometheus, Grafana, alertas |
| 17 | [Backup e recuperação](architecture/BACKUP_RECOVERY.md) | SSD, scripts, restore verificado |
| 18 | [Deploy e manutenção](architecture/DEPLOY_MAINTENANCE.md) | Produção, atualização, rollback |
| 19 | [Testes e homologação](architecture/TESTING.md) | pytest, Vitest, node:test, Playwright |
| 20 | [Procedimentos de desenvolvimento](architecture/DEVELOPMENT.md) | Setup, convenções, gates de qualidade |
| 21 | [Auditoria Fleetbase](architecture/FLEETBASE_AUDIT.md) | Estado no repo/ambiente, recursos oficiais, matriz, decisão: não adotar |
| 22 | [Estratégia Rust](architecture/RUST_STRATEGY.md) + [ADR-0001](architecture/adr/ADR-0001-estrategia-rust.md) | Candidatos, métricas, decisão: não adotar agora |
| 23 | [Integração n8n](architecture/N8N_INTEGRATION.md) | Compose separado, workflows sem segredos, runbook, backup/restauração |
| 24 | [Arquitetura e auditoria da IA](architecture/GASFLOW_AI_ARCHITECTURE.md) | Provedores, custo zero, auditoria real, privacidade e limites |

Complementos existentes: [Mapa DDD](architecture/DDD_MAP.md),
[OSRM](routing/osrm.md), [modo central do Desktop](desktop/CENTRAL_MODE.md),
[Roadmap Rust anterior](architecture/GASFLOW_RUST_ROADMAP.md).

## 2. Funcional

| Documento | Conteúdo |
|---|---|
| [Módulos do sistema](functional/MODULES.md) | Finalidade, público, permissões, regras, dados, limitações de cada módulo |
| [README funcional](functional/README.md) | Como navegar pelos módulos e o que é operacional vs. protótipo |

## 3. Comercial e operacional

| Documento | Conteúdo |
|---|---|
| [Produto e proposta de valor](business/PRODUCT_AND_VALUE.md) | Problema, segmentos, benefícios, jornada |
| [Operação e políticas](business/OPERATION_AND_POLICIES.md) | Implantação, cadastros, atendimento, KPIs, políticas |
| [Monetização](business/MONETIZATION.md) | Hipóteses de receita, sem preços inventados |
| [Manual do operador](manual/OPERATOR_MANUAL.md) | Rotina diária, permissões, falhas, recuperação |

## 4. GasFlow Marketing (novo produto — planejamento)

| Documento | Conteúdo |
|---|---|
| [Visão do módulo](marketing/README.md) | Escopo, princípios, o que é e o que não é |
| [Auditoria e benchmark](marketing/AUDIT.md) | Estado atual do repositório + Muse/Meta |
| [Matriz de integrações](marketing/INTEGRATIONS_MATRIX.md) | Meta, Google Ads, TikTok: permissões, limites, custos |
| [Arquitetura](marketing/ARCHITECTURE.md) | Módulos, filas, tokens, segurança, IA |
| [Dados e APIs](marketing/DATA_MODEL_AND_APIS.md) | Entidades, migrations, endpoints, webhooks |
| [Roadmap](marketing/ROADMAP.md) | M1–M7 com critérios de aceite |

## 5. Relatórios, auditorias e missão IA2

- Entregáveis A–H da missão IA2: [reports/MISSION_IA2_INDEX.md](reports/MISSION_IA2_INDEX.md).
- Relatórios históricos de marcos e evidências: [reports/README.md](reports/README.md).
- Limpeza técnica e governança de 2026-12-30: [reports/LIMPEZA_REPOSITORIO_2026-12-30.md](reports/LIMPEZA_REPOSITORIO_2026-12-30.md).
- Auditorias: [audits/](audits/) e [audits/AUDIT_01_PROJECT_COMPLETION/](audits/AUDIT_01_PROJECT_COMPLETION/).
- Specs de release/produto: [specs/](specs/).

## 6. GasFlow AI

| Documento | Conteúdo |
|---|---|
| [Auditoria e correções 2026-12-30](gasflow-ai/AUDITORIA-CORRECOES-2026-12-30.md) | Persistência de sessões, idempotência, pagamento/parcelamento, privacidade e testes |
| [Orquestrador e agente comercial 2026-12-29](gasflow-ai/ORQUESTRADOR-AGENTE-COMERCIAL-2026-12-29.md) | Arquitetura do orquestrador, agente `sales`, aprovação humana e custo zero |
| [Provedores gratuitos 2026-12-30](gasflow-ai/PROVEDORES-GRATUITOS-2026-12-30.md) | Auditoria de provedores free-only, sem cartão e sem fallback pago |
| [Arquitetura e auditoria da IA](architecture/GASFLOW_AI_ARCHITECTURE.md) | Provedores, custo zero, auditoria, privacidade e limites |
| [GasFlow AI](architecture/GASFLOW_AI.md) | Providers, tools, prompts e conversas |

Relatórios históricos de IA (Fases 0–2, multi-provedor e homologação de 2026-12-04) ficam em [gasflow-ai/](gasflow-ai/).

## 7. Documentação histórica e por componente

- [Status e plano mestre (histórico, 20/10/2026)](STATUS_E_PLANO.md)
- [Checkpoints (histórico, 20–21/10/2026)](CHECKPOINT_2026_10_21.md)
- [Home Server (runbooks e evidências)](home-server/README.md)
- [Driver PRO](driver-pro/RELATORIO-APRIMORAMENTO-DRIVER.md)
- [Mobile](mobile/MOBILE-DEPLOY.md)
- [Segurança do repositório](security/repository-hygiene.md)
- [Runbook de operações](operations/RUNBOOK.md)
- [Data migration](data-migration/README.md)
- [CRM](crm/CRM_COMPLETE.md)
- [Entrega / aceite](delivery/STATUS_DE_ENTREGA.md)

---

## Convenções desta documentação

1. **Fato** = observado no código/config do repositório (com caminho citado).
2. **Hipótese** = proposta ou inferência, sempre marcada como tal.
3. **Não verificado** = existe arquivo/tela, mas não há evidência de execução,
   integração ou teste que comprove funcionamento em produção.
4. Diagramas usam Mermaid e devem refletir o código, não o roadmap.
