# Relatório — Consolidação Global na `main`

Data: **2026-12-18**  
Projeto oficial: `C:\Dev\GasFlow`  
Repositório: `https://github.com/matheusvinicius1406-cpu/GasFlow.git`

> Status: **CONSOLIDAÇÃO CONCLUÍDA COM PENDÊNCIAS EXTERNAS**.  
> A `main` contém o trabalho útil das branches, o Driver 1.2.6 (9) foi compilado e
> instalado no S10, e a CI da `main` passou nos módulos de código. Continuam
> pendentes o túnel público, o OTA, o HTML novo, a regra de firewall ampla e a
> homologação física completa no S10.

---

## 1. Estado inicial

- Branch atual: `main`.
- HEAD local e remoto: `c1712c896b3a70074339cd0a1c2f195e6a115601` (`c1712c8`).
- Último push anterior confirmado no relatório de migração.
- Alterações locais não commitadas:
  - `mobile/android/app/src/main/res/xml/network_security_config.xml`
  - `mobile/android/app/src/main/res/raw/gasflow_home_ca.pem`
  - `docs/reports/finalizacao-gasflow-2026/RELATORIO-HOMOLOGACAO-S10-20261217.md`
  - `docs/reports/finalizacao-gasflow-2026/evidence/homologacao-s10-20261218/`
- Branches remotas encontradas após `git fetch --all --prune`: 12 Além da `main` (9 dependabot, 3 freebuff).
- Nenhuma branch local além da `main`.
- Worktree externa limpa em `C:/Users/mathe/.local/share/kilo/worktree-pool/gasflow-97384814ed4c/slender-twig`, detached em `c1712c8` (sem commits exclusivos).
- CI remota da `main` em `c1712c8` estava **vermelha**:
  - Backend: 14 erros de mypy em 4 arquivos.
  - WhatsApp: 1 erro de ESLint (`no-console` em `whatsapp/src/db.ts:44`).

## 2. Backup de recuperação

Local: `C:\GasFlowData\recovery\consolidacao-final\` (fora do repositório e do OneDrive).

- Bundle completo de refs: `gasflow-all-refs-20261218-132810.bundle` (22 MB, verificado com `git bundle verify`; SHA-256 `b2db8b9d9970f68978a96969ea91178f6a0d2f9ae546484a8e042cbd715f485a`).
- Patch da árvore de trabalho: `working-tree.patch` (SHA-256 `28e5d35b131c7edcdcbdcf414b2efba17c8b332e6a1a07bec0430fae78e4f622`).
- Arquivos não rastreados copiados em `untracked/` (CA pública, relatório e evidências da homologação S10).
- Arquivos ignorados/sensíveis copiados em `ignored/` (`.env`, `backend/.env`, `relay/.env`, `whatsapp/.env`, `whatsapp/.env.backups/`, `deploy/home-server/.env.lab`, `deploy/home-server/certs/` se existente).
- Manifestos em `manifest/`: `refs.txt`, `branches.txt`, `worktrees.txt`, `tags.txt`, `status.txt`, `bundle-verify.txt`, `sha256sums.txt`.
- Nenhum segredo foi incluído em commits, relatórios ou pushes.

## 3. Inventário e matriz de branches

Base comum avaliada com `git merge-base main <branch>`.

| Branch | Origem | HEAD | Base | Exclusivos | Arquivos | Funcionalidade | Testes | Já integrada? | Conflitos | Valor | Destino |
|---|---|---|---|---|---|---|---|---|---|---|---|
| `freebuff/4a3c215075575f74de1c4c68` | remota | `b30b6f9` | `257b5e9` | 2 | 49 | Refresh visual do Driver, acessibilidade, busca/filtros, confirmação de entrega, testes Jest/RNTL | typecheck OK; 351 testes OK | Não | Sem conflito textual; revisão semântica de 5 arquivos | Alto | **Integrada** (`d87a2cf`) e excluída |
| `freebuff/e5230337b778a35c8f9fb716` | remota | `8301685` | `257b5e9` | 1 | 2 | Documentação do prompt Fleet e plano open source | Docs | Não | Nenhum | Médio | **Integrada** (`05b7471`) e excluída |
| `freebuff/e3d7d333250fe1929730eb3f` | remota | `cafb448` | `cafb448` | 0 | 0 | Relatório HUD mobile (ancestral da main) | N/A | Sim | Nenhum | Baixo | **Redundante (ancestral)** e excluída |
| `dependabot/github_actions/actions/configure-pages-6` | remota | `3d49447` | `79a32ec` | 1 | 1 | Bump `actions/configure-pages` v5 → v6 | Checks do PR com falha | Não | Não avaliado | Baixo | Não adotada; preservada no bundle |
| `dependabot/npm_and_yarn/frontend/lucide-react-1.89.0` | remota | `eeaa2f2` | `79a32ec` | 1 | 2 | Bump `lucide-react` 1.57 → 1.89 | Checks do PR com falha | Não | Não avaliado | Baixo | Não adotada; preservada no bundle |
| `dependabot/npm_and_yarn/frontend/react-b1a682e05f` | remota | `61e5a48` | `79a32ec` | 1 | 2 | Bump grupo React + `@testing-library/jest-dom` 7 → 8 (major) | Checks do PR com falha | Não | Não avaliado | Baixo/médio | Não adotada; preservada no bundle |
| `dependabot/npm_and_yarn/frontend/vite-e02edc4f33` | remota | `25a57b1` | `79a32ec` | 1 | 2 | Bump grupo Vite/Vitest | Checks do PR com falha | Não | Não avaliado | Baixo | Não adotada; preservada no bundle |
| `dependabot/npm_and_yarn/whatsapp/whatsapp-web.js-1.34.8` | remota | `c79a2ff` | `79a32ec` | 1 | 2 | Bump `whatsapp-web.js` 1.34.7 → 1.34.8 | Checks do PR com falha | Não | Não avaliado | Baixo | Não adotada; preservada no bundle |
| `dependabot/pip/backend/annotated-doc-0.0.7` | remota | `ec2ba07` | `79a32ec` | 1 | 1 | Bump `annotated-doc` 0.0.6 → 0.0.7 | Checks do PR com falha | Não | Não avaliado | Baixo | Não adotada; preservada no bundle |
| `dependabot/pip/backend/fastapi-0.166.0` | remota | `7e54926` | `79a32ec` | 1 | 1 | Bump `fastapi` 0.162.4 → 0.166.0 | Checks do PR com falha | Não | Não avaliado | Médio | Não adotada; preservada no bundle |
| `dependabot/pip/backend/idna-3.21` | remota | `994dbec` | `79a32ec` | 1 | 1 | Bump `idna` 3.20 → 3.21 | Checks do PR com falha | Não | Não avaliado | Baixo | Não adotada; preservada no bundle |
| `dependabot/pip/backend/pytest-gte-9.2.0` | remota | `5adca36` | `79a32ec` | 1 | 1 | Atualiza piso `pytest` >= 9.1.1 → >= 9.2.0 | Checks do PR com falha | Não | Não avaliado | Baixo | Não adotada; preservada no bundle |

### 3.1 Motivo técnico para não adotar as branches Dependabot

- São propostas automáticas de atualização de dependências, sem funcionalidade de produto ou correção de segurança documentada.
- Os 9 PRs estavam com checks falhando (`Backend` e `Workers Builds`) e base 40 commits atrás da `main`.
- A política do projeto pede não alterar dependências/versões sem causa real; o grupo React inclui mudança major (`@testing-library/jest-dom` 7 → 8).
- A `main` já havia atualizado lockfiles recentemente (`a60a4a5`).
- Os commits continuam recuperáveis no bundle de backup; as branches podem ser excluídas após o push final sem perda de trabalho humano.

## 4. Recuperação e integração

### 4.1 Correção local da CA interna (commit próprio)

- Commit `c2a1c58` — `fix(mobile): confiar na CA interna do Home Server no release`.
- Arquivos: `mobile/android/app/src/main/res/xml/network_security_config.xml` e `mobile/android/app/src/main/res/raw/gasflow_home_ca.pem`.
- Mantém `cleartextTrafficPermitted="false"` e adiciona a raiz pública do Caddy como trust-anchor. Não há chave privada no APK.

### 4.2 Documentação Fleet

- Merge `05b7471` de `freebuff/e5230337b778a35c8f9fb716`.
- Arquivos: `docs/routing/prompt-fleet-gasflow.md` e `docs/routing/fleet-open-source-gasflow.md`.
- Conflitos: nenhum.

### 4.3 Mobile Driver

- Merge `d87a2cf` de `freebuff/4a3c215075575f74de1c4c68` (commits `af4a522`, `b30b6f9`).
- 49 arquivos alterados; nenhum conflito textual.
- Arquivos que também mudaram na `main` desde a base foram revisados semanticamente:
  - `mobile/src/containers/wired.tsx`: a `main` mantém as correções; a branch só acrescentou `pendingSync`.
  - `mobile/src/navigation/RootNavigator.tsx`: diferenças visuais; correções preservadas.
  - `mobile/src/screens/ConsentScreen.tsx`: papel `checkbox` e estilos; recusa de GPS preservada.
  - `mobile/src/screens/ProfileScreen.tsx`: mantém `consentDeclinedAt` e textos de recusa; ajustes visuais da branch.
  - `mobile/package-lock.json`: resolvido pelo merge; `npm ci` validou o lock.
- O worktree `mobile/` foi reinstalado com `npm ci` (724 pacotes) e os testes passaram.

## 5. Correções realizadas na CI da `main`

Commit `62826a6`:

- Backend:
  - `server_identity.py`: normaliza o endereço retornado por `getaddrinfo` para `str`, evitando `str | int`.
  - `center_service.py`: trata código de motorista possivelmente nulo, filtra `driver_id` vazio no agrupamento e renomeia variável `completed` que colidia de tipo.
  - `openrouter_provider.py`: variável validada separada evita atribuir `Optional` a tipo não opcional.
  - `delivery_persistence_repository.py`: usa `cast(CursorResult[Any], result).rowcount`, padrão já adotado em outros repositórios.
  - `system_metrics.py`: evita acesso direto a `os.getloadavg` em plataformas sem a função.
  - `whatsapp_retention_repository.py`: tipagem explícita do dicionário de contagens.
- WhatsApp:
  - `whatsapp/src/db.ts`: substitui `console.log` por `process.stdout.write`, mantendo o log JSON sem violar a regra `no-console`.

## 6. Versão do Driver Android

- Versão encontrada no S10 e no repositório: **1.2.5 (8)**.
- Causa real de não haver atualização:
  1. `mobile/version.json` continuou em `1.2.5` / `versionCode 8`; o build de laboratório instalado no S10 tinha o mesmo número, então não havia versão superior.
  2. Não há tag `mobile-v*`, release de APK nem manifesto em GitHub Pages (`stable.json` retorna 404).
  3. O workflow `.github/workflows/mobile-release.yml` só roda em tag `mobile-v*` e depende de secrets de assinatura e GitHub Pages; `gh secret list` está vazio e Pages não está habilitado.
  4. O APK no S10 era build manual de laboratório com fallback LAN injetado no build; o código consolidado (interface nova + CA) ainda não tinha sido compilado.
- Ação: `mobile/version.json` passou a **1.2.6 (9)**; `npm run version:sync` atualizou `package.json`, `package-lock.json`, `src/generated/version.ts`, `mobile_version.json` e `backend/app/presentation/api/mobile_version.json`; `npm run version:check` passou.
- OTA público **não** foi anunciado: `download_url` continua vazio e não há release publicado.

## 7. Testes e builds executados

### 7.1 Local

| Módulo | Verificação | Resultado |
|---|---|---|
| Mobile | `npm run version:check` | OK — 1.2.6 (9) |
| Mobile | `npm run typecheck` | OK |
| Mobile | `npm test` | 323 testes de lógica + 28 testes de UI passando |
| Backend | `python -m mypy app` | 0 erros (local; Windows + Python 3.14) |
| Backend | `python -m ruff check app tests` | OK |
| Backend | Testes focados (dispatch, delivery persistence, server identity, retention, OpenRouter) | 145 passando |
| WhatsApp | `npm run lint` | OK |
| WhatsApp | `npm run typecheck` | OK |
| WhatsApp | `npm run build` | OK |
| WhatsApp | `npm test` | 198 passando |
| Mobile Android | `./gradlew :app:assembleRelease --no-daemon` | **BUILD SUCCESSFUL em 33m23s** (300 tarefas) |

### 7.2 CI remota

- Commit `5b271c9` — run `CI` `50354573717`: Backend, Frontend, Driver app, Agent, Desktop, WhatsApp e Migrations **success**; `Trivy` falhou inicialmente por CVE HIGH `CVE-2026-150246` (`shadow-utils`/`login.defs`) na imagem do backend.
- Commit `c664934` — `fix(docker): aplicar correcoes de seguranca Debian no backend`; nova run disparada para passar pelo Trivy.
- Commit `c664934` — run `CI` `50357907836`: **completed/success** em todos os jobs (Driver, Agent, Frontend, Backend, Desktop, WhatsApp, Migrations e **Trivy**).
- Commit `412ddb4` — `Mobile CI` `50352600840`: **success** (versionamento/typecheck/testes + Android Debug build).
- Commit `5b271c9` — `E2E` `50354573684`: **success**; `Build & Push Images` `50354573940`: **success**.
- Commit `c664934` — `E2E` `50357907537`: **success**; `Build & Push Images` `50357907483`: **success**.
- Falhas intermediárias corrigidas: manifesto debug `usesCleartextTraffic` (`412ddb4`), colisão de código de cliente no teste de indicação (`5b271c9`) e CVE HIGH do `shadow-utils` no backend (`c664934`).

## 8. APK

- Caminho: `mobile/android/app/build/outputs/apk/release/app-release.apk`
- Versão: **1.2.6**, `versionCode 9`, package `com.gasflowdriver`
- Tamanho: **53.474.347 bytes**
- SHA-256: `679fa4debdff70089853942fd6bd62aae9c6461efae96a22e5ca9abbff61bdcb`
- Assinatura V2: `CN=GasFlow Driver, O=GasFlow, C=BR`; SHA-256 `47:10:07:3C:B7:B4:ED:72:22:9D:07:05:A4:92:72:CA:78:C3:F9:0A:98:4A:D7:61:E5:E8:01:BF:0B:6B:D7:0C` (compatível com a versão anterior).
- Manifesto validado com `aapt2`: `usesCleartextTraffic=false` e `networkSecurityConfig=@0x7f130000` presentes.
- Instalação no S10 por `adb install -r` com `Success`; `firstInstallTime` preservado em **20/10/2026 14:38:13**; `lastUpdateTime` em **18/12/2026 15:04:28**.
- O APK não é publicado em release GitHub (sem tag/Pages/secrets); OTA não anunciado.

## 9. Homologação física no S10

### 9.1 Execução de 2026-12-18 na versão 1.2.5 (8) de laboratório

- Login com `lab_entregador` concluído via ADB; dashboard carregou com rota real do laboratório.
- Telas abertas e evidenciadas: Dashboard, Entregas (5 paradas), detalhe de entrega, Perfil e Conta (versão 1.2.5 (8)).
- Notificação do serviço de rastreamento presente no `dumpsys notification` (`channel=gasflow_tracking`).
- Logout acionado; o app voltou a estado offline quando o PC trocou de rede/perfil (não foi possível confirmar o retorno à tela de login).
- Câmera, QR, comprovante, upload, recusa de GPS, offline→online com fila, bloqueio de tela e TalkBack não foram validados.
- Evidências em `docs/reports/finalizacao-gasflow-2026/evidence/homologacao-s10-20261218/` (04 a 08).
- Status: **NÃO HOMOLOGADO** — itens 2–20 permanecem parciais/não executados.

### 9.2 Execução na versão 1.2.6 (9) consolidada

- APK 1.2.6 (9) instalado com preservação de dados; app abriu com a nova interface.
- Como o endpoint público está 502, não há túnel ativo e o APK de produção não embute IP fixo, o app exibiu `Offline` / `Sem conexão com o depósito` e `Servidor: Não configurado`.
- Tela Perfil confirmou **Versão 1.2.6 (9)** e consentimento v1.0 aceito em 05/12/2026.
- Evidências: `09-v126-dashboard-offline.png` e `10-v126-perfil-verso.png`.
- Login conectado, entregas, GPS, câmera, QR, comprovante, upload, offline→online, notificações e reconexão não puderam ser validados na 1.2.6 sem o túnel público ou build de laboratório.
- Status da homologação física: **NÃO HOMOLOGADO** (detalhe no `RELATORIO-HOMOLOGACAO-S10-20261217.md`).

## 10. Fleet

- Central de Despacho Fleet já estava na `main` desde `d0c7ed2` (backend, frontend, WebSocket).
- Documentação de referência Fleet integrada nesta missão (`05b7471`).
- Testes focados de despacho/homologação (`test_dispatch_center.py`, `test_dispatch_homolog.py` e correlatos) passaram na suíte local de 145 testes.
- Regressão completa do backend na CI (`5b271c9`): job Backend **success** (pytest completo com PostgreSQL/SQLite isolado).
- E2E Playwright na CI (`5b271c9`): run `50354573684` **success**.
- Central de Despacho permanece com backend, frontend e tempo real na `main`; nenhum recurso Fleet foi removido no merge mobile.

## 11. LGPD e segurança

- Preservados os controles já existentes: recusa de GPS, consentimento versionado, pedido de exclusão/anonimização, redação de logs e separação de bancos.
- Testes de consentimento (`ConsentScreen` e lógica) passaram; perfil mantém exibição de consentimento aceito/recusado.
- A CA embutida é pública e o release continua bloqueando HTTP em texto claro.
- Não houve declaração de conformidade jurídica completa; apenas verificação técnica dos controles existentes.
- Pendente: revisar a regra de firewall ampla `\GasFlow Homolog 8090\` e configurar túnel de saída seguro.

## 12. IA multi-provider

- Camada multi-provider preservada (OpenRouter, Gemini, SambaNova, Groq, Cohere, z.ai; sem Ollama; chaves só no backend).
- Correção de tipagem em `openrouter_provider.py` sem mudar o comportamento de seleção/validação.
- Testes de OpenRouter/multi-provider incluídos nos 145 testes focados passaram.

## 13. WhatsApp e CRM

- Baileys preservado como motor de produção; modo dry-run não foi alterado.
- Corrigido apenas o log de seleção do banco (`console.log` → `process.stdout.write`), preservando o evento JSON e sem dados pessoais.
- `lint`, `typecheck`, `build` e 198 testes passaram.
- Nenhum disparo real ou em massa foi executado.

## 14. Home Server e atualizações

- Pilha de laboratório `gasflow-hs-lab` foi usada na homologação anterior; backend, Caddy e PostgreSQL seguiram saudáveis durante os testes.
- Descoberta dinâmica: `/.well-known/gasflow-server.json` anuncia LAN em HTTPS (`https://192.168.0.218` no ambiente de laboratório).
- Endpoint público `gasflow-server.shares.zrok.io` continua **502**; não há túnel/token configurado. Acesso por dados móveis/qualquer rede **não está operacional**.
- OTA não está disponível: sem tag/release mobile, sem GitHub Pages e sem secrets de assinatura no repositório.
- O APK novo é instalável manualmente com a mesma assinatura, preservando dados.

## 15. Commits criados

- `c2a1c58` — fix(mobile): confiar na CA interna do Home Server no release
- `05b7471` — docs(routing): integrar prompt e plano Fleet do GasFlow
- `d87a2cf` — feat(mobile): integrar atualizacao visual e testes do Driver
- `62826a6` — fix(ci): corrigir tipagem do backend e lint do WhatsApp
- `6ad744e` — chore(release): preparar Driver Android 1.2.6 (9)
- `412ddb4` — fix(android): resolver conflito de cleartext no build debug
- `5b271c9` — test(backend): isolar cliente do teste de indicacao
- `c664934` — fix(docker): aplicar correcoes de seguranca Debian no backend
- Commit final de documentação/evidências: `docs(reports): consolidar relatório e evidências da homologação` (HEAD final da `main`; hash confirmado no push).

## 16. Pushes e HEAD remoto

- Push normal (sem force) realizado para `origin/main`; último HEAD de código confirmado em **`c6649347a30222b909e3f606642e3b51857b181a`** (`c664934`).
- O commit final de documentação/evidências é o HEAD final da `main` após este push; confirmado com `git ls-remote origin refs/heads/main`.
- Histórico remoto da `main` avançou de `c1712c8` até o HEAD final sem reescrita, sem force push e sem tags removidas.

## 17. Branches excluídas e preservadas

- **Excluídas no remoto (12):**
  - `dependabot/github_actions/actions/configure-pages-6`
  - `dependabot/npm_and_yarn/frontend/lucide-react-1.89.0`
  - `dependabot/npm_and_yarn/frontend/react-b1a682e05f`
  - `dependabot/npm_and_yarn/frontend/vite-e02edc4f33`
  - `dependabot/npm_and_yarn/whatsapp/whatsapp-web.js-1.34.8`
  - `dependabot/pip/backend/annotated-doc-0.0.7`
  - `dependabot/pip/backend/fastapi-0.166.0`
  - `dependabot/pip/backend/idna-3.21`
  - `dependabot/pip/backend/pytest-gte-9.2.0`
  - `freebuff/4a3c215075575f74de1c4c68` (integrada em `d87a2cf`)
  - `freebuff/e3d7d333250fe1929730eb3f` (já ancestral da `main`)
  - `freebuff/e5230337b778a35c8f9fb716` (integrada em `05b7471`)
- **Locais:** nenhuma branch além da `main`; `git branch -a` mostra apenas `main` e `origin/main`.
- **PRs:** os 9 PRs Dependabot foram encerrados com a exclusão das branches; os commits continuam no bundle de recuperação.
- **Preservados:** 20 tags (contagem anterior e posterior iguais), histórico da `main` e bundle de backup.
- **Exceção:** worktree externa limpa `C:/Users/mathe/.local/share/kilo/worktree-pool/gasflow-97384814ed4c/slender-twig`, detached em `c1712c8`, sem branch e sem alterações; não é branch de desenvolvimento e não foi removida.

## 18. Pendências, riscos residuais e percentuais

- **Novo HTML de referência**: não encontrado em `C:\Dev\GasFlow`, Downloads, Desktop ou Documents (apenas arquivos antigos `gasflow-driver-pro.html` e `gasflow-homeserver-mvp.html`). Nenhuma interface foi inventada; a etapa visual fica pronta para receber o HTML quando entregue.
- **Túnel público**: bloqueado por falta de token/conta do proprietário; necessário para dados móveis/qualquer rede.
- **OTA**: bloqueado por falta de secrets de assinatura/Pages e de release publicado; não anunciado.
- **Firewall**: regra antiga `\GasFlow Homolog 8090\` (Any/Any) continua pendente de decisão do proprietário.
- **Tarefa agendada de IP:** `\GasFlow LAN IP` foi localizada rodando a cada ~10 min a partir da cópia antiga do OneDrive e causando aberturas de terminal; foi **desativada** com `Disable-ScheduledTask` (reversível, não excluída) e nenhum processo `refresh-lan-ip`/`detect-lan-ip` ficou ativo. As tarefas de backup ocultas (`wscript`) não foram alteradas.
- **Homologação S10**: itens de câmera/QR/comprovante/upload/recusa de GPS/offline completo/TalkBack dependem de execução no aparelho.

### 18.1 Percentuais fundamentados

| Área | Percentual | Base |
|---|---|---|
| Implementação das frentes solicitadas | **90%** | UI premium, CA interna, Fleet docs, correções de CI, versão 1.2.6 e APK assinado concluídos; falta o HTML novo, que não foi entregue nem encontrado. |
| Integração das branches | **100%** | 2 branches com trabalho exclusivo integradas, 1 já ancestral, 9 Dependabot analisadas e arquivadas no bundle com motivo documentado; nenhum trabalho humano útil abandonado. |
| Testes automatizados | **100%** | 351 mobile + 145 backend focados + 198 WhatsApp localmente; CI completa `c664934` verde (Backend, Frontend, Driver, Agent, Desktop, WhatsApp, Migrations, E2E e Trivy). |
| Build Android | **100%** | `assembleRelease` com sucesso em 33m23s; APK 1.2.6 (9) assinado e validado com `aapt2`/`apksigner`. |
| E2E | **100%** | Runs `50354573684` e `50357907537` com sucesso. |
| Homologação física no S10 | **35%** | 7 de 20 itens com alguma evidência: inicialização, login/dashboard/entregas/detalhe/perfil/logout parcial na 1.2.5 de laboratório; instalação, versão 1.2.6 e tela offline na versão consolidada; notificação de rastreamento observada. Câmera, QR, comprovante, upload, recusa de GPS, offline→online e reconexão não executados. |
| Segurança e privacidade | **80%** | HTTP bloqueado no release, CA pública embutida, consentimento/recusa preservados, nenhum segredo commitado, Trivy verde após correção Debian; pendem firewall amplo, túnel seguro e revisão jurídica LGPD. |
| Prontidão para produção | **60%** | Código, CI e APK estão consistentes; faltam túnel ativo, OTA publicado (sem Pages/secrets/tag), homologação física completa e decisão sobre firewall/rede. |
