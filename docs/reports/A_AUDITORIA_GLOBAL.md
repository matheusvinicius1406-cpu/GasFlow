# Relatório A — Auditoria Global do Repositório

**Base:** `freebuff/dd4a138224e50a52f4453eaf` @ `3a95444` · 517 commits ·
2026-12-06.

## Inventário por componente

| Componente | Responsabilidade | Estado | Dependências | Problemas | Prioridade |
|---|---|---|---|---|---|
| Backend (`backend/`) | API REST, domínio DDD, persistência | Operacional | PostgreSQL/SQLite, Alembic | Routers montados 3×; arquivos de apresentação muito grandes | P2 |
| Frontend (`frontend/`) | SPA de gestão | Operacional | API, React 19, Vite | Componentes grandes; sem feature de marketing | P2/P3 |
| Desktop (`desktop/`) | App Windows com backend embutido | Operacional | Electron, backend, agente, WhatsApp | `dist/` compilado versionado; instalador sem assinatura (histórico) | P1/P2 |
| Mobile Driver PRO (`mobile/`) | App do entregador | Operacional | API, Android, updater | `debug.keystore` versionado | P2 |
| Home Server (`deploy/`, composes) | Fonte de verdade | Operacional (documentado) | Docker, Caddy, Cloudflare | 10 composes sem consolidação | P2 |
| Banco (`migrations/`) | Schema versionado | Operacional | Alembic | Head único hoje; histórico já teve 2 heads | P3 |
| APIs | Contratos REST | Operacional | — | 3 prefixos; rotas legadas sem depreciação | P2 |
| Auth/RBAC | Acesso e permissões | Operacional | JWT, bcrypt, service keys | Cobertura boa; falta permissões de marketing | P3 |
| Integrações | WhatsApp, IA, geocoding, OSRM, PIX | Operacional/Parcial | Provedores externos | Canal Baileys não oficial; sem redes sociais/ads | P2 |
| GasFlow AI | Assistente com tools | Operacional | Provider LLM | Sem fila, sem limite de custo documentado | P2 |
| Atualização automática | Desktop e APK | Operacional | GitHub Releases | Processo de bump manual e disperso | P2 |
| Infra/Docker | Orquestração | Operacional | Docker, GHCR | Muitas variantes de compose | P2 |
| Scripts | Operação/backup/lab | Operacional | SO, banco | Dispersos entre `scripts/` e `deploy/` | P3 |
| CI/CD (`.github/workflows`) | 6 workflows | Operacional | GH Actions | Sem deploy automatizado (por design) | P3 |
| Testes | 336 arquivos de teste | Operacional | pytest/Vitest/node/Playwright | Cobertura 57% declarada; não executados aqui | P2 |
| Documentação | 106 arquivos `.md` | **Reorganizada** | — | Duplicação histórica e contradições | P2 |
| WhatsApp (`whatsapp/`) | Conexão e campanhas | Operacional | Baileys, backend | Canal não oficial; risco de bloqueio | P2 |

## Achados por prioridade

### P0 — crítico (segurança, perda de dados, indisponibilidade)

**Nenhum P0 confirmado na auditoria estática.** Não foram encontrados segredos
versionados (apenas `.env.example` e código de credenciais), nem migrations
divergentes no estado atual. Ressalva: não houve teste em execução; um P0 de
runtime só pode ser confirmado com a stack no ar.

### P1 — compromete funcionalidade importante

1. **Instalador Windows sem assinatura de código** em releases anteriores
   (`docs/STATUS_E_PLANO.md`, item D3) → risco de reputação e bloqueio pelo
   Windows SmartScreen.
2. **Canal WhatsApp não oficial (Baileys)** como caminho principal → risco de
   bloqueio da conta do cliente. Mitigação parcial: Cloud API oficial já
   implementada.
3. **Dependência de release no GitHub** para auto-update do desktop, sem
   espelho → atraso/indisponibilidade de atualização.

### P2 — arquitetura e manutenção

4. Routers montados em três prefixos (`/`, `/api/v1`, `/api`) — superfície
   duplicada.
5. Arquivos de apresentação muito grandes (`delivery_ops.py` 57 KB,
   `whatsapp/gateway.py` 55 KB, `driver_api.py` 49 KB, `finance.py` 48 KB,
   `admin.py` 41 KB).
6. `desktop/dist` compilado versionado; fonte do main process não é a única
   fonte de verdade.
7. `mobile/android/app/debug.keystore` versionado.
8. 10 arquivos de compose sem base+overlay.
9. Documentação histórica extensa, com afirmações desatualizadas (ex.: README
   chama o relay de "Go" quando é Python).
10. Sem tracing distribuído nem agregação central de logs.
11. Sem versionamento/depreciação formal das rotas legadas.

### P3 — melhorias futuras

12. Sem SAST/DAST além de Trivy.
13. Sem avaliação de qualidade/custo da IA.
14. Cobertura de testes por módulo não medida.
15. Ícones/artefatos gerados poderiam ter verificação de drift no CI.

## Evidências de funcionamento (o que é real)

- 33 migrations Alembic com baseline e merges documentados.
- 165 arquivos de teste no backend, incluindo auth negativo, concorrência de
  caixa e isolamento de tenant.
- 9 specs E2E Playwright cobrindo fluxos de operação.
- 6 workflows de CI/CD ativos.
- Adapter oficial da Graph API (`cloud_api_adapter.py`) e adapter Baileys.
- Monitoramento Prometheus/Grafana/Alertmanager configurado.
- Scripts de backup e restore verificados no Home Server.

## O que **não** foi possível verificar

Execução de testes, build de imagens, app Electron, APK Android, publicação em
redes sociais e comportamento do Home Server. Tudo isso exige ambiente próprio.

## Conclusão

O GasFlow é um sistema **maduro e testado**, com dívida concentrada em
organização, tamanho de arquivos e documentação — não em ausência de
funcionalidade. A prioridade P1 é assinatura de código e redução de dependência
do canal não oficial. O módulo Marketing é greenfield e não deve ser confundido
com o que já existe.
