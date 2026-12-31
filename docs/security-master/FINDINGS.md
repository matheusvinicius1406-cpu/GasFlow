# ACHADOS — GASFLOW SECURITY MASTER

**Data:** 30/12/2026 · **Commit base:** `d5fb51c4` (`main`, versão 1.4.0) + correções
locais desta missão (sem commit).
**Legenda de status:** `Corrigido localmente` (código/teste local, sem deploy);
`Parcial`; `Aberto`; `Aceito com ressalva`; `Informativo`.
**Aviso:** CVSS abaixo são estimativas de triagem, não validadas em pentest.
Nenhum segredo/PII real está incluído; evidências são caminhos, linhas e trechos
sanitizados.

---

## GFS-SEC-001 — Fallback SPA podia servir arquivo de diretório irmão com prefixo igual

- **Severidade / Prioridade / CVSS:** Média / P2 / ~5,3 (estimado; exige diretório
  irmão com prefixo do caminho `dist` e arquivo sensível).
- **Status:** Corrigido localmente.
- **Componente / commit:** `backend/app/main.py` (`_spa_fallback` / novo
  `_resolve_spa_file`), base `d5fb51c4`.
- **Evidência sanitizada:** fallback do SPA checava
  `str(candidate).startswith(str(_dist.resolve()))` em vez de comparar caminho
  relativo; um caminho como `../dist-backup/arquivo` compartilha o prefixo textual
  de `dist` e passava na checagem.
- **Condição:** `FRONTEND_DIST` habilitado (desktop/Home Server), rota catch-all
  `GET /{full_path:path}` alcançada com path traversal normalizado, existência de
  diretório irmão prefixado e arquivo legível pelo processo.
- **Cenário de abuso:** atacante sem autenticação requisita caminho com `..` para
  ler arquivo fora de `dist/` que esteja em diretório irmão prefixado.
- **Ativos afetados:** arquivos locais do host/servidor alcançáveis pelo usuário
  do processo; potencial exposição de configuração/segredo.
- **Probabilidade / impacto:** baixa/média (condição de layout) / médio.
- **Correção aplicada:** `_resolve_spa_file` resolve o caminho e exige
  `candidate.is_relative_to(dist.resolve())`; exclusão de prefixos SPA passou a
  exigir caminho exato ou segmento completo (`/api` ou `/api/...`).
- **Teste:** `backend/tests/test_security_master_regressions.py::test_spa_file_rejects_sibling_prefix_escape`.
- **Risco residual:** symlink dentro de `dist` que aponte para fora é bloqueado
  por `resolve()` + `is_relative_to` (o destino resolvido fica fora); não há
  listagem de diretório. Validar permissões do diretório `dist` no deploy.
- **Decisão do proprietário:** manter correção; validar `FRONTEND_DIST` apenas
  para build confiável.

---

## GFS-SEC-002 — WebSocket de voz concedia `ai.use` fabricado, sem validação de idioma/mime e sem limites

- **Severidade / Prioridade / CVSS:** Alta / P1 / ~8,1 (estimado: AV:N/AC:L/PR:L/
  UI:N/S:U/C:H/I:L/A:L).
- **Status:** Corrigido localmente.
- **Componente / commit:** `backend/app/presentation/api/voice_call_ws.py`
  (arquivo novo do working tree de voz, ainda não commitado).
- **Evidência sanitizada:** `_verify_token` retornava apenas `user_id/tenant_id/
  role`; o endpoint montava `ToolIdentity(permissions=frozenset({"ai.use"}))`
  para qualquer autenticado, ignorando `ctx.permissions`; `language` era livre;
  `receive_text()`/base64 não tinham teto de tamanho.
- **Condição:** qualquer usuário autenticado com sessão válida (inclusive papel
  sem `ai.use`, ex.: DRIVER/VIEWER) conectando em `/audio/voice/call?token=...`;
  ou cliente autenticado enviando áudio/base64 gigante.
- **Cenário de abuso:** papel sem permissão de IA usa voz/orquestrador e
  possivelmente ferramentas permitidas ao agente de voz; ou envia payload enorme
  para exaurir CPU/memória. Token em query string pode aparecer em logs de
  proxies mal configurados (mitigado no Caddy).
- **Ativos afetados:** orquestrador de IA, ferramentas, dados do tenant, áudio/
  transcrições, disponibilidade do backend.
- **Probabilidade / impacto:** média (autenticado) / alto (bypass de autorização
  e DoS).
- **Correção aplicada:** propagação das permissões reais do contexto
  (`frozenset(ctx.permissions)`), bloqueio de `must_change_password`, recusa com
  close 4003 antes do `accept` quando falta `ai.use`/`admin.*`; validação de
  `language` por regex (≤16 chars) com close 4008; limite de mensagem
  (`MAX_WS_MESSAGE_CHARS=1.500.000`), áudio decodificado (`MAX_AUDIO_BYTES=1MB`),
  MIME validado (`MAX_MIME_LENGTH=100`, regex), base64 com `validate=True` e close
  1009 ao exceder limites.
- **Testes:** `test_voice_verify_token_propagates_real_permissions`,
  `test_voice_ws_rejects_user_without_ai_use`,
  `test_voice_ws_rejects_invalid_language`,
  `test_voice_ws_enforces_message_and_audio_limits`.
- **Risco residual:** token continua em query string (browser WebSocket não
  permite header `Authorization`); logs Caddy removem query string, mas recomenda-
  se ticket WS efêmero de uso único/curta duração. Orquestrador continua exposto a
  prompt injection (ver GFS-SEC-013). Gemini Live segue bloqueado por gates.
- **Decisão do proprietário:** manter correção; aprovar desenho de ticket WS antes
  de expor voz a uso real.

---

## GFS-SEC-003 — Criação de usuário aceitava senha de 6 caracteres sem composição

- **Severidade / Prioridade / CVSS:** Média / P2 / ~4,4 (estimado; requer admin,
  impacto de conta com senha fraca).
- **Status:** Corrigido localmente.
- **Componente / commit:** `backend/app/presentation/api/core/auth.py`
  (`CreateUserRequest`), base `d5fb51c4`.
- **Evidência sanitizada:** `password: str = Field(..., min_length=6)` sem
  validação de composição, enquanto `ChangePasswordRequest` já exigia 8+ com
  maiúscula/minúscula/dígito.
- **Condição:** admin cria usuário via `POST /auth/users` com senha curta/fraca;
  ou `must_change_password` desligado no provisionamento, mantendo senha fraca.
- **Cenário de abuso:** força bruta/credenciais fracas em conta recém-criada,
  especialmente se o usuário não trocar a senha no primeiro acesso.
- **Ativos afetados:** contas de operador/gerente/admin e dados acessíveis.
- **Probabilidade / impacto:** média / médio.
- **Correção aplicada:** mínimo 8 caracteres + pelo menos uma letra e um dígito
  no schema de criação; mantida a política mais forte (8+ com maiúscula,
  minúscula e dígito) na troca de senha.
- **Teste:** `test_create_user_rejects_weak_password` (rejeita 6 chars, só letras
  e só dígitos com 422).
- **Risco residual:** recomendação da skill de 15+ caracteres/frase-senha sem
  composição obrigatória e MFA não foi adotada (quebraria UX/fixtures e é decisão
  de produto). `AuthService.create_user` interno não revalida política (chamadas
  diretas de código/scripts; API protegida). Aplicar política também a
  `/admin/users` se ainda divergente (verificar no próximo ciclo).
- **Decisão do proprietário:** decidir prazo para frase-senha/MFA e revisão de
  senha temporária no primeiro login.

---

## GFS-SEC-004 — Limites de auditoria sem teto superior em `/auth/audit` e `/ai/audit`

- **Severidade / Prioridade / CVSS:** Baixa / P3 / ~3,1 (estimado).
- **Status:** Corrigido localmente.
- **Componente / commit:** `backend/app/presentation/api/core/auth.py` e
  `backend/app/presentation/api/ai.py`.
- **Evidência sanitizada:** `limit: int = 50` sem `Query` constraints; valores
  negativos/zero podiam retornar conjunto inesperado (em memória `log[-limit:]`)
  e valores enormes forçavam consulta/retorno excessivo.
- **Condição:** usuário com acesso às rotas de auditoria informa `limit` grande
  ou ≤0.
- **Cenário de abuso:** exaustão de recursos/consulta massiva de auditoria.
- **Ativos afetados:** disponibilidade do backend e logs de auditoria.
- **Probabilidade / impacto:** baixa / baixo.
- **Correção aplicada:** `Query(default=50, ge=1, le=500)` nas duas rotas.
- **Teste:** `test_audit_endpoints_bound_limit` (422 para 100000 e 0; 200 para 10).
- **Risco residual:** paginação por cursor não implementada; exportações grandes
  devem usar rotina administrativa dedicada.
- **Decisão do proprietário:** manter; avaliar paginação se necessário.

---

## GFS-SEC-005 — `GET /ai/audit` acessível a qualquer autenticado do tenant, sem `ai.use`

- **Severidade / Prioridade / CVSS:** Média / P2 / ~4,3 (estimado; exposição de
  metadados de auditoria de IA).
- **Status:** Corrigido localmente.
- **Componente / commit:** `backend/app/presentation/api/ai.py`.
- **Evidência sanitizada:** rota usava `Depends(get_tenant_context)` apenas,
  diferente das demais rotas de IA que exigem `require_permission("ai.use")`.
- **Condição:** usuário autenticado sem permissão de IA (ex.: DRIVER) consulta
  `/ai/audit`.
- **Cenário de abuso:** leitura de histórico de ações/agentes/hashes de prompts e
  latências do tenant por papel sem necessidade.
- **Ativos afetados:** metadados de auditoria de IA (sem conteúdo de prompt, mas
  relevam atividade e uso).
- **Probabilidade / impacto:** média / baixo-médio.
- **Correção aplicada:** `Depends(require_permission("ai.use"))` e limite de 500.
- **Teste:** `test_audit_endpoints_bound_limit` e
  `test_ai_audit_forbidden_for_role_without_ai_use` (DRIVER → 403).
- **Risco residual:** `get_audit_log` do engine ainda retorna `self._audit_log[-limit:]`
  (limit 0 interno retornaria tudo); API bloqueia ≤0. Se houver chamadas internas
  com limit arbitrário, normalizar no engine.
- **Decisão do proprietário:** manter restrição.

---

## GFS-SEC-006 — SSRF em teste de conexão de integrações com redirecionamentos automáticos

- **Severidade / Prioridade / CVSS:** Média / P2 / ~6,5 (estimado: AV:N/AC:L/
  PR:L/UI:N/S:U/C:H/I:N/A:N; gerente/admin com `integration.write`).
- **Status:** Corrigido localmente (com residual de DNS rebinding).
- **Componente / commit:** `backend/app/presentation/api/integrations.py`,
  `backend/app/application/integrations/import_service.py`, novo
  `backend/app/core/outbound_url.py`.
- **Evidência sanitizada:** `base_url` era apenas string de 8–500 chars; `test_connection`
  usava `httpx.AsyncClient(follow_redirects=True, auth=auth)` sem bloquear
  loopback/RFC1918/link-local/metadata e sem validar redirect; credenciais podiam
  ser encaminhadas a destino de redirect.
- **Condição:** usuário com `integration.write` (ADMIN/MANAGER) cria/edita
  integração apontando para endereço interno, ou site externo redireciona para
  endereço interno.
- **Cenário de abuso:** requisição server-side a `169.254.169.254`, `127.0.0.1`,
  portas internas ou serviços da rede; resposta parcial (título/tabelas/status) é
  devolvida ao chamador. Manager com credenciais comprometidas pode sondar rede
  interna.
- **Ativos afetados:** rede interna/Home Server, metadata cloud, serviços em
  loopback, credenciais de integração.
- **Probabilidade / impacto:** média / alto (leitura de rede interna).
- **Correção aplicada:** `validate_outbound_url_syntax` exige http/https, host e
  sem userinfo em create/update; `assert_safe_outbound_url` resolve DNS e bloqueia
  endereços privados/loopback/link-local/multicast/reservados/unspecified por
  padrão; `_fetch_with_redirect_guard` segue no máximo 3 redirects validando cada
  hop e só envia auth/headers ao mesmo origin; flag
  `INTEGRATION_ALLOW_PRIVATE_NETWORK=1` para testes/lab (fixada em `conftest.py`).
- **Testes:** `test_outbound_url_validation_and_private_block`,
  `test_integration_schema_rejects_non_http_base_url`; testes existentes
  `test_integrations.py` (test-connection local) passaram.
- **Risco residual:** DNS rebinding (resolução validada e conexão resolvendo de
  novo) e serviços internos atrás de hostname público que resolva para IP
  público→interno não são totalmente cobertos; recomenda-se egress allowlist/
  proxy de saída, bloqueio de portas não-HTTP e restringir `integration.write` a
  ADMIN. Resolver de DNS pode retornar múltiplos IPs (todos verificados).
- **Decisão do proprietário:** manter bloqueio por padrão; definir se MANAGER
  deve continuar com `integration.*` e aprovar egress allowlist.

---

## GFS-SEC-007 — Ausência de `Permissions-Policy`

- **Severidade / Prioridade / CVSS:** Baixa / P3 / ~2,0 (estimado).
- **Status:** Corrigido localmente.
- **Componente / commit:** `backend/app/core/security_headers.py`.
- **Evidência sanitizada:** middleware aplicava CSP, X-Frame-Options, nosniff,
  Referrer-Policy e HSTS (produção), sem `Permissions-Policy`.
- **Condição:** resposta HTTP sem restrição explícita de recursos de navegador.
- **Cenário de abuso:** conteúdo incorporado/comprometido solicita câmera,
  microfone, geolocalização, pagamento ou USB sem política explícita.
- **Ativos afetados:** privacidade do usuário/navegador.
- **Probabilidade / impacto:** baixa / baixo.
- **Correção aplicada:** header `Permissions-Policy: camera=(), microphone=(self),
  geolocation=(self), payment=(), usb=()`.
- **Teste:** `test_security_headers_include_permissions_policy`.
- **Risco residual:** CSP do shell SPA mantém `'unsafe-inline'` para script/style
  (splash) — ver GFS-SEC-008; `X-XSS-Protection` legado mantido por
  compatibilidade.
- **Decisão do proprietário:** manter; avaliar remoção do `X-XSS-Protection`.

---

## GFS-SEC-008 — Sessão web em `localStorage` por padrão e CSP SPA com script inline

- **Severidade / Prioridade / CVSS:** Média / P2 / ~6,1–8,1 condicional a XSS
  (estimado; não foi encontrado XSS explorável nesta revisão).
- **Status:** Aberto (mitigado parcialmente por Desktop seguro e mobile; correção
  estrutural pendente de decisão).
- **Componente / commit:** `frontend/src/lib/api/session.ts`,
  `frontend/src/lib/api/client.ts`, `backend/app/core/security_headers.py`
  (modo cookie `VITE_SESSION_COOKIE_MODE=1` desligado por padrão).
- **Evidência sanitizada:** modo legado grava `gasflow_token` e `gasflow_refresh`
  em `localStorage`; CSP do SPA permite `script-src 'self' 'unsafe-inline'` para
  o splash inline; backend ainda não emite `Set-Cookie` httpOnly do contrato
  descrito no próprio `session.ts`. Desktop seguro usa bridge IPC/cofre; mobile
  usa Keychain/Keystore.
- **Condição:** XSS no SPA web (dependência, conteúdo, extensão de navegador) ou
  acesso ao perfil do navegador/máquina.
- **Cenário de abuso:** script injetado lê refresh/access token do localStorage e
  assume a sessão; refresh de longa duração amplia a janela.
- **Ativos afetados:** sessões de operador/admin, dados do tenant, ações
  financeiras/administrativas.
- **Probabilidade / impacto:** baixa-média (depende de XSS) / alto.
- **Correção proposta:** implementar contrato de cookie httpOnly/Secure/SameSite
  no backend (`login/refresh/logout`, checagem Origin/Referer), ligar
  `VITE_SESSION_COOKIE_MODE=1`, remover leitura/escrita legada de localStorage no
  web, migrar realtime para token de memória/ticket, e endurecer CSP do shell
  com hash/nonce do splash (ou externalizar script/style inline). Enquanto isso,
  manter Desktop seguro e evitar abrir o painel web em navegador com extensões
  não confiáveis.
- **Teste:** não há teste de XSS/E2E de cookie nesta missão; recomenda-se teste
  de integração do contrato cookie + CSP e teste E2E de sessão.
- **Risco residual:** até implementação, roubo de token via XSS/localStorage
  permanece possível no modo web.
- **Decisão do proprietário:** priorizar cookie httpOnly/CSP forte antes de
  expandir o painel web ou integrar novos scripts; aceitar risco temporário ou
  restringir uso ao Desktop seguro.

---

## GFS-SEC-009 — Dependências backend parcialmente sem pin e ausência de SCA no CI

- **Severidade / Prioridade / CVSS:** Média / P2 / sem CVSS específico (risco de
  cadeia de suprimentos; não foi executada varredura de CVE).
- **Status:** Parcialmente corrigido — Trivy bloqueante no CI; CVE de `ws` no serviço WhatsApp corrigida (`8.23.4`); backend pip-audit/locks pendentes.
- **Componente / commit:** `backend/requirements.txt`, `backend/requirements-dev.txt`,
  `.github/workflows/ci.yml`, `whatsapp/package.json`, `whatsapp/package-lock.json`; frontend/whatsapp/mobile/agent possuem lockfiles.
- **Evidência sanitizada:** `fastapi`, `uvicorn[standard]`, `psycopg2-binary`,
  `pydantic`, `python-dotenv`, `httpx`, `alembic`, `bcrypt`, `reportlab`, `qrcode`,
  `Pillow`, `redis`, `tzdata`, `ortools` sem versão fixa; sem hashes de artefato;
  CI não executa `pip-audit`/Trivy/Semgrep/gitleaks; `pip-audit` não instalado no
  venv de CI e sem validação de rede nesta missão.
- **Condição:** novo release resolve dependência comprometida/vulnerável ou
  pacote alterado sem revisão.
- **Cenário de abuso:** dependência com CVE conhecida explorável ou pacote
  malicioso publicado em versão nova; build não determinístico.
- **Ativos afetados:** backend, containers, dados e segredos processados.
- **Probabilidade / impacto:** média / potencialmente alto.
- **Correção proposta:** fixar versões (constraints/lock com hashes), adicionar
  job de SCA (pip-audit/Trivy para imagens, npm audit/audit-ci nos serviços Node),
  gitleaks/Semgrep, Dependabot/Renovate com revisão, gerar SBOM no build.
- **Teste:** Trivy bloqueante no CI executou em imagens backend/frontend/whatsapp/agent;
  em 31/12/2026 detectou 4 CVEs HIGH em `ws@8.23.1` no serviço WhatsApp
  (CVE-2026-162250/251/252/253), corrigidas com override/lock `ws@8.23.4`.
  Restante da matriz SCA (pip-audit, locks com hash no backend, gitleaks/Semgrep,
  SBOM) pendente.
- **Risco residual:** dependências backend sem lock/hash e demais serviços ainda
  dependem do Trivy de imagem no CI; npm audit local apontou 8 moderadas no
  WhatsApp (sem HIGH/CRITICAL no Trivy após a correção).
- **Decisão do proprietário:** manter SCA bloqueante no CI e política de atualização.
- **Atualização 2026-12-31 (Rust):** criada unidade `services/gasflow-pay-core` com `Cargo.lock` fixado e dependências resolvidas (`axum`, `tokio`, `serde`, `sha2`, `hmac`, `hex`); build/test/bench em container `rust:1-slim-bookworm`. **Pendente:** CI dedicado Rust, `cargo audit`/SCA de crates, revisão formal de licenças e SBOM. GFS-SEC-009 permanece parcial.

---
---

## GFS-SEC-010 — Workflows CI/E2E/build-push sem `permissions` no topo

- **Severidade / Prioridade / CVSS:** Baixa / P3 / ~2,5 (estimado).
- **Status:** Corrigido localmente.
- **Componente / commit:** `.github/workflows/ci.yml`, `e2e.yml`, `build-push.yml`.
- **Evidência sanitizada:** três workflows não declaravam `permissions`;
  `build-push` tinha permissões apenas no job (`packages: write`). Actions já
  estavam fixadas por SHA completo.
- **Condição:** token `GITHUB_TOKEN` herda permissões padrão do repositório/
  organização em jobs sem declaração explícita.
- **Cenário de abuso:** dependência/step comprometido usa token com permissão
  além do necessário.
- **Ativos afetados:** repositório, releases, pacotes/registry.
- **Probabilidade / impacto:** baixa / médio.
- **Correção aplicada:** `permissions: contents: read` no topo dos três; job de
  build/push mantém `contents: read` + `packages: write`.
- **Teste:** revisão YAML/diff; não executado workflow no GitHub nesta missão.
- **Risco residual:** `release.yml`/`mobile-release.yml`/`mobile-ci.yml` já tinham
  permissões declaradas; revisar escopos mínimo em cada job antes de release.
- **Decisão do proprietário:** manter; validar em próxima execução de CI.

---

## GFS-SEC-011 — Segredos locais em `.env*`, `DEBUG` local e fallback de JWT de desenvolvimento

- **Severidade / Prioridade / CVSS:** Baixa / P3 / ~3,0 (estimado; ambiente local).
- **Status:** Corrigido localmente no template; Aceito com ressalva (configuração local; sem vazamento no Git
  detectado).
- **Componente / commit:** `.gitignore`, arquivos locais ignorados `.env`,
  `backend/.env` (DEBUG), `.env.production`, `whatsapp/.env`, `relay/.env`,
  `deploy/home-server/.env.lab`; `backend/.env.example` (template); `backend/app/application/security/jwt_crypto.py`
  (`DEV_FALLBACK_SECRET` só fora de produção).
- **Evidência sanitizada:** quick_scan apontava `MEDIUM debug enabled` em
  `backend/.env:3` e `backend/.env.example:3` (o template rastreado foi corrigido para `DEBUG=False`; o `.env` local ignorado não foi alterado); existem `.env` locais ignorados
  com segredos (valores não impressos); `git ls-files` confirma que só templates
  e fixtures públicos são rastreados; `git log --all -- .env backend/.env
  whatsapp/.env relay/.env .env.production` não retornou commits. `jwt_crypto`
  exige segredo ≥32 bytes em produção e falha fechado sem segredo/arquivo.
- **Condição:** máquina de desenvolvimento/lab comprometida ou `.env` copiado
  para backup/chat; alguém roda backend local com `DEBUG` habilitado.
- **Cenário de abuso:** leitura de segredos locais (chaves de provedores, senhas
  de banco, `ADMIN_PASSWORD`) ou stack trace detalhado em dev.
- **Ativos afetados:** credenciais de desenvolvimento/lab e dados locais.
- **Probabilidade / impacto:** baixa / médio se o host for compartilhado.
- **Correção/mitigação:** `SECURITY-PROFILE.md` e novos artefatos privados
  adicionados ao `.gitignore`; manter `DEBUG=false` no `.env.example` de
  produção, não versionar `.env*`, usar cofre/gerenciador de segredos no host e
  rotacionar segredos de lab se houver dúvida. Em produção, garantir
  `ENVIRONMENT=production`, `DEBUG=false`, `JWT_SECRET`/arquivo forte e
  `ADMIN_PASSWORD` forte (não verificados no servidor nesta missão).
- **Teste:** `git check-ignore` para `.env*` e `SECURITY-PROFILE.md`; consulta de
  histórico; leitura de `jwt_crypto.py`; não foram impressos valores.
- **Risco residual:** segredos em texto no disco local; `DEV_FALLBACK_SECRET`
  pode ser usado em dev se não houver arquivo/segredo (não em produção). Revisar
  `backend/.env.example` (template agora com `DEBUG=False`) para não induzir produção.
- **Decisão do proprietário:** confirmar `DEBUG=false` e rotação/cofre no
  ambiente real; manter o template `.env.example` com `DEBUG=False`.

---

## GFS-SEC-012 — Ponte de telefonia sem autenticação/limites (não exposta)

- **Severidade / Prioridade / CVSS:** Média / P2 (se exposta) / Gate C; sem
  superfície de rede encontrada nesta revisão.
- **Status:** Aberto (bloqueado por gate; não usar em produção).
- **Componente / commit:** `backend/app/application/telephony/bridge.py`
  (arquivo novo do working tree).
- **Evidência sanitizada:** `TelephonyBridge.handle_event` aceita eventos JSON
  (`call.started`, `call.audio`, `call.ended`, `call.dtmf`) sem autenticação,
  sem limite de tamanho/base64 e cria `session_factory(call_id)` por evento; não
  há rota FastAPI/WebSocket registrada que exponha a ponte atualmente.
- **Condição:** futura integração com gateway SIP/Asterisk (`chan_websocket`) ou
  exposição da ponte sem camada de autenticação/limites.
- **Cenário de abuso:** chamadas SIP forjadas iniciam sessões/áudio ilimitados,
  consumo de CPU/IA ou injeção de eventos em chamada existente.
- **Ativos afetados:** orquestrador de voz/IA, telefonia, disponibilidade.
- **Probabilidade / impacto:** baixa hoje (não exposta) / alto se ativada sem
  controles.
- **Correção proposta (Gate C):** autenticação do gateway (mTLS/token por
  tronco), validação de assinatura/origem, limite de call_id/áudio/taxa, estado
  de sessão persistente por chamada, timeout de inatividade, allowlist de
  números/tenant, rate limit e logs sanitizados; não habilitar telefonia real
  antes de Gate C.
- **Teste:** `test_telephony_bridge.py` cobre máquina de estados apenas;
  nenhum teste de autenticação/abuso.
- **Risco residual:** atualmente limitado ao código não exposto; permanece
  requisito bloqueante do Gate C.
- **Decisão do proprietário:** manter Gate C fechado.

---

## GFS-SEC-013 — Prompt injection e abuso de ferramentas de IA não avaliados adversarialmente

- **Severidade / Prioridade / CVSS:** Média / P2 / sem CVSS (não testado).
- **Status:** Parcial / Não testado.
- **Componente / commit:** `backend/app/application/ai/*` (`policy_gate.py`,
  `action_service.py`, `approval_manager.py`, `orchestrator/*`),
  `presentation/api/ai.py`, `infrastructure/audio/gemini_tools.py`.
- **Evidência sanitizada:** controles fortes existentes: `ai_zero_cost_only` e
  bloqueio de `ai_allow_paid_models`; allowlist de ferramentas por agente;
  `ai.use`/permissão/role no gate de ferramenta; aprovação humana com hash de
  argumentos, expiração 24h e transição atômica; limite de rodadas de ferramenta;
  auditoria sem conteúdo de prompt. Não há suíte adversarial de prompt injection
  direta/indireta encontrada.
- **Condição:** mensagem de cliente/WhatsApp/pedido contém instruções maliciosas
  que tentam desviar o agente ou induzir chamada de ferramenta/leitura de dados.
- **Cenário de abuso:** injeção indireta em texto de pedido/conversa tenta fazer o
  agente responder dados de outro cliente, criar ação indevida ou vazar prompt/
  configuração. Ações sensíveis exigem aprovação humana, mas respostas de leitura
  e uso de ferramentas permitidas podem ser manipulados.
- **Ativos afetados:** dados de clientes/pedidos, reputação, ações operacionais
  se aprovadas por engano.
- **Probabilidade / impacto:** média / médio.
- **Correção proposta:** criar suíte de testes adversariais (injeção direta,
  indireta em campos de pedido/produto/mensagem, tentativa de exfiltração de
  system prompt, chamada de ferramenta fora do papel), validar que saída de
  ferramentas é tratada como dado não confiável, restringir ainda mais
  ferramentas de leitura por tenant/papel, registrar propostas suspeitas para
  revisão e manter aprovação humana para toda escrita. Não usar dados reais nos
  testes.
- **Teste:** testes existentes de orquestrador/policy gate/action service
  passaram em execuções anteriores de voz/IA (evidência de homologação de voz),
  mas não há evidência de avaliação adversarial nesta auditoria.
- **Risco residual:** desconhecido até a suíte adversarial ser executada.
- **Decisão do proprietário:** aprovar orçamento/testes de red team de IA antes
  de ampliar automações ou voz com dados reais.

---

## GFS-SEC-014 — Webhook PIX sem timestamp/anti-replay e sem validação de valor/tenant

- **Severidade / Prioridade / CVSS:** Alta / P1 (antes P3 estimado) / sem CVSS formal.
- **Status:** **Corrigido localmente no backend Python e no núcleo Rust interno (testes sintéticos); pendente de validação com PSP real e CI geral.**
- **Componente / commit:** `backend/app/presentation/api/finance/payments.py`, `backend/app/domain/payment/service.py`, `backend/app/infrastructure/repositories/payment_model.py` (`pix_webhook_events`), `backend/migrations/versions/d4e5f6a7b8c9_pix_webhook_events.py`, `services/gasflow-pay-core/src/webhook.rs`.
- **Evidência sanitizada:** o webhook agora exige `PSP_WEBHOOK_SECRET` (503), HMAC-SHA256 do corpo cru (401), corpo limitado a 64 KiB (413), JSON objeto, `event_id` (1..128, formato seguro) com inbox persistente `pix_webhook_events` (unique), `timestamp` unix inteiro dentro de `PSP_WEBHOOK_MAX_AGE_SECONDS` (default 300), `txid`, `status`, `amount` decimal obrigatório, `currency` = BRL, `recipient_key`; valida valor/moeda/recebedor/tenant contra o pagamento antes de confirmar. Replay do mesmo `event_id` retorna `duplicate: true`.
- **Correção adicional relacionada:** BR Code com ponto decimal no campo 54, validador TLV/CRC/limites/ASCII, mascaramento de DTO PIX para não-admin, RBAC `finance.*`, rota `/summary` não sombreada, bloqueio de estorno PIX local (409), transições de estado validadas.
- **Teste:** `backend/tests/test_pix_audit_hardening.py` (BR Code, webhook replay/valor/moeda/recebedor/tenant/timestamp/corpo, RBAC/mascaramento, estorno, transições) e `services/gasflow-pay-core/tests/core.rs` (8 testes Rust). Focados: 78 passed Python; Rust 8 passed. Ver `docs/payments/PIX-TEST-PLAN.md`.
- **Risco residual:** sem consulta ativa ao PSP/liquidação comprovada (PSP não identificado); inbox em memória no Rust; migração não aplicada em produção; taxa de sucesso/abuso real desconhecida.
- **Decisão do proprietário:** manter Gate P fechado; validar em sandbox com PSP real antes de qualquer confirmação automática de dinheiro.

---

## GFS-SEC-015 — Chaves privadas sintéticas de fixture TLS rastreadas e verificação TLS desabilitada em testes

- **Severidade / Prioridade / CVSS:** Informativa / P4 / sem CVSS.
- **Status:** Informativo — aceito (falso positivo de segredo).
- **Componente / commit:** `server-app/tests/fixtures/tls-fixture.cjs`
  (rastreado), testes com verificação TLS desabilitada.
- **Evidência sanitizada:** arquivo contém certificados/chaves autoassinados
  efêmeros com aviso explícito “Test-only fixtures (self-signed, not for
  production)”; usado para validar diagnóstico TLS local do server-app.
- **Condição:** alguém confunde a chave de teste com segredo real ou reutiliza
  em produção.
- **Cenário de abuso:** nenhum direto; se a chave fosse real haveria risco, mas
  é material sintético de teste.
- **Ativos afetados:** nenhum de produção.
- **Correção/mitigação:** manter aviso no arquivo; nunca usar em deploy; revisar
  se algum build/artefato de produção empacota `tests/fixtures` (não encontrado
  nesta revisão). A verificação TLS desabilitada aparece apenas em testes de diagnóstico TLS.
- **Teste:** inspeção do arquivo e do uso em `server-app/tests`.
- **Risco residual:** baixo; documentar em revisão de release que fixtures não
  vão para produção.
- **Decisão do proprietário:** nenhuma ação necessária; opcional gerar fixtures
  em tempo de teste no futuro.

---

## GFS-SEC-016 — Webhook WhatsApp Cloud: segredo lido no import e corpo sem limite explícito

- **Severidade / Prioridade / CVSS:** Baixa / P3 / ~2,5 (estimado).
- **Status:** Corrigido localmente (hardening; rate limit por IP dedicado permanece opcional, coberto pelo limite global/proxy).
- **Componente / commit:** `backend/app/presentation/api/whatsapp/cloud_webhook.py`.
- **Evidência sanitizada:** `APP_SECRET = os.getenv(...)` e `VERIFY_TOKEN =
  os.getenv(...)` no nível do módulo; `await request.body()` sem limite de
  tamanho; assinatura `X-Hub-Signature-256` validada em tempo constante e
  fail-closed (503/403). Correção: segredo e verify token lidos por request
  (`_app_secret`/`_verify_token`), corpo limitado a 256 KiB (checagem de
  `Content-Length` antes da leitura e do tamanho real depois, HTTP 413), com
  autenticação HMAC em `_authenticate` antes do parsing.
- **Condição:** rotação de segredo exige restart do processo; requisição POST
  enorme na rota pública (se rate limit/proxy não limitar).
- **Cenário de abuso:** indisponibilidade por corpo gigante ou falha operacional
  após rotação de segredo sem restart.
- **Ativos afetados:** disponibilidade do backend e webhook WhatsApp.
- **Probabilidade / impacto:** baixa / baixo.
- **Correção proposta:** ler segredos dinamicamente por request (ou função de
  settings), limitar tamanho do corpo (ex.: 256 KB) e aplicar rate limit por IP
  na rota, mantendo validação de assinatura antes de processar.
- **Teste:** `test_whatsapp_cloud_webhook_api.py` (13 testes): assinatura/verify,
  corpo acima de 256 KiB retorna 413, rotação de segredo e de verify token sem
  reload passam a valer imediatamente (valor antigo rejeitado).
- **Risco residual:** não há rate limit dedicado por IP só nesta rota; permanece
  o limite global do backend e o proxy (Caddy) — aceitável para P3.
- **Decisão do proprietário:** hardening aplicado nesta consolidação.

---

## GFS-SEC-017 — Falhas preexistentes de isolamento/ordem em testes e timeout de banco

- **Severidade / Prioridade / CVSS:** Baixa / P3 / sem CVSS (qualidade de
  garantia, não vulnerabilidade de produção).
- **Status:** Corrigido localmente (isolamento); timeout de `test_company_context_fail_closed` não se reproduziu em 31/12/2026 (7 passed isolado) e segue sob observação na suíte completa.
- **Componente / commit:** `backend/tests/test_integration_agent_credentials.py`,
  `backend/tests/test_company_context_fail_closed.py`,
  `backend/tests/test_integrations.py`.
- **Evidência sanitizada:** rodando `test_integrations.py` antes de
  `test_integration_agent_credentials.py`, os 4 testes de credenciais do agente
  falhavam com 503 porque integração cifrada deixada por
  `test_auth_config_fica_cifrado_e_nunca_volta_pela_api` usava chave de cifra que
  não estava mais no ambiente; isolado, o arquivo passava 8/8. Correção: o teste
  agora remove a integração cifrada que criou (e o teste de credenciais já
  limpava a sua). O teste `test_company_context_fail_closed` apresentou timeout
  em execução anterior da suíte completa; passou isolado em 31/12/2026 (7/7).
- **Condição:** ordem de execução/limpeza de banco entre módulos de teste; timeout
  de banco no teste citado.
- **Cenário de abuso:** não é explorável por atacante; reduz confiabilidade da
  suíte e pode mascarar regressões.
- **Ativos afetados:** confiança nos testes/CI.
- **Correção proposta:** limpar integrações criadas por testes de integração ou
  isolar por módulo (transação/rollback), ajustar timeout/fixture do teste de
  contexto; investigar `test_company_context_fail_closed` separadamente.
- **Teste:** execução combinada em 31/12/2026:
  `test_whatsapp_cloud_webhook_api.py tests/test_integrations.py tests/test_integration_agent_credentials.py`
  → 40 passed; `test_company_context_fail_closed.py` isolado → 7 passed.
- **Risco residual:** outros módulos podem deixar dados no SQLite de teste;
  a suíte completa segue como validação final.
- **Decisão do proprietário:** corrigido nesta consolidação; manter a limpeza
  de integrações nos testes.

---

## GFS-SEC-018 — Política de retenção/eliminação e restauração de backup não homologadas

- **Severidade / Prioridade / CVSS:** Média / P2 / sem CVSS (governança/
  privacidade).
- **Status:** Aberto / Não testado.
- **Componente / commit:** `backend/app/application/ai/retention_service.py`,
  `docs/security/*`, scripts de backup em `deploy/home-server/` (revisão
  documental; sem acesso ao servidor).
- **Evidência sanitizada:** existe expurgo de sessões/logs de IA por admin;
  fila offline limita localizações; porém não há tabela homologada única de
  prazos por categoria (pedidos, conversas, provas, localização, auditoria,
  backups) nem evidência de teste de restauração de backup/expurgo em produção
  nesta auditoria.
- **Condição:** exercício de direito de eliminação, incidente ou auditoria LGPD;
  necessidade de restaurar backup.
- **Cenário de abuso/risco:** dados mantidos além do necessário, eliminação
  incompleta em backups, ou perda/indisponibilidade por restore não testado.
- **Ativos afetados:** dados pessoais, continuidade do negócio.
- **Correção proposta:** definir prazos por categoria com responsável e base
  legal, implementar rotinas de expurgo/anonimização verificáveis, documentar
  tratamento de backups, testar restauração periódica em ambiente isolado e
  registrar evidências sem dados reais.
- **Teste:** nenhum teste de retenção/backup executado nesta missão.
- **Risco residual:** conformidade LGPD não pode ser afirmada; continuidade de
  backup não comprovada.
- **Decisão do proprietário:** aprovar política de retenção e plano de teste de
  restauração (com apoio jurídico).

---

## GFS-SEC-019 — Núcleo Rust PIX experimental sem SCA/CI e com estado em memória

- **Severidade / Prioridade / CVSS:** Média / P2 (potencial) / sem CVSS formal.
- **Status:** Aberto / experimental — não integrado à produção (`PAY_CORE_ENABLED=false`).
- **Componente:** `services/gasflow-pay-core/` (nova unidade), `backend/app/infrastructure/payment/pay_core_client.py`.
- **Evidência:** núcleo implementa BR Code/validador, domínio/estado, webhook e API `internal/v1` com token de serviço e bind loopback; testado apenas em container isolado (8 testes). Persistência/inbox em memória; sem `cargo audit`/SCA/SBOM no CI; sem métricas de produção; cliente Python desligado por padrão.
- **Risco:** se promovido sem persistência/SCA/CI, perda de estado em reinício, dependências não auditadas ou exposição inadvertida do serviço interno.
- **Mitigação atual:** flag desligada, bind `127.0.0.1`, token fail-closed, `Cargo.lock`, documentação de Gate P e roadmap.
- **Condição de fechamento:** CI Rust (build/test/clippy/`cargo audit`/licenças), persistência durável/ownership de tabelas, outbox/inbox, métricas e aprovação do Gate P.

