# RELATÓRIO EXECUTIVO — GASFLOW SECURITY MASTER

**Data:** 30/12/2026
**Base auditada:** branch `main`, commit
`d5fb51c43831d2c4a5cc42dda19b2275c6eee8c4`, produto 1.4.0 (release 2026-12-28)
+ working tree local de voz/IA e correções desta missão (não commitadas).
**Escopo comercial:** tenant único default (`COMPANY_TENANT_ID`), P13 e água 20 L
(P45 fora do escopo comercial); não é SaaS multiempresa.
**Natureza:** auditoria defensiva de código/configuração, correções locais
pequenas e reversíveis, testes de regressão e gates. **Não houve** commit, push,
merge, release, deploy, reset/checkout destrutivo, rebase ou force-push; **não
houve** alteração ou acesso destrutivo a produção/Home Server/Caddy/Zrok/
Cloudflare/DNS/portas/firewall/containers/volumes/banco/backups.

## A. Resumo executivo

A missão **GASFLOW — SECURITY MASTER** foi executada com a skill real fornecida
(ZIP local validado por SHA-256, 13 arquivos lidos integralmente e extraídos em
cópia isolada fora do repositório). O GasFlow já possuía endurecimento
relevante (RBAC vindo do banco, refresh rotativo com detecção de reuso,
rate limit fail-closed, webhooks assinados, criptografia AES-256-GCM de
credenciais de integração, gate de custo zero de IA, aprovação humana com hash
de argumentos, Desktop Electron isolado, mobile com Keychain/Keystore e
cleartext bloqueado, Caddy filtrando logs/headers).

Foram encontrados e **corrigidos localmente** problemas confirmados de:

- **P1/Alta — WebSocket de voz (`GFS-SEC-002`)**: concedia permissão `ai.use`
  fabricada a qualquer autenticado e não limitava idioma, mime, mensagem, base64
  ou áudio; agora usa permissões reais do banco, exige `ai.use`/`admin.*`, nega
  troca de senha pendente e impõe limites/validações com fechamento seguro.
- **P2/Média — SSRF em integrações (`GFS-SEC-006`)**: `test-connection` fazia
  requisição server-side para URL configurável com redirecionamento automático e
  envio de credenciais; agora valida esquema/host, bloqueia rede interna por
  padrão, valida cada redirect e só envia credenciais ao mesmo origin, com
  opt-in explícito apenas para laboratório/testes.
- **P2/Média — fallback SPA (`GFS-SEC-001`)**: checagem por prefixo textual
  permitia servir arquivo de diretório irmão com mesmo prefixo; corrigido com
  `Path.resolve()` + `is_relative_to`.
- **P2/Média — política de senha na criação (`GFS-SEC-003`)**, **limites de
  auditoria (`GFS-SEC-004`)**, **`GET /ai/audit` sem `ai.use`
  (`GFS-SEC-005`)**, **`Permissions-Policy` ausente (`GFS-SEC-007`)**, e
  **permissões de workflows CI/E2E/build (`GFS-SEC-010`)**.
- **Template de ambiente (`GFS-SEC-011`)**: `backend/.env.example` estava com
  `DEBUG=True`; corrigido para `DEBUG=False`. O `.env` local ignorado não foi
  alterado. `SECURITY-PROFILE.md` foi criado como arquivo privado e adicionado ao
  `.gitignore`.

**Riscos que permanecem abertos/condicionados (não escondidos):**

1. `GFS-SEC-008` (P2): modo web padrão guarda access/refresh em `localStorage`
   e CSP do shell SPA permite `'unsafe-inline'` para o splash; exige migração
   coordenada para cookie httpOnly/SameSite/Origin e CSP forte. Desktop seguro e
   mobile não usam localStorage.
2. `GFS-SEC-009` (P2, parcialmente corrigido): o CI já executa Trivy bloqueante
   para imagens backend/frontend/whatsapp/agent; em 31/12/2026 foram detectadas
   e corrigidas 4 CVEs HIGH em `ws@8.23.1` no WhatsApp (`ws@8.23.4`). Restam
   locks com hash no backend, `pip-audit`, Gitleaks/Semgrep e SBOM.
3. `GFS-SEC-013` (P2, parcial/não testado): controles de IA existem, mas falta
   avaliação adversarial dedicada de prompt injection direta/indireta.
4. `GFS-SEC-012` (P2 se exposta; Gate C): ponte de telefonia em memória sem
   autenticação/limites; não há rota exposta nesta revisão e o Gate C segue
   fechado.
5. `GFS-SEC-014` (P3, aceito com ressalva): webhook PIX sem timestamp/nonce
   explícito e sem validação de valor/tenant; idempotência por status `PENDING`
   reduz replay, mas não elimina o risco.
6. `GFS-SEC-016` (P3): **corrigido localmente** — webhook WhatsApp Cloud lê
   segredo/verify token por request (rotação sem restart) e limita o corpo a
   256 KiB (HTTP 413); 13 testes no arquivo do webhook.
7. `GFS-SEC-018` (P2, não testado): política única de retenção/eliminação e
   teste de restauração de backup não homologados; não houve acesso a
   produção/backups.
8. `GFS-SEC-017` (P3, pré-existente): **isolamento corrigido** — o teste de
   integração cifrada agora remove a integração que cria; combinação de testes
   passou (40 passed) e `test_company_context_fail_closed` passou isolado
   (7 passed).

**Conclusão honesta:** as correções reduzem risco confirmado e têm regressões
verdes (11 testes novos; 336 testes direcionados; Ruff e Mypy limpos), mas
**não** autorizam declarar o sistema “100% seguro”, “LGPD garantida” ou “tudo
homologado”. Voz remota com dados reais, voz local com dados reais, telefonia
real, marketing/tráfego pago e deploy em produção seguem **bloqueados por
gates** até decisão formal do proprietário e evidências exigidas.

## B. Escopo auditado e limitações

### B.1 Auditado

- Autenticação, sessão, JWT, refresh rotativo, troca de senha, lockout,
  criação/edição de usuário, `/auth/audit`, `/auth/tenants`.
- Autorização RBAC, tenant/IDOR, permissões de ferramentas/IA, credenciais de
  serviço por escopo e credenciais de agente de integração.
- APIs públicas (pedidos, rastreio, catálogo, cadastro/indicação, contato),
  uploads de prova de entrega, CORS, rate limit, headers de segurança, logs e
  redaction, IP confiável/`client_ip`.
- Frontend web (sessão, cliente HTTP, CSP), Desktop Electron (isolamento,
  navegação, `safeStorage`), mobile Driver (Keychain/Keystore, fila offline,
  cleartext, backup, CA interna).
- IA: orquestrador, roteamento de intenção, `policy_gate` de custo zero,
  allowlist de ferramentas/agentes, aprovação humana, auditoria de IA, providers
  e catálogo, voz/WebSocket, orquestração de voz e telefonia em memória.
- Pagamentos PIX e webhook, WhatsApp Cloud API e gateway interno, integrações
  de revendas (credenciais, importação, `test-connection`, logs/pedidos).
- Banco/backups/retenção (revisão de código/documentação; sem acesso a banco ou
  backup real), Compose/Caddy/CI-CD (somente leitura), manifests/lockfiles.
- Documentos preexistentes em `docs/security/` e homologação de voz em
  `docs/gasflow-ai/HOMOLOGACAO-VOZ-2026-12-30.md`, verificados como evidência a
  confirmar, não como verdade automática.

### B.2 Não auditado / limitações

- Sem acesso ao Home Server, containers em execução, banco de produção, backups
  reais, Caddy/Zrok/Cloudflare/DNS/portas/firewall; nenhuma verificação do
  estado efetivo de produção.
- Sem pentest externo, teste de carga/DoS, fuzzing ou revisão de código
  proprietário de dependências; `pip-audit`, Gitleaks, Semgrep e SBOM não foram
  executados. O Trivy de imagens rodou no CI em 31/12/2026 (ver atualização em
  G.2).
- Na auditoria inicial, sem suíte completa de backend/E2E de frontend/desktop/
  mobile; suíte backend completa travou/teste de banco preexistente apresentou timeout em execução
  anterior. Execução direcionada de 336 testes passou.
- Sem verificação de contratos/DPA/termos, região, suboperadores ou política de
  treinamento de qualquer provedor externo; sem parecer jurídico LGPD.
- Sem teste de restauração de backup, expurgo em produção ou exercício de
  direitos de titular.
- O trabalho não foi commitado; alterações preexistentes de voz/IA no worktree
  foram preservadas.

## C. Resultados

### C.1 Achados (detalhe completo em `FINDINGS.md`)

| ID | Título curto | Severidade/Prioridade | Status |
|---|---|---|---|
| GFS-SEC-001 | Fallback SPA servia irmão com prefixo igual | Média / P2 | Corrigido localmente |
| GFS-SEC-002 | WebSocket de voz: permissão fabricada e sem limites | Alta / P1 | Corrigido localmente |
| GFS-SEC-003 | Criação de usuário aceitava senha fraca de 6 chars | Média / P2 | Corrigido localmente |
| GFS-SEC-004 | `limit` de auditoria sem teto | Baixa / P3 | Corrigido localmente |
| GFS-SEC-005 | `/ai/audit` sem exigir `ai.use` | Média / P2 | Corrigido localmente |
| GFS-SEC-006 | SSRF em `test-connection` de integrações | Média / P2 | Corrigido localmente (residual DNS rebinding) |
| GFS-SEC-007 | Ausência de `Permissions-Policy` | Baixa / P3 | Corrigido localmente |
| GFS-SEC-008 | Sessão web em `localStorage` e CSP com inline | Média / P2 | Aberto |
| GFS-SEC-009 | Dependências sem pin/SCA no CI | Média / P2 | Parcial: Trivy ativo, CVE `ws` corrigida; backend pip-audit/locks pendentes |
| GFS-SEC-010 | Workflows sem `permissions` no topo | Baixa / P3 | Corrigido localmente |
| GFS-SEC-011 | Segredos locais/DEBUG e template `.env.example` | Baixa / P3 | Template corrigido; ambiente local aceito com ressalva |
| GFS-SEC-012 | Ponte de telefonia sem auth/limites (não exposta) | Média / P2 se exposta | Aberto / Gate C |
| GFS-SEC-013 | Prompt injection/abuso de ferramentas não testado | Média / P2 | Parcial / não testado |
| GFS-SEC-014 | Webhook PIX sem anti-replay/valor/tenant | Baixa / P3 | Aceito com ressalva |
| GFS-SEC-015 | Chaves privadas sintéticas de fixture TLS | Informativa / P4 | Informativo/aceito |
| GFS-SEC-016 | Webhook WhatsApp: segredo no import e corpo sem limite | Baixa / P3 | Corrigido localmente |
| GFS-SEC-017 | Falha de isolamento de testes e timeout preexistente | Baixa / P3 | Isolamento corrigido; timeout não reproduzido |
| GFS-SEC-018 | Retenção/eliminação e restore de backup não homologados | Média / P2 | Aberto / não testado |

### C.2 Correções aplicadas (detalhe em `REMEDIATION.md`)

- `backend/app/main.py`: resolução segura do fallback SPA e exclusão por
  segmento.
- `backend/app/presentation/api/voice_call_ws.py`: permissões reais, bloqueio de
  `must_change_password`, validação de idioma/mime, limites de mensagem/áudio,
  base64 validado e códigos de fechamento adequados.
- `backend/app/presentation/api/core/auth.py`: senha mínima 8 com letra+dígito;
  limites `1..500` em auditoria.
- `backend/app/presentation/api/ai.py`: `ai.use` obrigatório e limite
  `1..500` em `/ai/audit`.
- `backend/app/core/outbound_url.py` (novo), `presentation/api/integrations.py`
  e `application/integrations/import_service.py`: validação de URL e guarda
  anti-SSRF com redirecionamento controlado e credenciais same-origin;
  `INTEGRATION_ALLOW_PRIVATE_NETWORK=1` apenas para laboratório/testes
  (`backend/tests/conftest.py`).
- `backend/app/core/security_headers.py`: `Permissions-Policy`.
- `.github/workflows/{ci,e2e,build-push}.yml`: `permissions: contents: read` no
  topo; `packages: write` somente no job de build/push.
- `backend/.env.example`: `DEBUG=False`.
- `.gitignore`: `/SECURITY-PROFILE.md` (perfil privado não versionado).
- `backend/tests/test_security_master_regressions.py` (novo): 11 testes de
  regressão.

### C.3 Controles preexistentes confirmados (não alterados)

- JWT HS256 com `exp` obrigatório, segredo ≥32 bytes e falha fechada em
  produção; refresh opaco rotativo com detecção de reuso; sessão/usuário/
  membership validados no banco.
- RBAC pelo banco, `require_*`, isolamento de tenant/conta, `is_platform_admin`
  explícito (com heurística residual documentada para admin não-bootstrap do
  tenant default); credenciais de serviço por escopo.
- Rate limit por bucket com fallback e fail-closed em fluxos sensíveis; IP
  confiável só via proxies autorizados; logs com redaction; Caddy remove query
  de logs e sobrescreve IP confiável.
- Webhooks PIX/WhatsApp/alertas com HMAC/segredo em tempo constante e
  fail-closed; WhatsApp resolve tenant pela conta, não pelo payload.
- Credenciais de integração cifradas AES-256-GCM com nonce aleatório, AAD e
  rotação; redaction na API; credencial de agente com lease curto e
  `no-store`; token de import por integração em hash.
- IA: custo zero obrigatório, bloqueio de provedor pago, allowlist de
  ferramentas/agentes, aprovação humana com hash de argumentos/expiração 24h e
  transição atômica APPROVED→EXECUTING; auditoria sem conteúdo de prompt.
- Voz: duplo opt-in `GEMINI_LIVE_ENABLED` + `GEMINI_LIVE_ALLOW_SANDBOX`;
  `FREE_SANDBOX_ONLY`; sem fallback pago/Ollama; STT/TTS locais homologados
  apenas em bancada sintética.
- Mobile/Desktop: `allowBackup=false`, cleartext bloqueado, Keychain/Keystore,
  fila offline sem credenciais; Electron com `contextIsolation`, `sandbox`,
  `nodeIntegration: false`, `webSecurity` e `safeStorage`.
- Banco/infra: Compose de produção revisado sem Postgres/Redis publicados e sem
  `privileged`/`docker.sock`; `.env*` ignorados e histórico consultado sem
  commits desses caminhos; `docs/security/` e `SERVICE_CREDENTIALS.md`
  conciliados.

## D. Privacidade, dados e IA

- O inventário de dados e fluxos está em `DATA-FLOW-AND-PRIVACY.md`; os
  provedores e pendências contratuais estão em `PROVIDER-PRIVACY-MATRIX.md`.
- Dados pessoais típicos: cliente (nome, telefone, endereço, documento quando
  aplicável), pedidos, conversas WhatsApp, provas de entrega, localização do
  entregador, sessões/auditoria, dados PIX e metadados de IA.
- **Não há** tabela homologada única de retenção por categoria nem teste de
  expurgo/restauração; isso é pendência explícita (`GFS-SEC-018`). O produto não
  garante eliminação completa em backups sem procedimento homologado.
- **Voz remota (Gemini Live/Google):** bloqueada para dados reais; flags
  `GEMINI_LIVE_ENABLED=false` e `GEMINI_LIVE_ALLOW_SANDBOX=false`; homologação
  sintética não equivale a aprovação. Gate A fechado.
- **Voz local (Faster-Whisper + Piper):** homologada somente como componentes em
  bancada sintética; Gate B fechado para dados reais; Kokoro lento, Vosk falhou
  build, Fish pago/inviável no ambiente.
- **Telefonia real:** Gate C fechado; `bridge.py` não tem autenticação/limites e
  não há rota exposta.
- **Outros provedores de LLM (OpenRouter `:free`, Groq, Z.AI, SambaNova, Cohere;
  Hugging Face/OpenAI bloqueados por padrão):** custo zero não garante
  privacidade; DPA/região/treinamento não verificados. Não enviar dados reais de
  clientes sem avaliação e aprovação formal.
- **Marketing/Tráfego Pago:** não implementado nesta missão; apenas requisitos e
  Gate M definidos em `SECURITY-GATES.md` (feature flag off, aprovação humana de
  gasto/campanha, segredos em cofre, LGPD/consentimento/opt-out, minimização de
  dados, DPA, orçamento limitado, testes sintéticos e auditoria).
- **Sem afirmação de conformidade LGPD:** a auditoria é técnica; base legal,
  avisos, contratos, transferência internacional e atendimento a titulares
  dependem de validação jurídica e decisão do proprietário.

## E. Produção, infraestrutura e cadeia de suprimentos

- **Nenhuma alteração de produção/infraestrutura** foi feita; a revisão de
  Compose/Caddy/CI foi somente leitura. Não houve acesso a containers, banco,
  backups reais, DNS, portas ou firewall do Home Server.
- **Pontos positivos revisados:** Compose de produção não publica Postgres/Redis;
  Caddy sobrescreve `X-GasFlow-Client-IP`, remove `X-Forwarded-For` e filtra
  headers/query sensíveis; HSTS em produção; Android sem cleartext/backup e sem
  trust-all; Electron sandbox/contextIsolation; actions fixadas por SHA.
- **CI/CD:** `ci.yml`, `e2e.yml` e `build-push.yml` receberam permissões mínimas
  e o job Trivy bloqueante está ativo. Falta secret scanning/SAST contínuo
  (Gitleaks/Semgrep) e locks com hash no backend (`GFS-SEC-009`). O isolamento
  de testes (`GFS-SEC-017`) foi corrigido e os workflows foram executados no
  GitHub em 31/12/2026 (PR #132 e `main`, ver G.2).
- **Segredos locais:** `.env`, `backend/.env`, `whatsapp/.env`, `relay/.env`,
  `.env.production` e `deploy/home-server/.env.lab` são ignorados e não têm
  commits nos caminhos consultados; ainda existem segredos em texto no disco
  local (aceito com ressalva operacional). Template `backend/.env.example` foi
  corrigido para `DEBUG=False`; confirmar `DEBUG=false`,
  `ENVIRONMENT=production`, segredo JWT forte e cofre no host real.
- **SCA/dependências:** backend com versões não fixas/hashes ausentes e sem
  `pip-audit`; Trivy bloqueante executou no CI em 31/12/2026 e detectou 4 CVEs
  HIGH em `ws@8.23.1` no WhatsApp, corrigidas para `ws@8.23.4`; `npm audit` local
  no WhatsApp reportou 8 vulnerabilidades moderadas após a correção. Antes de
  release, gerar lock/constraints com hashes, executar `pip-audit`/secret scan,
  gerar SBOM e corrigir achados.
- **Backups:** scripts usam identidade fora do repositório, mas destino externo,
  criptografia, retenção e restore não foram verificados (GFS-SEC-018).

## F. Próximas ações e decisões do proprietário

### Prioridade imediata (antes de qualquer expansão)

1. **Manter voz remota, voz local com dados reais, telefonia real e marketing
   bloqueados** (`SECURITY-GATES.md`); confirmar em produção que
   `GEMINI_LIVE_ENABLED=false`/`GEMINI_LIVE_ALLOW_SANDBOX=false` e sem chaves
   pagas ativas.
2. **Revisar e validar as correções locais** com `git diff`/`git status`, rodar
   CI/commit controlado pelo proprietário; não fazer deploy direto sem revisão.
3. **Resolver GFS-SEC-008**: implementar cookie httpOnly/Secure/SameSite +
   checagem Origin/Referer, ativar `VITE_SESSION_COOKIE_MODE=1`, remover tokens
   do localStorage e endurecer CSP do SPA (hash/nonce ou externalizar splash);
   testar sessão/refresh/logout/realtime e XSS.
4. **Fechar lacuna de IA/privacidade**: criar suíte adversarial de prompt
   injection/ferramentas e definir política de dados para provedores gratuitos;
   não usar dados reais até aprovação formal (Gates A/B).
5. **Confirmar configuração real de produção** (somente leitura): `ENVIRONMENT`,
   `DEBUG`, segredos fortes/rotação, CORS/CSP/HSTS/headers no proxy, portas
   expostas, backups/criptografia, logs sem segredos.

### Próximo ciclo (P2/P3)

6. **SCA e supply chain (GFS-SEC-009)**: locks/constraints com hashes,
   `pip-audit`/Trivy/npm audit/gitleaks/Semgrep no CI, Dependabot/Renovate,
   SBOM; executar com acesso controlado e corrigir CVEs confirmadas.
7. **Telefonia (Gate C)**: antes de expor, implementar autenticação de tronco,
   limites de payload/áudio/taxa, timeout/estado por chamada, allowlist e testes
   de abuso; manter `bridge.py` não exposto.
8. **PIX (GFS-SEC-014)**: avaliar anti-replay/valor/tenant com o PSP; o
   webhook WhatsApp já foi endurecido (GFS-SEC-016: rotação sem restart, limite
   de 256 KiB, testes de replay/rotação/payload grande no arquivo do webhook).
9. **Retenção/backups (GFS-SEC-018)**: homologar prazos por categoria, rotina
   de expurgo/anonimização, procedimento de direitos do titular e teste de
   restore em ambiente isolado sem dados reais.
10. **Testes (GFS-SEC-017)**: isolamento de integrações corrigido; investigar
    `test_company_context_fail_closed` apenas se o timeout voltar a ocorrer;
    suíte completa/E2E na CI.

### Decisões formais que só o proprietário pode tomar

- Abrir ou manter fechados os Gates A, B, C e M (registrar assinatura/data em
  `SECURITY-GATES.md`).
- Aceitar ou exigir correção de GFS-SEC-008, 009, 012, 013, 014, 016, 018 e
  riscos residuais (DNS rebinding, ausência de MFA, heurística de
  `is_platform_admin`, segredos locais).
- Aprovar política de senha mais forte/frase-senha e MFA (atual: criação 8+ com
  letra e dígito; troca 8+ com maiúscula/minúscula/dígito) e eventual restrição
  de `integration.write` a ADMIN.
- Aprovar contratos/DPA/avaliação jurídica LGPD de provedores antes de qualquer
  uso com dados reais; definir responsável por incidentes e canal de titulares.
- Autorizar qualquer mudança em produção/Home Server/Caddy/Zrok/Cloudflare/
  backups com plano de rollback e janela (Gate R).

## G. Evidências de execução e artefatos

### G.1 Artefatos produzidos

- `SECURITY-PROFILE.md` (privado, ignorado pelo Git; verificado com
  `git check-ignore`).
- `docs/security-master/BASELINE.md`
- `docs/security-master/DATA-FLOW-AND-PRIVACY.md`
- `docs/security-master/THREAT-MODEL.md`
- `docs/security-master/FINDINGS.md` (GFS-SEC-001 a GFS-SEC-018)
- `docs/security-master/REMEDIATION.md`
- `docs/security-master/SECURITY-TESTS.md`
- `docs/security-master/PROVIDER-PRIVACY-MATRIX.md`
- `docs/security-master/SECURITY-GATES.md`
- `docs/security-master/EXECUTIVE-REPORT.md` (este arquivo)

### G.2 Comandos e resultados (detalhe em `SECURITY-TESTS.md`)

- Regressões novas: **11 passed** (`tests/test_security_master_regressions.py`,
  16,79 s na execução final; 18,14 s na anterior).
- Suíte direcionada de segurança/IA/voz/integrações: **336 passed** (129,50 s
  na execução final; 97,57 s na anterior) em 15 arquivos.
- `tests/test_integration_agent_credentials.py` isolado: **8 passed** (6,75 s);
  combinado após `test_integrations.py` reproduz falha preexistente de
  isolamento (GFS-SEC-017).
- Ruff: **All checks passed!**
- Mypy: **Success: no issues found in 439 source files**
- `quick_scan.py`: antes 386 candidatos/11.554 arquivos/1.485 ignorados; após
  correções iniciais 389/11.556/1.485; **execução final 385 candidatos/11.566
  arquivos/1.485 ignorados**, sem candidato novo nos arquivos desta auditoria.
  Nenhum segredo real em arquivo rastreado; restantes são `.env` local ignorado,
  fixtures/testes sintéticos preexistentes, `.venv-ci` e scripts/docs antigos.
- `git check-ignore` confirmou `.env`/`backend/.env` e `SECURITY-PROFILE.md`
  ignorados; `git ls-files` não lista perfil nem os novos docs.
- Nenhum commit, push, deploy ou alteração de produção foi executado.

#### Atualização 31/12/2026 — consolidação global (PR #132 / `main`)

- GFS-SEC-016 corrigido: webhook WhatsApp Cloud lê segredo/verify token por
  request e limita o corpo a 256 KiB (HTTP 413); 13 testes no arquivo do webhook
  e 5 em `test_report_fixes.py -k CloudApiWebhook` passaram.
- GFS-SEC-017 (isolamento): `test_integrations.py` remove a integração cifrada
  criada no teste; combinação webhook + integrações + credenciais do agente
  passou com 40 testes e `test_company_context_fail_closed.py` passou isolado
  com 7 testes. O timeout local da suíte completa não foi reproduzido.
- CI do PR #132 em `a19cfa9`: Backend com **3663 passed, 41 skipped, 0 failed**,
  Frontend, WhatsApp, Driver, Agent, Desktop, Migrations, playwright e Trivy
  verdes. `npm run typecheck` e `npm test` locais no WhatsApp: 198 passed.
- Commits `dab21ef`, `37509fc` e `a19cfa9` foram integrados via PR #132 (merge
  `658944d`) e enviados a `origin/main` com push normal, sem force-push.
- CI da `main` em `658944d`: run `52967507267` (Backend 3663 passed, 41 skipped,
  0 failed; Frontend, WhatsApp, Driver, Agent, Desktop, Migrations e Trivy
  verdes), E2E `52967507085` (playwright verde) e Build & Push `52967507077`
  (imagens no GHCR, sem deploy).
- Relatórios finais integrados pelo PR #133 (somente docs) após a proteção da
  `main` exigir PR; branch temporária excluída após o merge.
- A execução local da suíte completa com `--timeout=120` foi interrompida por
  timeout no teste de carga `test_contacts_e2e.py::test_10k_ponta_a_ponta...`
  (desempenho de disco local); o teste passou no runner Linux do CI.

### G.3 Limitações de evidência

- O `quick_scan.py` é heurístico e não verifica histórico/lógica de negócio;
  Gitleaks, Semgrep, `pip-audit` e pentest não foram executados; o Trivy de
  imagens foi executado apenas no CI em 31/12/2026.
- Resultados de testes referem-se ao ambiente local de desenvolvimento com banco
  SQLite descartável; não comprovam comportamento em produção/PostgreSQL/Home
  Server nem substituem homologação formal dos gates.
- Nenhuma afirmação de “100% seguro”, “LGPD garantida” ou “tudo homologado” deve
  ser feita com base nesta auditoria.

---

## Atualização 2026-12-31 — Missão PIX / GasFlow Pay Core

## Atualização 2026-12-31 — Auditoria PIX e GasFlow Pay Core

- **Observado:** PIX existente era gerador de BR Code estático + webhook HMAC
  simples, sem PSP real; falhas confirmadas em campo 54 (vírgula), validação
  TLV/CRC, exposição de chave/documento, rota `/summary` sombreada, transições
  inválidas, estorno PIX local e webhook sem anti-replay/validação de valor.
- **Corrigido localmente (sem commit):** BR Code e validador; webhook com
  `event_id`/timestamp/valor/moeda/recebedor/tenant/limite e inbox
  `pix_webhook_events`; RBAC `finance.*` e DTO mascarado; estorno PIX bloqueado;
  máquina de estados; `external_id`/`provider` PIX.
- **Criado:** `services/gasflow-pay-core/` (Rust) com BR Code, domínio, webhook,
  API `internal/v1` autenticada e testes; cliente Python desligado por padrão.
- **Testado:** 78 testes focados Python + 58 regressão; Rust 8 testes em
  container; benchmark baseline (build 21,61 µs; validate 7,39 µs; HMAC 5,81 µs).
- **Desconhecido/bloqueado:** PSP/instituição, custos, sandbox, liquidação
  comprovada, conciliação automática, migração em produção, CI/SCA Rust.
- **Gate P (PIX real) criado e FECHADO** (15 critérios: 3 atendidos localmente,
  6 parciais, 6 não atendidos). Gates A/B/C/M/R/S permanecem fechados.
- **Produção não alterada**; nenhum commit, push, merge, deploy ou acesso a
  credenciais/contas reais.
