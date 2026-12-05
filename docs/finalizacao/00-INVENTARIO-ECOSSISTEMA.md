# GasFlow — Inventário do Ecossistema (Fase Zero)

| | |
|---|---|
| **Data da auditoria** | 2026-11-30 |
| **Escopo** | Inventário somente leitura de repositórios, aplicações, serviços e integrações |
| **Alterações de código** | Nenhuma |
| **Commits / push** | Nenhum |
| **Ambiente** | Windows 11 + WSL2 `GasFlow-HS` (Ubuntu 24.04), Docker 29.9.3 / Compose v5.7.1 |
| **Método** | `git` (branch/HEAD/status/worktrees), leitura de manifests e código, `docker ps/inspect/logs`, `systemctl`, `curl` local, relatórios e evidências já existentes |

> Regra aplicada: nenhum item é classificado como concluído por existir código, rota, tela ou build.
> Onde não houve reexecução nesta auditoria, o documento diz explicitamente **“evidência anterior, não reexecutada”**.

---

## 1. Resumo executivo

O ecossistema **não são repositórios separados**: é **um único repositório Git** (`GasFlow/.git`)
com **8 worktrees** e **um clone independente em produção** (`/srv/gasflow-native` no WSL).
O monorepo contém backend, frontend, desktop, app do entregador, gateway WhatsApp, agente de
integração, relay, observabilidade e o novo GasFlow Server (dashboard do Home Server).

O produto está **materialmente construído** e o Home Server está **no ar**, mas a auditoria
encontrou três riscos estruturais que precisam ser resolvidos antes de qualquer homologação:

1. **`main` não é a árvore que roda em produção.** O clone `/srv/gasflow-native` está no branch
   `release/monorepo-home-server-cloudflare` (`6f565b4`), cujo commit **não existe** no repositório
   de desenvolvimento; há 387 arquivos de diferença e 10 arquivos modificados/untracked em produção.
   A imagem/backend em execução inclui `backend/app/presentation/api/core/server_overview.py`,
   que **não existe em `main`** — exatamente o endpoint usado e validado pelo GasFlow Server (F3.4.4).
2. **Acesso externo está fora do ar.** O container `gasflow-hs-lab-cloudflared` está “Up”, mas o log
   repete `ERR Register tunnel error ... Unauthorized: Tunnel not found` a cada 17–32 s. O hostname
   antigo de quick tunnel não resolve. “Container rodando” não é tunnel funcional.
3. **As suítes não foram revalidadas na árvore `main`.** O último verde completo conhecido
   (backend 2765, frontend 528, WhatsApp 187, em 26/11) foi executado em `/srv/gasflow-native`
   (`6f565b4`), não em `main` (`0c69834`). O app do entregador, reexecutado hoje, tem 2 arquivos
   falhando por dependência ausente no ambiente (`zustand`/`node_modules`), não por regressão de código.

**Classificação da Fase Zero:** inventário **CONCLUÍDO**; produto **PRONTO PARA HOMOLOGAÇÃO
CONTROLADA somente após reconciliar as árvores e restaurar o tunnel** — hoje está **PARCIAL/BLOQUEADO**
nesses dois pontos.

---

## 2. Repositório Git

| Item | Valor |
|---|---|
| Repositório canônico | `C:\Users\mathe\OneDrive\Desktop\automação zap\GasFlow` (`.git`) |
| Worktrees | 8 (tabela §3) |
| Branch de trabalho atual | `feat/f8-home-server-ui` (worktree `GasFlow-f8`) |
| HEAD | `0c69834775ad942e0f820f74a31c339481e7e840` |
| `main` | mesmo commit `0c69834` (495 commits; raiz `e4e6e72`) |
| `origin/main` | `0c69834` |
| Remoto | `github.com/matheusvinicius1406-cpu/GasFlow` |
| Status em `GasFlow-f8` | ` M .gitignore`, `?? docs/server-app/`, `?? server-app/` |
| Status nos demais worktrees | limpo (0 alterações) |
| Tag de release | `v1.2.0`; versões atuais: frontend/desktop `1.2.1`, mobile `1.2.2`, WhatsApp `1.1.7`, server-app `0.1.0` |

### 2.1 Achado crítico de histórico

`main` e os branches antigos (`sec-02-whatsapp-gateway`, `feature/d2-qr-device-binding-v2`,
`release/home-server-candidate`, etc.) têm **históricos sem ancestral comum**:

- raiz de `main`: `e4e6e72` (2026-06-06, “Initial commit”);
- raiz dos branches antigos: `1bdc633`;
- `git merge-base main sec-02-whatsapp-gateway` → **NONE**.

`main` é a linha consolidada (contém os trabalhos de SEC-01/02, CVE do body-parser, D2, M2 etc.
como commits próprios), mas **não é possível mergear** os branches antigos normalmente. Eles devem
ser tratados como **histórico/evidência**, não como base de integração.

---

## 3. Worktrees e branches

| Worktree (caminho absoluto) | Branch | HEAD | Estado | Papel |
|---|---|---|---|---|
| `...\GasFlow` | `sec-02-whatsapp-gateway` | `bc41c68` | limpo | Linha histórica SEC-02 (histórico não relacionado a `main`) |
| `...\GasFlow-f8` | `feat/f8-home-server-ui` | `0c69834` | 3 entradas | **Árvore atual de `main`** + F3.4.4 (server-app, docs) |
| `...\GasFlow-integration` | `feature/d2-qr-device-binding-v2` | `b4205a4` | limpo | Integração D2/QR (WIP preservado) |
| `...\GasFlow-m2-global` | `campaign/m2-global-50pct` | `96232d8` | limpo | Campanha M2 / overlay Quick Tunnel |
| `...\GasFlow-d2-qr-implementation` | `GasFlow-d2-qr-implementation` | `599e2d3` | limpo | Implementação D2/QR de referência |
| `...\GasFlow-freebuff` | `parallel/freebuff-mobile-p0` | `92e3d50` | limpo | Correções P0 do app do entregador |
| `...\GasFlow-cve-fix` | `fix/security-body-parser-cve` | `3247952` | limpo | Correção CVE body-parser (já consolidada em `main`) |
| `...\GasFlow-opencode` | `parallel/opencode-data` | `d256ac6` | limpo | Ferramental de backup/recuperação |

Branches sem worktree relevante: `main`, `release/home-server-candidate`, `archive/main-local-pre-sync-20261127`,
`feature/d2-qr-device-binding`, `integration/gasflow-finalization-2026-11-06`, `parallel/freebuff-infra`.

### 3.1 Cópias e evidências (não são aplicações)

| Caminho | Conteúdo | Uso |
|---|---|---|
| `...\GasFlow-backups\` | 3 cópias de worktrees (mobile/integration/d2) de 27/11 | Recuperação pontual; **não usar como base** |
| `...\gasflow-f3411-backup-20261128-155048\` | backup pré-F3.4.1.1 | Recuperação |
| `...\gasflow-f342-backup-20261128-155847\` | backup pré-F3.4.2 | Recuperação |
| `...\evidence-*\` (≈30 diretórios) | logs, capturas, resumos de fases anteriores | **Fonte de evidência**, não código |
| `...\GasFlow-d2-qr-spec.md`, `delivery_app_mockup.html` | especificação/material de apoio | Referência |
| `...\nul` | arquivo criado acidentalmente por `> nul` (Windows) | Lixo; não apagar sem autorização |

---

## 4. Componentes do monorepo

### 4.1 Backend (`backend/`)

| Item | Valor |
|---|---|
| Linguagem / framework | Python 3.12+ · FastAPI · SQLAlchemy 2.1.4 · Pydantic · Alembic |
| Gerenciador | `requirements.txt` + venv (sem Poetry) |
| Arquitetura | DDD em 4 camadas: `domain/`, `application/`, `infrastructure/`, `presentation/` |
| API | 48 arquivos de rota em `presentation/api/{core,catalog,finance,logistics,whatsapp}` |
| Migrações | 33 versões, **head único `d2_003`** (verificado) |
| Testes | **158 arquivos** em `backend/tests` |
| Persistência | PostgreSQL (produção) / SQLite (dev); Redis para rate limit/realtime quando configurado |

Domínios presentes: client, order, order_item, product, delivery, payment, financial, inventory,
purchase, coupon, reorder, routing, tracking, security, settings, whatsapp, whatsapp_automation,
whatsapp_provider, communication, segmentation, automation, ai, audio, events.

Módulos funcionais comprovados por código/rotas/testes: autenticação JWT com refresh, RBAC
(ADMIN/MANAGER/OPERATOR/DRIVER/SYSTEM), clientes, produtos/preços, pedidos, entregas, despacho,
financeiro (Order→Payment→Receivable→Ledger), caixa, relatórios, PIX estático (BR Code local),
CRM/contatos, WhatsApp, tracking público, LGPD, integrações, impressão, métricas Prometheus.

Lacunas conhecidas:
- `POST /auth/challenge/generate` (QR de pareamento) existe no backend, mas **não há tela no frontend
  comercial** para gerá-lo (só o app consome).
- Comprovante de entrega: backend aceita `PHOTO`/`SIGNATURE`/`OTP`/`MANUAL_CONFIRMATION`; o app envia
  apenas `MANUAL_CONFIRMATION`.
- O endpoint `/api/admin/server/overview` (usado pelo GasFlow Server) **só existe em `/srv`, untracked**.
- Evidência de suíte: 2765 passed / 0 failed / 30 skipped em 26/11 **em `/srv` (`6f565b4`)**, não em `main`.

### 4.2 Frontend comercial (`frontend/`)

| Item | Valor |
|---|---|
| Stack | React 19 · Vite · TypeScript · React Router 7 · TanStack Query · Tailwind 4 · Recharts |
| Versão | 1.2.1 |
| Testes | **91 arquivos** (528 testes no último verde de 26/11, em `/srv`) |
| Build | `tsc -b && vite build` — exit 0 em 26/11 |

Rotas/módulos reais: login, dashboard, pedidos (lista/novo/detalhe), clientes (lista/novo/detalhe/edição),
produtos (lista/novo/detalhe/edição), WhatsApp (contatos/CRM/organizador/renomeador/listas/campanhas/
automações/contas), entregas, entregadores, estoque, financeiro, relatórios (redireciona para financeiro),
segmentos, recompra, promoções, notas de compra, configurações, integrações, automação, IA, admin
(usuários/auditoria), rastreio público, login/home do entregador via web.

Não foram encontrados placeholders (“em breve”, “TODO: implement”).
**Duplicação relevante:** existem páginas web de entregador (`features/driver`) além do app React Native;
o app nativo é a diretriz oficial, a versão web é legado/fallback.

### 4.3 Desktop (`desktop/`)

| Item | Valor |
|---|---|
| Stack | Electron 44 · TypeScript · electron-builder 26 · electron-updater |
| Versão | 1.2.1 |
| Testes | 19 arquivos (152 testes em 20/10 — evidência antiga) |
| Papel | App **all-in-one legado**: embute frontend, backend FastAPI (PyInstaller), agente e WhatsApp |

Risco: sobrepõe-se ao conjunto `frontend + backend + server-app`. Não deve ser a base da nova
implantação do Home Server; serve como fallback offline/desktop.

### 4.4 App do entregador (`mobile/`)

| Item | Valor |
|---|---|
| Stack | React Native 0.76 · TypeScript · Zustand · AsyncStorage · Keychain · Geolocation |
| Versão | 1.2.2 |
| Testes | **23 arquivos**; 21 passam, **2 falham hoje** (`auth`, `session`) por `zustand` ausente (`node_modules` não instalado) — falha de ambiente, não de código |
| APK | **não presente** na árvore; build Android exige toolchain/Gradle |

Implementado: login, pareamento por QR (`qrPairing`, `PairingScreen`), rota do dia, detalhe da entrega,
ações `start → arrive → complete/fail`, disponibilidade, tracking/GPS em primeiro plano, fila offline
com persistência (`queuePersistence` + AsyncStorage), auto-update de APK, verificação de integridade.

Lacunas: sem push notifications (FCM/Notifee ausentes); comprovante só `MANUAL_CONFIRMATION`;
GPS em background bloqueado pela estratégia atual; APK não recompilado/instalado nesta auditoria.

### 4.5 WhatsApp (`whatsapp/`)

| Item | Valor |
|---|---|
| Stack | Node.js · TypeScript · Express 5 · Baileys 7 (provider dual com whatsapp-web.js) |
| Versão | 1.1.7 |
| Testes | **17 arquivos** / 187 testes no último verde (26/11, em `/srv`) |

Implementado: conexão/QR, reconexão, provider manager, anti-ban (limiter, warmup, quiet hours),
contatos/CRM, listas, campanhas, automações, métricas, autenticação de serviço, dedupe, sync com backend.
Estado real: gateway saudável no container, porém **sessão `disconnected`** (nenhuma conta vinculada) e
`WA_SEND_MODE=dry-run`, `WA_BROADCAST_ENABLED=false`. Nenhum envio real foi comprovado.

### 4.6 Agente de integração (`agent/`)

Node.js/TypeScript 1.1.7. Modelo pull: consulta o backend por integrações devidas e executa; modo IPC
para o desktop. 4 arquivos de teste. Papel: integrações de terceiros e impressão/etiquetas.

### 4.7 Relay (`relay/`)

Python/FastAPI + Cloudflare Tunnel para o rastreador (mobile → relay → desktop → backend). 1 arquivo de
teste. **Sobreposição:** o Home Server atual usa Caddy + cloudflared direto; o relay é legado e não está
no caminho oficial da stack em produção.

### 4.8 GasFlow Server (`server-app/`)

| Item | Valor |
|---|---|
| Stack | Electron 44 · React 19 · Vite · TypeScript · electron-builder (NSIS x64) |
| Versão | 0.1.0 |
| Testes | 4 arquivos / **46 testes** (F3.4.4); reexecutados hoje sem falha |
| Git | **untracked** (`?? server-app/`), junto com `docs/server-app/` |
| Artefatos | instalador NSIS 122.811.496 B, SHA256 `2e0f4e45…`; instalado em `%LOCALAPPDATA%\Programs\GasFlow Server` |

Função: painel administrativo do Home Server (login administrativo real, overview autenticado,
credencial em `safeStorage`, logout, diagnóstico). Depende de `/api/admin/server/overview`, endpoint
**ausente em `main`** e presente apenas na árvore de produção. Sem assinatura digital; Smart App Control
bloqueou o instalador em 2 de 3 tentativas.

### 4.9 E2E (`e2e/`)

Playwright, 8 specs (auth, customers, products, orders, drivers, pix, central financeira, etc.).
**Não executados nesta auditoria**; exigem stack Docker isolada. Última evidência completa é anterior
a 26/11.

### 4.10 Infra versionada (`deploy/`, `monitoring/`, `scripts/`)

`deploy/home-server/` contém Caddyfile, scripts de backup/restore, units systemd, keepalive, preflight
Cloudflare e instaladores de tarefas Windows. `monitoring/` contém Prometheus/Grafana/Alertmanager.
`docker-compose.*` cobre dev, prod, E2E, LAN, lab, lab TLS, quick tunnel e tunnel nomeado.

---

## 5. Estado real do Home Server (verificado em 30/11)

### 5.1 Runtime

- WSL2 `GasFlow-HS` (Ubuntu 24.04), 3 vCPU, 5,8 GiB RAM, Docker 29.9.3 / Compose v5.7.1.
- **12 containers rodando**, a maioria `healthy`:
  `backend`, `frontend`, `postgres`, `redis`, `whatsapp`, `caddy`, `cloudflared`,
  `prometheus`, `grafana`, `alertmanager`, `postgres-exporter`, `node-exporter`.
- Backend `/health` = `{"status":"healthy","service":"gasflow-backend","uptime_seconds":87353}`;
  frontend via `http://127.0.0.1:8088/` = 200.
- PostgreSQL = `healthy`. Disco da VM: 942 GB livres (HDD único; **não há SSD**).
- Dois projetos Compose aparecem com os mesmos arquivos (`gasflow-hs-lab` e `gasflow-m2-lab`) —
  sobreposição de nomes de projeto que precisa ser consolidada.

### 5.2 Backup

- Timer `gasflow-lab-backup.timer` ativo (03:15, `Persistent=true`); última execução **30/11 08:18** com sucesso.
- Dump `gasflow_lab_20261130_081749.dump` (281.686 B, 77 tabelas), SHA256 `3f6f0ce2…`;
  réplica cifrada `.gpg` (66.050 B) em `/mnt/c/GasFlowBackups/lab/daily`.
- Retenção 7 diários / 4 semanais; permissões 700/600.
- **Destino fisicamente independente ausente:** `/mnt/z` não existe → backup externo **BLOQUEADO**.
- Restauração isolada tem evidência aprovada em 25/11; **não foi reexecutada hoje**.

### 5.3 Acesso remoto (Tunnel) — **BLOQUEADO**

- `cloudflared` “Up 3 days”, mas o log atual repete:
  `ERR Register tunnel error from server side error="Unauthorized: Tunnel not found"`.
- O hostname `https://sends-appliances-finally-tyler.trycloudflare.com` (quick tunnel antigo) **não resolve**.
- Conclusão: **não há acesso externo funcional neste momento**, apesar do container aparentar saúde.

### 5.4 Divergência produção × desenvolvimento

| Item | `/srv/gasflow-native` (WSL) | Worktree `main` |
|---|---|---|
| Branch | `release/monorepo-home-server-cloudflare` | `main` / `feat/f8-home-server-ui` |
| HEAD | `6f565b4` (493 commits) | `0c69834` (495 commits) |
| Ancestralidade | commit **não existe** no repo Windows | — |
| Alterações locais | 10 modificados + ~10 untracked | 3 entradas (F3.4.4) |
| `server_overview.py` | presente (untracked) | **ausente** |
| Diferença | 387 arquivos / +47.840 / −1.006 vs `origin/main` antigo | — |

O `origin` do clone WSL aponta para o `.git` do Windows, mas os refs estão defasados
(`origin/main = 656d2de`). **Produção não é reproduzível a partir de `main`.**

---

## 6. Testes — estado consolidado

| Componente | Arquivos | Último resultado conhecido | Data / árvore | Reexecutado em 30/11? |
|---|---|---|---|---|
| Backend | 158 | 2765 passed / 0 failed / 30 skipped (+2 slow) | 26/11 · `/srv 6f565b4` | Não |
| Frontend | 91 | 528 passed / 0 failed; build exit 0 | 26/11 · `/srv 6f565b4` | Não |
| WhatsApp | 17 | 187 passed / 43 suítes / 0 falhas | 26/11 · `/srv 6f565b4` | Não |
| Desktop | 19 | 152 passed | 20/10 · árvore antiga | Não |
| Mobile | 23 | 21 arquivos OK; 2 falham por `zustand` ausente | 30/11 · `main` | **Sim** |
| GasFlow Server | 4 | 46 passed / 0 failed | 30/11 · `main` | **Sim** |
| Agente | 4 | não localizado resultado recente | — | Não |
| Relay | 1 | não localizado resultado recente | — | Não |
| E2E Playwright | 8 specs | não executado no ciclo atual | — | Não |

**Conclusão de testes:** não existe, nesta data, um verde integral comprovado **na árvore `main`**.
O verde de 26/11 pertence a outra árvore. Isso precisa ser refeito na Fase Um/Dez.

---

## 7. Integrações já realizadas

- Frontend → Backend (REST + WebSocket), com autenticação e RBAC.
- Mobile → Backend (login, pareamento QR, entregas, tracking, fila offline).
- WhatsApp → Backend/PostgreSQL (contatos, CRM, campanhas, automações) via credencial de serviço.
- Agente → Backend (integrações/impressão).
- GasFlow Server → Backend `/api/admin/server/overview` (apenas na árvore `/srv`).
- Caddy → frontend/backend/whatsapp; TLS interno na LAN.
- Prometheus/Grafana/Alertmanager + exporters → métricas da VM e containers.
- Backup systemd → PostgreSQL + réplica cifrada em `/mnt/c`.

## 8. Duplicações identificadas

1. **Desktop all-in-one** × `frontend` + `backend` + `server-app` (mesmas funções embarcadas).
2. **Páginas web de entregador** (`frontend/src/features/driver`) × **app React Native**.
3. **Dois projetos Compose** (`gasflow-hs-lab`, `gasflow-m2-lab`) com os mesmos arquivos.
4. **Relay próprio** × Caddy/cloudflared direto no Home Server.
5. **Clone de produção** × worktree `main` (duas árvores do mesmo produto).
6. Vários worktrees/branches com o mesmo monorepo em estados diferentes (histórico não relacionado).

## 9. Bloqueios

| # | Bloqueio | Impacto | Depende de |
|---|---|---|---|
| B1 | Tunnel nomeado inexistente (`Tunnel not found`) | Sem acesso externo | Token/túnel Cloudflare válido ou quick tunnel |
| B2 | Backup em mídia fisicamente independente (`/mnt/z` ausente) | Backup não atende critério A | SSD/mídia do proprietário |
| B3 | WhatsApp sem sessão vinculada e em `dry-run` | Canal real não homologado | Celular da empresa + decisão do proprietário |
| B4 | Produção em commit não reproduzível | Implantação/rollback não confiáveis | Reconciliar árvores e versionar `server_overview` |
| B5 | Assinatura de código ausente (Desktop/Server) | Smart App Control bloqueia instalação | Certificado (não contratar agora) |
| B6 | APK não recompilado/instalado nesta auditoria | Fluxo do entregador não revalidado | Toolchain Android + aparelho |

## 10. Riscos

| # | Risco | Severidade | Mitigação proposta |
|---|---|---|---|
| R1 | Deployar `main` e perder o endpoint de overview ou correções que só existem em `/srv` | Alta | Reconciliar árvores antes de qualquer release |
| R2 | Declarar tunnel “ok” porque o container está Up | Alta | Monitorar `Register tunnel` e testar URL externa |
| R3 | Backups apenas no mesmo HDD (cópia em C:) | Alta | Mídia externa + cópia da chave |
| R4 | Suítes verdes em árvore diferente da release | Alta | Reexecutar gate completo em `main` |
| R5 | Históricos Git sem ancestralidade → merges impossíveis | Média | Tratar branches antigos como arquivo; não mergear |
| R6 | Dois Compose com mesmos arquivos | Média | Um único projeto/compose efetivo documentado |
| R7 | `server-app` untracked e sem assinatura | Média | Versionar e manter build reproduzível |
| R8 | WhatsApp real sem teste de envio | Média | Homologação supervisionada com número de teste |

## 11. Classificação por componente

| Componente | Estado | Base da classificação |
|---|---|---|
| Backend | **PARCIAL** | Código amplo e testado, mas suíte não reexecutada em `main`; endpoint de overview fora do Git |
| Frontend comercial | **PARCIAL** | Rotas completas; último verde em `/srv`; E2E atual não executado |
| GasFlow Server | **PARCIAL** | F3.4.4 comprovada; depende de endpoint ausente em `main`; sem assinatura |
| Home Server | **PARCIAL** | Stack saudável e backup diário; sem SSD externo; tunnel caído |
| Tunnel | **BLOQUEADO** | `Tunnel not found`; URL antiga não resolve |
| Driver App | **PARCIAL** | Código e testes de lógica; 2 falhas ambientais; APK não validado no ciclo |
| WhatsApp | **PARCIAL** | Gateway e testes; sessão desconectada e envio dry-run |
| CRM | **PARCIAL** | Backend/testes; UI não reexercitada no ciclo |
| Financeiro | **PARCIAL** | Cobertura de testes; conciliação real não reexercitada no ciclo |
| Observabilidade | **CONCLUÍDO (infra)** | Prometheus/Grafana/Alertmanager/exporters rodando e healthy |
| Backup | **PARCIAL** | Diário + réplica cifrada; sem destino fisicamente independente |
| Recuperação | **PARCIAL** | Evidência de restore em 25/11, não reexecutada hoje |
| Desktop | **PARCIAL** | Build/release antigos; assinatura ausente; papel legado |

## 12. Limitações desta auditoria

- Nenhuma suíte pesada (backend/frontend/WhatsApp/E2E) foi reexecutada; os números citados são de
  evidências anteriores e estão identificados como tal.
- O tunnel não pôde ser testado externamente porque o próprio registro está inválido.
- Não foi executada restauração de backup, nem reinício de stack, nem alteração de configuração.
- Não foram lidos segredos; `.env` e tokens não foram impressos.
- O teste do app do entregador falhou por ausência de `node_modules`, não por análise de regressão.
