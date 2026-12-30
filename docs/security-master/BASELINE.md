# BASELINE — GASFLOW SECURITY MASTER

**Data:** 30/12/2026
**Missão:** GASFLOW — SECURITY MASTER (auditoria defensiva, privacidade, correções locais seguras, testes de regressão, gates e relatório)
**Metodologia:** skill `security-master` (ZIP local `security-master.zip`, SHA-256
`13CC5F390857E4BF170DB4765847F418203178CF69D8135E4E659904CD593386`, 13 membros,
inspecionado e extraído em cópia isolada fora do repositório). O ZIP original
não foi alterado.

## 1. Estado Git (confirmado antes de operar)

| Item | Valor |
|---|---|
| Worktree principal | `C:/Dev/GasFlow` |
| Remoto `origin` | `https://github.com/matheusvinicius1406-cpu/GasFlow.git` |
| Branch | `main` |
| HEAD | `d5fb51c43831d2c4a5cc42dda19b2275c6eee8c4` |
| Worktree extra | `C:/Users/mathe/.local/share/kilo/worktree-pool/gasflow-97384814ed4c/opposite-spinosaurus` (commit `c6b17c7`, detached) |
| Submódulos | nenhum |
| Operações proibidas executadas | nenhuma (sem commit, push, merge, release, deploy, reset/clean/checkout destrutivo, rebase ou force-push) |

### Alterações preexistentes preservadas

O worktree já estava sujo no início da missão com alterações de IA/voz/docs/testes
(`.env.example`, `backend/app/application/ai/orchestrator/*`, `backend/app/core/config.py`,
`backend/app/infrastructure/audio/factory.py`, `backend/app/main.py`,
`backend/app/presentation/api/ai.py`, `backend/tests/test_ai_orchestrator_sales.py`
e novos arquivos de voz/IA/telefonia/docs/benchmarks). Essas alterações foram
preservadas; as mudanças desta auditoria foram adicionadas por cima, de forma
local e reversível.

## 2. Versões e inventário confirmados

- `version.json` / `release-manifest.json`: produto 1.4.0; componentes backend,
  frontend, desktop, mobile, server-app, whatsapp, agent 1.4.0; release
  2026-12-28; mobile versionCode 10 / runtime `gasflow-rn076-1` / mínimo 1.2.1 /
  Android 24; serviços obrigatórios backend, frontend, whatsapp, postgres, redis;
  Alembic head `f7a8b9c0d1e2`.
- Backend FastAPI: `presentation/api` (ramo `core/auth.py`, `ai.py`, `integrations.py`,
  `voice_call_ws.py`, `finance/payments.py`, `whatsapp/cloud_webhook.py`,
  `public_*`, `logistics/driver_self.py` e outros), `application/*`,
  `infrastructure/*`, `core/*`.
- Frontend React/TS Vite (`frontend/src/lib/api/session.ts`, `client.ts`).
- Mobile React Native (`mobile/src/logic/*`, Android manifest/network config).
- Desktop Electron (`desktop/src/main/*`), server-app, relay, whatsapp, agent, deploy
  (Compose/Caddy/backups), `.github/workflows` (7 workflows).

## 3. Documentos de segurança preexistentes conciliados

- `docs/security/MULTI_TENANT_WHATSAPP.md`
- `docs/security/repository-hygiene.md`
- `docs/security/SECURITY_OFFLINE_PERSISTENCE_AUDIT.md`
- `docs/security/SERVICE_CREDENTIALS.md`
- `docs/gasflow-ai/HOMOLOGACAO-VOZ-2026-12-30.md` (evidência a verificar
  independentemente; não tratada como verdade automática).

## 4. Controles preexistentes confirmados na revisão

- Sessão: access JWT curto + refresh opaco rotativo com detecção de reuso e
  revogação; validação de sessão/usuário/membership no banco; lockout por falhas;
  bcrypt; mensagens de login genéricas; troca de senha obrigatória bloqueada no
  servidor por allowlist.
- Autorização: RBAC vindo do banco (`require_admin`, `require_permission`,
  `require_role`), `is_platform_admin` explícito, validação de tenant/account,
  credenciais de serviço por escopo (`X-GasFlow-Key`, escopos conhecidos,
  tenant vindo da credencial), bloqueio de provisionamento cross-tenant/SYSTEM.
- Rate limit: por bucket, fail-closed nos fluxos sensíveis, fallback Redis→memória,
  identidade por hash de token/IP confiável; `client_ip` só aceita header de proxy
  em CIDR autorizado.
- Webhooks: PIX com HMAC-SHA256 do corpo cru e 503 sem segredo; WhatsApp Cloud
  com `X-Hub-Signature-256` e fail-closed; alertas com segredo em tempo constante.
- Integrações: token por integração comparado por hash em tempo constante;
  `auth_config` cifrado AES-256-GCM com rotação de chaves e AAD; redaction na API;
  credencial de agente dedicada com lease curto e `Cache-Control: no-store`.
- IA: `AI_ZERO_COST_ONLY` e bloqueio de modelos pagos no `policy_gate`; allowlist
  de ferramentas por agente; aprovação humana com hash de argumentos, tenant,
  expiração 24h e transição atômica APPROVED→EXECUTING; auditoria de IA sem
  conteúdo de prompt/resposta.
- Voz: Gemini Live exige `GEMINI_LIVE_ENABLED` e `GEMINI_LIVE_ALLOW_SANDBOX`
  (`FREE_SANDBOX_ONLY`); sem chave/opt-in retorna `None`/bloqueia; STT/TTS locais
  homologados como componentes em bancada sintética.
- Mobile: tokens em Keychain/Keystore, fila offline sem credenciais, cleartext
  bloqueado, `allowBackup=false`, CA interna pública embutida; auditoria
  preexistente aprovada com ressalvas.
- Desktop: `contextIsolation`, `sandbox`, `nodeIntegration: false`, `webSecurity`,
  guarda de navegação/janela, segredos em `safeStorage` (DPAPI).
- Logs: formatter JSON com redação de tokens/PII em última barreira; Caddy remove
  query string e headers sensíveis dos logs de acesso.
- CI: actions fixadas por SHA completo nos workflows revisados (comentário de
  versão); Python 3.14 alinhado à imagem de produção; lint/typecheck/testes por
  componente.

## 5. Escopo auditado

Autenticação/sessão/JWT; autorização/RBAC/tenant/IDOR; APIs públicas e uploads;
CORS/rate limit/headers; frontend; mobile Driver; desktop; IA/orquestrador/
ferramentas/prompt injection/aprovação; voz/WebSocket/telefonia; provedores
externos; PIX/pagamentos/webhooks; WhatsApp; integrações/SSRF; banco/backups/
retenção (revisão documental e de código, sem acesso ao servidor); infraestrutura
(revisão somente leitura de Compose/Caddy/CI, sem tocar produção); dependências
(inspeção de manifests/lockfiles, sem SCA externo).

## 6. Fora de escopo / não testado

- Acesso ao Home Server, containers em execução, banco de produção, backups
  reais, Caddy/Zrok/Cloudflare/DNS/portas/firewall: **não acessados**.
- Pentest externo, teste de carga, varredura autenticada de infraestrutura.
- Auditoria de contratos/DPA dos provedores e parecer jurídico LGPD.
- SCA de dependências (`pip-audit`, `npm audit`, Trivy) não executado — ferramenta
  ausente no venv de CI e sem validação de rede; registrado como pendência.
- Testes E2E completos de frontend/desktop/mobile e suíte backend completa não
  foram rodados nesta janela (ver `SECURITY-TESTS.md` para o que foi executado e
  para falhas preexistentes de isolamento/timeout).

## 7. Método e evidências

1. Leitura integral da skill e dos 13 arquivos extraídos.
2. Baseline Git e inventário do repositório.
3. Varredura automática somente leitura (`quick_scan.py`), saída sanitizada sem
   valores de segredo: antes 386 candidatos em 11.554 arquivos (1.485 ignorados);
   execução intermediária após correções iniciais 389 candidatos em 11.556
   arquivos; execução final após ajuste do template/testes/docs **385 candidatos
   em 11.566 arquivos (1.485 ignorados)**. Nenhum candidato novo em
   `docs/security-master/`, `backend/tests/test_security_master_regressions.py`,
   `outbound_url.py` ou `voice_call_ws.py`; os 385 restantes são `.env` local
   ignorado, fixtures/testes sintéticos preexistentes, `.venv-ci` e
   scripts/docs antigos. O scan é heurístico e inclui o venv de CI.
4. Revisão manual de código das superfícies listadas, com confirmação de cada
   achado antes de corrigir.
5. Correções locais pequenas, reversíveis e testáveis + testes de regressão.
6. Verificações: pytest direcionado, Ruff, Mypy, revisão de diff e nova varredura.
